"""A task folder (folder.py) as the runner knows tasks (contract.py): for a connected agent, a script or
a person, on Linux; for a connected agent on a Mac, too. It runs on the wall clock alone."""

from __future__ import annotations

import threading
from concurrent.futures import Future
from contextlib import ExitStack, closing
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING

from tide.clock import SystemClock
from tide.sandbox.action_policy import ActionPolicy
from tide.sandbox.apptainer import ImageSpec
from tide.sandbox.places import HERE, machine_at, place_named
from tide.tasks.adapters import TaskAdapter, TaskSource
from tide.tasks.contract import Capabilities, Task, UserMessage
from tide.tasks.conversation import (
    EVENTS,
    LOOK_EVERY_S,
    Conversation,
    EpisodeBroken,
    Said,
    on_record,
)
from tide.tasks.desktop import PAGE, Desktop
from tide.tasks.folder import load_task, problems
from tide.tasks.task_format import ForAgents, TideTaskConfig
from tide.tasks.user import Question, User, load_user

if TYPE_CHECKING:
    from tide.evaluation.run_options import RunOptions
    from tide.sandbox.machine import Machine
    from tide.tasks import folder

# What an episode may take beyond the longest its sentences can, before the time limit ends it.
# The agent is not told of it: no sentence can still be done then.
MARGIN_S = 10
# And for the answers of a user who thinks about them: that time is not the agent's.
ANSWERS_S = 120
# How long a person's sandbox is kept: no limit of a sentence stops them.
PERSON_S = 3 * 3600
# What an agent that acts turn by turn gets where the run says nothing else, so that tide holds it up as
# little as it can: the next frame a tenth of a second after an action at the latest, not a second, and as
# many actions in one turn as it likes to plan. In streaming every frame is sent to the agent, which may pay
# for each: there the rate is the run's own.
FPS = 10.0
ACTIONS_AT_ONCE = 100
NOTHING_SAID = (
    "The user has not asked for anything yet. Watch the screen: they say what to do while the episode "
    "runs."
)
# What a snapshot of the state has is 16 s (entity/config.py snapshot_read_s).
_JUDGED_WITHIN_S = 10
_CLOCK = SystemClock()


def folder_source(path: Path, language: str | None = None, place: str = HERE) -> TaskSource:
    """The task in the folder ``path``, for a user who speaks ``language`` (folder.py load_task), played at
    ``place`` (sandbox/places.py), with an adapter of its own: no package registers one for it. ValueError when
    it is none."""
    task = load_task(path, place_named(place).system, language)
    adapter = FolderAdapter(task, place)
    said = {name: getattr(task.card, name) for name in ForAgents.model_fields}
    # An agent may have prompts of its own for each: a page with keys of its own is a game.
    alone = "browser_game" if task.card.keys else "realtime"
    return TaskSource(
        task_id=task.name,
        directory=task.folder,
        tide=TideTaskConfig(
            adapter="folder", category=alone if adapter.page_alone else "desktop", **said
        ),
        metadata={},
        adapter=adapter,
    )


def _page_alone(desktop: Desktop) -> bool:
    """Whether the task's page is all there is on the desktop."""
    others = [window for window in desktop.windows if window.open != PAGE]
    return desktop.serve is not None and not (
        others or desktop.running or desktop.files or desktop.prepare
    )


class FolderAdapter(TaskAdapter):
    capabilities = Capabilities(reset_then_start=True)
    categories = frozenset({"browser_game", "desktop", "realtime"})

    def __init__(self, task: folder.Task, place: str = HERE):
        self.task, self._place = task, place

    @property
    def page_alone(self) -> bool:
        """Whether it is played as every web task is: nothing but the page can be used, and a frame can
        carry its structure."""
        if place_named(self._place).machine is None:  # a product has the whole desktop
            return False
        return self.machine().chrome_port() is not None and _page_alone(self.task.desktop)

    def load_task(self, source: TaskSource) -> FolderTask:
        return FolderTask(self.task, self.machine(), page_alone=self.page_alone)

    def machine(self) -> Machine:
        return machine_at(self._place, self.task)

    def images(self) -> tuple[ImageSpec, ...]:
        image = self.task.desktop.image
        return (image,) if image is not None and self.machine().serves_here else ()


