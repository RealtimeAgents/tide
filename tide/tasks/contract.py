"""The task contract: the lifecycle and clock tide calls on a loaded task, and the capabilities its
adapter declares (adapters.py).

tide decides what to do with a task from its adapter's Capabilities, never from its category; a
desktop task says itself whether its world can be stepped (Task.can_step). The optional hooks keep
being looked up by name (sandbox/task_lifecycle.py): reset_episode, clock_key_event,
render_current_frame, pace_clock, begin_gui_action with complete_gui_action, episode_over,
evaluation_snapshot with evaluate_snapshot, captured_frame_is_current, and user_messages, which
returns the UserMessages of a task whose user speaks while the agent works.

evaluate_snapshot returns ``resolved``, a boolean, and ``evaluation_version``, an int, with whatever
else the task records of its score. tide checks the form of four optional keys (malformed_result)
and reports them. ``progress``, from 0 to 1, says how far the episode got, or is None when the result
has no partial score (progress.py). ``reward``, from 0 to 1, is what the trial earns where that is not
1 for a solved task and 0 for any other. The other two say when things happened, in world seconds:

- ``decisions``, a GradedDecision for each moment the task demanded a reaction. A moment that never
  came, that found nothing left to do, or whose window was still open, with nothing done, when the
  episode ended has no entry.
- ``checkpoints``, a Checkpoint for each step of the task, in the task's order.

None of them changes ``resolved``.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError, model_validator

from tide.entity.config import task_seed
from tide.sandbox.action_policy import ActionPolicy, browser_policy
from tide.tasks.task_format import NonEmpty, Number

if TYPE_CHECKING:
    from tide.evaluation.run_options import RunOptions
    from tide.sandbox.machine import Machine

Grade = Literal["correct", "wrong", "late", "missed"]
GRADES: tuple[str, ...] = get_args(Grade)


class GradedDecision(BaseModel):
    """One moment the task demanded a reaction, as the task graded it."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    id: NonEmpty
    # The window in which acting was right.
    opens_at_s: Number
    closes_at_s: Number
    # None when the agent did not act on it.
    acted_at_s: Number | None
    # correct: the right action, inside the window. late: the right action, after it. wrong: another
    # action, at any time. missed: no action.
    grade: Grade

    @model_validator(mode="after")
    def _grade_agrees_with_the_times(self):
        opens, closes, acted = self.opens_at_s, self.closes_at_s, self.acted_at_s
        if closes < opens:
            raise ValueError("closes_at_s is before opens_at_s")
        if (self.grade == "missed") is not (acted is None):
            raise ValueError("acted_at_s is null when the grade is missed, and only then")
        if self.grade == "correct" and not opens <= acted <= closes:
            raise ValueError("the grade is correct, but acted_at_s is outside the window")
        # At closes_at_s itself the task decides whether the window still took the action.
        if self.grade == "late" and acted < closes:
            raise ValueError("the grade is late, but acted_at_s is before closes_at_s")
        return self


