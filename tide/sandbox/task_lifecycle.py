"""What the host knows of a registered task: what its adapter declares it can do, which of the
hooks the Task base class does not declare it has, and the order main() calls its lifecycle in.

The task runtimes (tasks/contract.py Task and the adapters that build tasks, tasks/adapters.py)
own their hooks: how a page starts, its protocol and its score. The runner, GuestEnvironment and
the two shells ask a TaskLifecycle and never probe the task themselves; nothing branches on its
category, only on its adapter's Capabilities. A hook is looked up when it is asked
for, so a task patched after the lifecycle was made is asked as it is then.
"""

from __future__ import annotations

import traceback
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from tide.sandbox.app_world import AppWorld


class EnvironmentInvalidError(RuntimeError):
    """Startup health checks failed; the result must not be attributed to the model."""


class TaskLifecycle:
    def __init__(self, task):
        self.task = task
        # What the user says while the agent works (tasks/contract.py UserMessage), as the task
        # declared it when provision() asked; nothing for a task without user_messages().
        self.user_messages = ()

    @property
    def category(self) -> str | None:
        """The task's category, for the log: "browser_game" for a game, "realtime" for a web
        task, "desktop" for a desktop application."""
        return getattr(self.task, "category", None)

    @property
    def debug_port(self) -> int | None:
        """The debugging port of the Chrome that shows the task's page."""
        return getattr(self.task, "dbg_port", None)

    @property
    def applied_seed(self):
        """The seed the task reports it applied; None when it has no seeded randomness."""
        return getattr(self.task, "applied_seed", None)

    @property
    def last_clock_advance(self) -> dict | None:
        """What the task's last token-clock advance or render reported, its render fence with it."""
        return getattr(self.task, "_last_clock_advance", None)

    @property
    def tempo(self) -> float | None:
        """The world tempo provision() was given; None without one."""
        return getattr(self.task, "tempo", None)

    @property
    def animation_fps(self) -> float | None:
        """How many animation frames the task's world draws in each of its seconds; None for a
        world that moves on by any amount at once."""
        return getattr(self.task, "animation_fps", None)

    @property
    def pace_clock(self):
        """The task's pace_clock(frames), by which the pacer moves its world on (tempo.py): it
        advances as advance_clock does, but does not wait until a rendered frame shows it.
        advance_clock itself for a task without one."""
        return getattr(self.task, "pace_clock", None) or self.task.advance_clock

    @property
    def app_world(self) -> AppWorld | None:
        """The world of a desktop application on a clock of its own (app_world.py), once it is
        provisioned; None for any other task, and for one on the native wall clock."""
        return getattr(self.task, "world", None)

    @property
    def agent_finished(self):
        """The task's agent_finished, for a done or a fail of the agent's in a task that asks for one
        (Task.agent_ends)."""
        return getattr(self.task, "agent_finished", lambda said, **when: None)

    @property
    def agent_asks(self):
        """The task's agent_asks, for a question of the agent's to its user (Task.user_answers)."""
        return getattr(self.task, "agent_asks", lambda question: None)

    @property
    def end_check(self):
        """The task's episode_over, GuestEnvironment's stop_check: the server-owned end of a web
        task, a game's terminal state or reached target. None when the task has none."""
        return getattr(self.task, "episode_over", None)

    @property
    def snapshot_reader(self):
        """The task's evaluation_snapshot, which the shells read at the freeze; None when the
        task has none (the Task base class has none)."""
        return getattr(self.task, "evaluation_snapshot", None)

    @property
    def frame_renderer(self):
        """The task's render_current_frame, which commits an action's pixels without moving the
        token clock; None when the task commits no frame."""
        renderer = getattr(self.task, "render_current_frame", None)
        return renderer if callable(renderer) else None

    @property
    def takes_clock_keys(self) -> bool:
        """Whether the task takes key input through the token clock (clock_key_event), as a
        game does."""
        return hasattr(self.task, "clock_key_event")

    @property
    def holds_clock_key(self):
        """The task's holds_clock_key(key): whether its clock_key_event can press this key and
        leave it down. None for a task whose clock_key_event takes every key, as a page's does."""
        return getattr(self.task, "holds_clock_key", None)

    @property
    def reload_discards_episode(self) -> bool:
        """Whether reloading the page discards the episode, as it restarts a game; a web task's
        server keeps its state across a reload."""
        return self.task.capabilities.reload_discards_episode

    def begin_gui_action(self):
        """Before a GUI action: the page barrier's snapshot, for a task that keeps logical time
        frozen until the business request the input causes completes (a web task); None for a
        task without one."""
        begin = getattr(self.task, "begin_gui_action", None)
        complete = getattr(self.task, "complete_gui_action", None)
        return begin() if callable(begin) and callable(complete) else None

    def complete_gui_action(self, snapshot):
        """After the GUI action whose barrier ``begin_gui_action`` returned ``snapshot``."""
        return self.task.complete_gui_action(snapshot)

    def clock_refusal(
        self, clock_mode: str, tokens_per_frame, tempo: float | None, machine=None
    ) -> str | None:
        """Why the task cannot run on this clock or at this world tempo; None when it can. A
        desktop application also needs a machine that can give it a clock: ``machine``, by default
        the one the task has been given."""
        if tempo is not None:
            needs, instead = f"world tempo {tempo:g}×", "without tempo (native wall clock)"
        elif clock_mode == "token":
            needs = f"the {'pause' if tokens_per_frame is None else 'token'} clock"
            instead = "on the wall clock"
        else:
            return None
        if not self.task.can_step:
            why = f"Task {self.task.task_id} cannot pause its world and advance it by frames"
            return f"{why}, which {needs} needs; run it {instead}"
        if hasattr(self.task, "app_time_s"):
            problem = (machine or self.task.machine).clock_problem()
            if problem is not None:
                return f"{problem}, which {needs} needs; run {self.task.task_id} {instead}"
        return None

    def provision(
        self, seed: int, clock_mode: str, fps: float, tokens_per_frame, tempo: float | None = None
    ) -> tuple:
        """Seed the task and configure its clock, then provision it: a game's provision reads both.
        Returns the task description and the URL main() opens with ``debug_port``, None when the
        task opened its own page. The token clock, and the pause clock that is the token clock
        with B unlimited, run only a task whose world can be paused and advanced by frames
        (clock_refusal); so does a world ``tempo``, under which the task's clock is the token
        clock's, moved by the pacer (tempo.py) instead of by tokens."""
        refusal = self.clock_refusal(clock_mode, tokens_per_frame, tempo)
        if refusal is not None:
            raise ValueError(refusal)
        if tempo is not None:
            self.task.tempo = tempo
            clock_mode, tokens_per_frame = "token", None
        self.task.configure_seed(seed)
        self.task.configure_clock(clock_mode, fps, tokens_per_frame)
        url = self.task.provision()
        description = self.task.description()  # some of it may be made up while it is set up
        user_messages = getattr(self.task, "user_messages", None)
        if user_messages is not None:
            self.user_messages = tuple(user_messages())
        return description, url

    def prepare_first_frame(self, clock_mode: str, clock) -> None:
        """Before the agent's initialize(): a fresh held episode for the first frame, then the
        task clock activated. main() restarts a wall-clock episode once more after initialize()
        (start_scored_episode), so this warm-up does not consume its scored action window; a
        world frozen here, by the token clock or for a tempo, consumes nothing. A failed restart
        raises EnvironmentInvalidError; ``clock`` waits for a web page's render."""
        if self._holds_episode():
            category = self.category
            try:
                baseline = self.task.reset_episode()
                print(f"[{category}] fresh episode reset; baseline={baseline}", flush=True)
                # An application runs until activate_clock freezes it.
                if not self._frozen(clock_mode) or self.app_world is not None:
                    self._wait_for_render(clock)
            except Exception:
                detail = traceback.format_exc()
                print(f"[{category}] fresh restart FAILED; run is invalid:\n" + detail, flush=True)
                raise EnvironmentInvalidError(
                    f"{category} episode restart failed before tick 0\n" + detail
                )
        self.task.activate_clock()
        print(f"[clock] {self.task.clock_snapshot()}", flush=True)

    def start_scored_episode(self, clock_mode: str, clock) -> tuple:
        """After the agent's initialize(), on the wall clock: restart the held episode in two
        phases, reset_episode() (reload, baseline, semantics, browser render) and start_episode(),
        which releases it. The origin start_episode() reports is the scored wall-clock origin, so
        no framework setup consumes the episode. Returns that origin and start_episode()'s record,
        (None, None) for a frozen world (the token clock, a tempo) and for a task that holds no
        episode. A failed restart raises EnvironmentInvalidError.

        A desktop application in a frozen world has had its reset; it has to run to release its
        episode, which start_frozen_episode does. Returns None and that one's record."""
        application = self.app_world is not None
        if not application and (self._frozen(clock_mode) or not self._holds_episode()):
            return None, None
        category = self.category
        try:
            if application:
                started = self.task.start_frozen_episode()
                print(f"[{category}] scored episode started, frozen; {started}", flush=True)
                return None, started
            baseline = self.task.reset_episode()
            print(
                f"[{category}] scored wall episode reset after adapter initialization; "
                f"baseline={baseline}",
                flush=True,
            )
            self._wait_for_render(clock)
            started = self.task.start_episode()
            origin = float(started["clock_origin"])
            print(f"[{category}] scored wall episode started; {started}", flush=True)
        except Exception:
            detail = traceback.format_exc()
            print(
                f"[{category}] scored wall restart FAILED; run is invalid:\n" + detail, flush=True
            )
            raise EnvironmentInvalidError(
                f"{category} episode restart failed after adapter initialization\n" + detail
            )
        return origin, started

    def start_paced_world(self, horizon_s: float, clock) -> float:
        """World tempo: the Unix time on ``clock`` at which the scored episode's second 0 falls:
        now for a world the pacer steps. An application is let go here, and its machine freezes
        it at ``horizon_s``."""
        if self.app_world is None:
            return clock.time()
        return self.app_world.run(self.tempo, horizon_s, clock)

    def _frozen(self, clock_mode: str) -> bool:
        """Whether the world stands still but for the advances tide makes."""
        return clock_mode == "token" or self.tempo is not None

    def _holds_episode(self) -> bool:
        return self.task.capabilities.reset_then_start

    def _wait_for_render(self, clock) -> None:
        """On the wall clock, wait for the page to show the episode a reset prepared."""
        wait_s = self.task.capabilities.reset_render_wait_s
        if wait_s:
            clock.sleep(wait_s)

    def evaluate(self, snapshot) -> dict:
        """The task's score of a frozen snapshot."""
        evaluate = getattr(self.task, "evaluate_snapshot", None)
        if evaluate is None:
            raise RuntimeError(f"task {self.task.task_id} cannot evaluate saved state")
        return evaluate(snapshot)