class FolderTask(Task):
    """One episode of the task. A thread looks at the screen as often as on a Mac, whatever the runner
    does meanwhile and however seldom it reads the state."""

    def __init__(self, task: folder.Task, machine: Machine, *, page_alone: bool):
        """``machine`` has not started; the runner sets one that has before it provisions the task."""
        self.folder, self.task_id, self.machine = task, task.name, machine
        first, *later = task.card.say
        self._begins_with_a_sentence = first.when is None and first.unless is None
        self._first_words = first.text  # until the grade has a say in it
        self.user_speaks = bool(later) or not self._begins_with_a_sentence
        self.user_answers = load_user(task.card.user).in_words
        # A user who thinks about an answer takes time that is not the agent's.
        self.untold_s = MARGIN_S + (ANSWERS_S if self.user_answers else 0)
        self.agent_ends = self._judged_once = task.card.say[-1].judged == "once"
        self.needs_sound = task.card.needs_sound
        self._user: User | None = None
        self._page_alone = page_alone
        self._used = ExitStack()
        self._looking: threading.Thread | None = None
        self._stop = threading.Event()
        self._now = threading.Event()  # the next look is wanted before its time
        self._skipped: str | None = None
        self._judged: dict | None = None
        self._cut_short = (
            False  # something else ends the episode, and it is to be judged as it is then
        )
        self._broke: Exception | None = None

    # ---- before the episode ------------------------------------------------------------------
    def machine_problem(self, machine: Machine) -> str | None:
        return "\n".join(problems(self.folder, machine.equipment())) or None

    def run_options(self, options: RunOptions, *, person: bool = False) -> RunOptions:
        """``options`` with the time its sentences need and, turn by turn, FPS and ACTIONS_AT_ONCE where
        they were not given. ValueError for another time."""
        if options.duration_minutes != type(options).model_fields["duration_minutes"].default:
            raise ValueError(
                f"{self.task_id} has a limit for every sentence: leave out duration_minutes"
            )
        lasts = PERSON_S if person else self.folder.card.longest_s + self.untold_s
        ours: dict = {"duration_minutes": lasts / 60}
        if options.interaction_mode == "turn_based":
            if not options.model_fields_set & {"fps", "model_input_fps"}:
                ours |= {"fps": FPS, "model_input_fps": FPS}
            if "actions_per_turn" not in options.model_fields_set:
                ours["actions_per_turn"] = ACTIONS_AT_ONCE
        return options.model_copy(update=ours)

    @property
    def dbg_port(self) -> int | None:
        return self.machine.chrome_port() if self._page_alone else None

    def description(self) -> str:
        return self._first_words if self._begins_with_a_sentence else NOTHING_SAID

    def provision(self) -> None:
        stage = self._stage = self._used.enter_context(
            self.machine.stage(self.folder, seed=self.seed)
        )
        if stage.server is not None:
            self.applied_seed = stage.server.begun.get("seed")  # where its world comes from one
            self.page_target_hint = stage.server.page.partition("?")[0]
        grade = self._used.enter_context(closing(self.folder.grade(stage)))
        record = self._used.enter_context((self.episode_dir / EVENTS).open("w", encoding="utf-8"))
        self.conversation = Conversation(
            self.folder.card.say,
            grade,
            now=_CLOCK.monotonic,
            gives_up=(lambda line: line.id == self._skipped) if self.person else None,
            user=self._answering() if self.user_answers and not self.person else None,
            off_clock_s=self.folder.card.off_clock_s,
            record=record,
        )
        self._first_words = self.conversation.lines[0].text

    def _answering(self) -> User:
        """The user who answers, with the settings of whoever runs tide. EpisodeBroken when they could not."""
        from tide.direct.accounts import AccountError, user_settings

        named = self.folder.card.user
        try:
            # Only a model needs an account.
            ours = user_settings(None, None) if hasattr(load_user(named).settings, "model") else {}
            self._user = load_user(ours, named)
            self._user.check()
        except (AccountError, ValueError) as error:
            raise EpisodeBroken(str(error)) from None
        self._used.callback(self._user.leave)
        return self._user

    def user_messages(self) -> list[UserMessage]:
        """Every sentence but the one the agent begins with."""
        steps = self.conversation.steps
        return [
            UserMessage(
                step.text,
                when=lambda step=step: step.said_at_s is not None,
                received=lambda at_s, step=step: setattr(step, "handed_over_at_s", round(at_s, 2)),
            )
            for step in steps[self._begins_with_a_sentence :]
        ]

    def action_policy(self, scene_capture) -> ActionPolicy:
        if self._page_alone:
            policy = super().action_policy(scene_capture)
            return replace(policy, refuse_reload=self.folder.card.reload_starts_over)
        # The whole desktop, as it is for a program that acts by itself.
        return ActionPolicy(
            blocked_chords={}, pointer_region=lambda: None, ensure_focus=lambda: False
        )

    # ---- the episode -------------------------------------------------------------------------
    def reset_episode(self) -> dict:
        return {"conversation": "not begun"}

    def start_episode(self) -> dict:
        self.conversation.begin()
        origin = _CLOCK.time() - self.conversation.seconds()
        if self._stage.server is not None:
            # The page may have changed with the first sentence, as one does that held its game until then. The
            # agent's first picture is to show it, and not what was there before.
            self._stage.chrome.put_on_screen(self._stage.server.page)
        for _, step in self.conversation.said:
            step.handed_over_at_s = step.said_at_s
        self._looking = _CLOCK.start_thread(self._look, name="looks")
        return {"clock_origin": origin, "start_hold": True}

    def sentences(self) -> list[dict]:
        return [step.shown() for _, step in self.conversation.said]

    def skip(self, sentence: str) -> None:
        self._skipped = sentence

    def agent_finished(
        self, said: Said | None, *, sentence: str | None = None, at_s: float | None = None
    ) -> None:
        self.conversation.finished(said, sentence=sentence, at_s=at_s)
        self._now.set()

    def agent_asks(self, question: str) -> None:
        if self._user is not None:
            self._user.asks(Question(question)).add_done_callback(self._answered)

    def _answered(self, answer: Future[str]) -> None:
        if not answer.cancelled() and self.say is not None:
            self.say(answer.result())

    def _look(self) -> None:
        try:
            while not (self.conversation.over or self._stop.is_set()):
                self._now.clear()
                due, said = _CLOCK.monotonic() + LOOK_EVERY_S, len(self.conversation.said)
                at_once = self.conversation.look()
                if len(self.conversation.said) > said and self.tell_said is not None:
                    self.tell_said()
                if not at_once:
                    _CLOCK.wait(self._now, max(0.0, due - _CLOCK.monotonic()))
            while self._cut_short and self.conversation.end():
                _CLOCK.sleep(LOOK_EVERY_S)
            if (self.conversation.over or self._cut_short) and not self._judged_once:
                # At once: what the agent does until the runner hears of the end is no part of it.
                self._judged = self.conversation.judge()
        except Exception as error:  # noqa: BLE001 - whatever it is: the runner's next read raises it
            self._broke = error

    def episode_over(self) -> str | bool:
        # Or the agent would get one more frame, as if there were nothing new, and go on with what is over.
        while self.conversation.finishing and self._looking.is_alive():
            _CLOCK.sleep(0.01)
        if self._broke is not None:
            raise self._broke
        return "conversation_over" if self.conversation.over else False

    def evaluation_snapshot(self) -> dict:
        # The task's own judging may take longer than a snapshot has: evaluate_snapshot waits for the rest.
        self._cut_short = True
        self.conversation.says_no_more()
        self._end_looks(within_s=_JUDGED_WITHIN_S)
        if self._broke is not None:
            raise self._broke
        return {
            "kind": "conversation",
            "state": {"over": self.conversation.over},
            "judged": self._judged,
        }

    def evaluate_snapshot(self, snapshot: dict) -> dict:
        self._end_looks()
        if self._broke is not None:
            raise self._broke
        # What is judged once is judged here: the agent is gone and the machine still runs.
        judged = snapshot["judged"] or self._judged or self.conversation.judge()
        # As on a Mac, the share of the sentences done is what the episode earns.
        reward = {"resolved": judged["solved"], "reward": judged["progress"]}
        return {"evaluation_version": 1, **on_record(judged), **reward}

    def close(self) -> None:
        self._end_looks()
        self._used.close()

    def _end_looks(self, within_s: float | None = None) -> None:
        self._stop.set()
        self._now.set()
        if self._looking is not None:
            self._looking.join(within_s)