class Checkpoint(BaseModel):
    """One step of the task."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    id: NonEmpty
    # None when the step was not reached.
    reached_at_s: Number | None


_RESULTS = {
    "progress": TypeAdapter(Annotated[Number, Field(ge=0, le=1)] | None),
    "reward": TypeAdapter(Annotated[Number, Field(ge=0, le=1)]),
    "decisions": TypeAdapter(list[GradedDecision]),
    "checkpoints": TypeAdapter(list[Checkpoint]),
}


def malformed_result(evaluation: dict) -> tuple[str, str] | None:
    """The first of the evaluation's optional results that is malformed, and what is wrong with
    it; None when none is."""
    for name, form in _RESULTS.items():
        if name not in evaluation:
            continue
        try:
            entries = form.validate_python(evaluation[name])
        except ValidationError as error:
            return name, "; ".join(
                f"{'.'.join(map(str, (name, *found['loc'])))}: {found['msg']}"
                for found in error.errors()
            )
        if name in ("progress", "reward"):
            continue
        ids = [entry.id for entry in entries]
        if len(set(ids)) != len(ids):
            return name, f"{name}: two entries share an id: {ids}"
    return None


@dataclass(frozen=True)
class Capabilities:
    """What every task of one adapter can do."""

    # reset_episode() prepares a held fresh episode, which start_episode() releases.
    reset_then_start: bool = False
    # On the wall clock, how long the page takes to show the episode a reset prepared.
    reset_render_wait_s: float = 0.0
    # Reloading the page discards the episode or breaks it off, so the page-reload shortcuts are
    # refused.
    reload_discards_episode: bool = False
    # The world can be frozen (pause) and moved on by frames (advance_clock): the token clock, the
    # pause clock and a world tempo need both. A desktop application's can when its task says so
    # (tasks/desktop_app.py app_time_s), whatever its adapter declares here.
    pause: bool = False
    advance: bool = False


@dataclass(frozen=True)
class UserMessage:
    """Something the user says in the middle of the task: a correction, an addition, a stop. tide
    says it once, ``at_s`` world seconds into the episode, or the first time ``when()`` is true,
    which is asked after each state read that found the task not over (episode_over), on the same
    thread, so it can judge by what that read fetched. A turn-based agent gets it on its next
    frame, a streaming one at once (docs/evaluation.md).

    A task's user_messages() is asked once, after its seed is set and it is provisioned. The
    snapshot evaluate_snapshot() gets then has ``user_messages``: for each, in the order declared,
    its ``text``, ``said_at_s`` and ``received_at_s`` in world seconds, and the ``decision`` whose
    frame brought it, turn-based; None for what did not happen."""

    text: str
    at_s: float | None = None
    when: Callable[[], bool] | None = None
    # Called with the world second at which the agent got it, at once and on another thread.
    received: Callable[[float], None] | None = None

    def __post_init__(self) -> None:
        if (self.at_s is None) == (self.when is None):
            raise ValueError("a user message has either a time (at_s) or a condition (when)")


class Task:
    seed = 42
    # Seed the environment reports it actually applied; None when it exposes no seeded randomness.
    # A task that plays the same content whatever the seed sets None, or the seed it always plays,
    # in reset_episode; a report over seeds then says that its seeds are repeats
    # (evaluation/harbor/seeds.py).
    applied_seed = None

    def configure_seed(self, seed: int = 42) -> None:
        self.seed = task_seed(seed)

    task_id = ""
    # What the runner sets before provision(): the machine the episode runs on, started; the directory
    # of the episode's records; and whether a person plays.
    machine: Machine
    episode_dir: Path
    person = False
    # Set by the runner while the episode runs, for a task that knows it when the user says something:
    # it asks the ``when`` of every user message now, and not with the next state read.
    tell_said: Callable[[], None] | None = None
    # What tide sets from the task's [metadata.tide] and its adapter when it loads the task
    # (catalog.py load_task).
    category = ""  # "browser_game" | "realtime" | "desktop"
    capabilities = Capabilities()
    # The keys the task takes: None for any key, () for the mouse alone.
    keys: tuple[str, ...] | None = None
    # Whether the task sheet offers key_down and key_up.
    key_down_up = False
    # The world seconds per real second tide keeps the world at (sandbox/tempo.py), set before
    # provision(); the task's clock is then configured as on the token clock. None without a tempo.
    tempo: float | None = None
    # The task's [metadata.tide.interactables] as task_format.py checked them; None when it
    # declares none.
    interactables: dict | None = None
    # How many animation frames the world draws in each of its seconds, one at a time, as a page's
    # do; None for a world that moves on by any amount at once, as a web task's server does.
    animation_fps: float | None = None
    # Part of the URL of the page the task plays in, by which the scene capture finds that page
    # among Chrome's targets; "" when the task does not say.
    page_target_hint = ""
    # Whether the user says more while the episode runs, which the task sheet tells the agent.
    user_speaks = False
    # Whether the user answers what the agent asks in words, which the task gets by agent_asks.
    user_answers = False
    # Set by the runner while the episode runs: has the user say something now, such as an answer.
    say: Callable[[str], None] | None = None
    # Seconds of the time limit that the agent is not told of, as its task is over before them.
    untold_s = 0.0
    # Whether nobody can do it without hearing what the desktop plays.
    needs_sound = False
    # Whether the agent says when it has finished, by a done or a fail, which the task gets by agent_finished.
    agent_ends = False

    def agent_finished(
        self,
        said: Literal["done", "fail"],
        *,
        sentence: str | None = None,
        at_s: float | None = None,
    ) -> None:
        """With ``agent_ends``: the agent has sent a done or a fail, or a person pressed the button for it. With which
        ``sentence``, by its id, or ``at_s`` which second of the episode, is said where it is told later than that."""

    def agent_asks(self, question: str) -> None:
        """With ``user_answers``: the agent asks its user this. ``say`` gives the answer, once there is one."""

    def machine_problem(self, machine: Machine) -> str | None:
        """Why it cannot be played on ``machine``, which has not started; None when it can."""
        return None

    def run_options(self, options: RunOptions, *, person: bool = False) -> RunOptions:
        """What an episode of it runs with, of the ``options`` given, for a ``person`` or for an agent.
        ValueError for an option it does not take."""
        return options

    def sentences(self) -> list[dict] | None:
        """What the user has said so far and what came of it, for the page of a person who plays
        (conversation.py Step.shown); None for a task that asks for one thing alone."""
        return None

    def skip(self, sentence: str) -> None:
        """The person gives up the sentence with this id."""

    def close(self) -> None:
        """After the episode, however far it came: let go of what it opened on this computer."""

    @property
    def can_step(self) -> bool:
        """Whether the task's world can be paused and advanced by frames, which the token clock,
        the pause clock and a world tempo need."""
        return self.capabilities.pause and self.capabilities.advance

    def configure_clock(
        self, mode: str = "wall", fps: float = 1.0, tokens_per_frame: int | None = None
    ) -> dict:
        """Configure the benchmark clock shared by every task.

        ``mode=token`` means that wall time must not advance task state.  Concrete
        backends extend :meth:`activate_clock` and :meth:`advance_clock` on top of this
        logical frame counter.
        ``tokens_per_frame`` is the simulated generation rate B used by the harness, not a
        per-decision response limit. ``None`` is unlimited B: output length adds no action delay;
        after applying the action to the observed state, the harness advances exactly one frame.
        """
        if mode not in {"wall", "token"}:
            raise ValueError(f"unsupported clock mode: {mode!r}")
        if fps <= 0:
            raise ValueError("fps must be positive")
        if tokens_per_frame is not None and tokens_per_frame <= 0:
            raise ValueError("tokens_per_frame must be positive or None")
        self._clock_config = {
            "mode": mode,
            "fps": float(fps),
            "tokens_per_frame": tokens_per_frame,
            "frame": 0,
            "active": False,
        }
        return self.clock_snapshot()

    def activate_clock(self) -> dict:
        config = getattr(self, "_clock_config", None)
        if config is None:
            self.configure_clock()
            config = self._clock_config
        config["active"] = True
        return self.clock_snapshot()

    def start_episode(self) -> dict:
        """Release the episode prepared by ``reset_episode`` and report the scored origin.

        ``reset_episode`` prepares a held episode; every framework setup step runs before this
        call. ``clock_origin`` is the Unix time at which task state began to advance (never later
        than the true start). ``start_hold`` is False when the backend could not hold the episode,
        in which case the origin is the reset instant and setup time counts against the agent.
        """
        return {"clock_origin": time.time(), "start_hold": True}  # noqa: TID251

    def advance_clock(self, frames: float = 1) -> dict:
        config = getattr(self, "_clock_config", None)
        if config is None or not config.get("active"):
            raise RuntimeError("task clock must be configured and activated before advancing")
        if (
            not isinstance(frames, (int, float))
            or isinstance(frames, bool)
            or not math.isfinite(frames)
            or frames < 0
        ):
            raise ValueError("frames must be a non-negative finite number")
        config["frame"] += frames
        if abs(config["frame"] - round(config["frame"])) < 1e-9:
            config["frame"] = round(config["frame"])
        return self.clock_snapshot()

    def clock_snapshot(self) -> dict:
        config = dict(
            getattr(
                self,
                "_clock_config",
                {
                    "mode": "wall",
                    "fps": 1.0,
                    "tokens_per_frame": None,
                    "frame": 0,
                    "active": False,
                },
            )
        )
        config["world_time_s"] = round(config["frame"] / config["fps"], 9)
        config["tokens_per_world_second"] = (
            None
            if config["tokens_per_frame"] is None
            else config["tokens_per_frame"] * config["fps"]
        )
        return config

    def description(self) -> str:
        raise NotImplementedError

    def provision(self):
        raise NotImplementedError  # -> url | None

    def interactable_providers(self) -> tuple:
        """Public task-owned affordance enrichments; DOM geometry remains observation-owned. The
        keys a task takes are its keyboard actions."""
        return ({"type": "keyboard", "keys": tuple(self.keys)},) if self.keys else ()

    def action_policy(self, scene_capture) -> ActionPolicy:
        """The rules GuestEnvironment checks the model's actions against, and how key input keeps
        the task's focus (sandbox/action_policy.py): by default those of a page in Chrome, which
        ``scene_capture`` finds and focuses."""
        return browser_policy(scene_capture, self.capabilities)
