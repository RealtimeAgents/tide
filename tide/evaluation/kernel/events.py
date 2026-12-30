"""What the event kernel is told, and what it asks the shell to do.

Events are facts handed to the kernel: the results of commands the shell ran, and records that
other threads post through the inbox. Commands are what the kernel wants done next. The kernel
itself never reads a clock, starts a thread or calls the environment or the model; the shell does,
and hands the results back as events.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, IntEnum
from typing import Any, ClassVar

from tide.entity.actions import Action


class Clock(str, Enum):
    """The clock a timer is due by."""

    # Environment ticks on the token clock, which only the kernel moves; seconds since the episode
    # origin on the wall clock.
    SEMANTIC = "semantic"
    # Watchdogs, in seconds. On the wall clock it is the semantic clock, but under a world tempo,
    # whose world seconds are not real ones.
    OPS = "ops"


class Priority(IntEnum):
    """Order of entries due at the same time, so that an end beats a landing at that instant."""

    CONTROL = 0  # invalidation, the environment's end, the deadline, an interruption
    COMPLETION = 1  # a generation finished, an action executed, the clock advanced
    START = 2  # the next frame, a periodic end check


@dataclass(frozen=True)
class EndCause:
    """What one cause of an episode's end comes to."""

    stop_reason: str | None  # None for the task's own end, whose reason the task names
    not_applied: str  # the status of an action it keeps from landing


# By the end causes of the kernel (core.py Kernel.end): the run's stop reason and the status of an
# action the end keeps from landing. The horizon keeps an action from landing before it ends the
# episode, at the next loop top.
END_CAUSES = {
    "environment": EndCause(None, "not_applied_terminal"),
    "deadline": EndCause("time_limit", "not_applied_time_limit"),
    "horizon": EndCause("tick_limit", "not_applied_tick_limit"),
    "action_limit": EndCause("action_limit", "not_applied_action_limit"),
    "cost_limit": EndCause("cost_limit", "not_applied_cost_limit"),
    "invalid": EndCause("invalid_run", "invalid_run"),
}


@dataclass(frozen=True)
class Entry:
    """One episode-log record. ``seq`` is assigned by the kernel only, in handling order."""

    seq: int
    semantic: float
    ops: float
    kind: str
    data: Any


@dataclass(frozen=True)
class Timer:
    """A wait the kernel set: due at ``at`` on ``clock``."""

    kind: str
    clock: Clock
    at: float
    data: dict = field(default_factory=dict)


# ---- events -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Invalidated:
    """A non-model failure. The run is never scored."""

    category: str
    reason: str
    detail: str | None = None

    priority: ClassVar[Priority] = Priority.CONTROL


@dataclass(frozen=True)
class EndChecked:
    """The environment's answer to CheckEnd. Asking also samples a game's score. A failed read
    is no end, only a failure toward the reads in a row, so it is handled in its turn, as an
    answer is: the count follows the order of the reads."""

    request: int
    ended: bool = False
    reason: str | None = None  # the task's terminal reason, when it names one
    error: str | None = None

    @property
    def priority(self) -> Priority:
        return Priority.CONTROL if self.ended else Priority.COMPLETION


@dataclass(frozen=True)
class FrameCaptured:
    """One captured frame: its tick, its timestamp and its identity. The timestamp is semantic
    seconds since the episode origin on the wall clock and world seconds on the token clock,
    whose readings are ticks (evaluation/shell.py)."""

    observation_id: str | None = None
    tick: float = 0.0
    timestamp: float | None = None
    # Producer identity (observation id, tick, screenshot digest) for the frozen-stream check.
    fingerprint: tuple = ()
    error: str | None = None

    @property
    def priority(self) -> Priority:
        return Priority.CONTROL if self.error else Priority.COMPLETION


@dataclass(frozen=True)
class GenerationResult:
    """What the kernel needs of one generation's result."""

    action: Action | None = None
    # Complete output tokens to charge to the token clock, chosen by the shell in the runner's
    # source order (episode_records.py clock_output_tokens); None when the provider reported none.
    output_tokens: int | None = None
    # The agent's decision latency in real seconds, charged on the wall clock.
    latency: float = 0.0
    protocol_failure: str | None = None
    # An unusable result: the generation's own failure, or an invalid inspection proof, in the
    # runner's order (episode_records.py result_invalid).
    invalid: Invalidated | None = None
    # Of a reply that lists several actions, all of them, ``action`` first; None for one action.
    actions: tuple[Action, ...] | None = None
    # What the agent says it has spent on the episode so far, for a cost limit (limits.py).
    spent_usd: float | None = None


@dataclass(frozen=True)
class GenerationFinished:
    """The worker's result for one generation, stale unless that generation is still in flight."""

    generation: int
    result: GenerationResult

    priority: ClassVar[Priority] = Priority.COMPLETION


@dataclass(frozen=True)
class ActionExecuted:
    """The environment ran an action. On the token clock a key tap moves the tick itself and checks
    for the end after each step of it."""

    decision: int
    result: Any = None  # the environment's execution record
    held_keys: tuple[str, ...] = ()  # token clock: key identities a hold_key or key_down now holds
    held_until: float | None = None  # wall clock: when a hold_key's keys go up, in semantic seconds
    rejection: str | None = None  # the guest refused the action; the run stays valid
    error: str | None = None  # the environment failed; the run is invalid
    # The state reads of a tap's end checks, in order, each (ended, reason, error): an answer and
    # the task's reason when it names one, or (False, None, the error) for one that failed. They
    # count toward the failed reads in a row like the kernel's own checks. One that saw the end
    # stopped the tap's advance, and the episode ends at the tick the action finished, by the
    # task's reason.
    end_checks: tuple[tuple[bool, str | None, str | None], ...] = ()
    # Native streaming: when the action took the environment and when it returned, in semantic
    # seconds, as the action lane read them. None on the turn-based clocks, and for a run that
    # failed before the action was read.
    started_at: float | None = None
    finished_at: float | None = None
    # Token clock: the key identities a key_up released, whose leases end with it.
    released_keys: tuple[str, ...] = ()

    @property
    def priority(self) -> Priority:
        return Priority.CONTROL if self.error else Priority.COMPLETION


@dataclass(frozen=True)
class ClockStepped:
    """The environment advanced the clock by one AdvanceClock step. (ClockAdvanced is the name of
    the trace record the policy writes for a whole move.)"""

    error: str | None = None

    @property
    def priority(self) -> Priority:
        return Priority.CONTROL if self.error else Priority.COMPLETION


@dataclass(frozen=True)
class KeysReleased:
    """The answer to ReleaseKeys, on the token clock; a release that failed carries its error
    and invalidates the run. On the wall clock the environment's own timer releases a hold's keys
    and reports only one that failed for good, after its retries, as an Invalidated
    (sandbox/actions.py GuestEnvironment._wall_release_due)."""

    keys: tuple[str, ...]
    error: str | None = None

    @property
    def priority(self) -> Priority:
        return Priority.CONTROL if self.error else Priority.COMPLETION


@dataclass(frozen=True)
class FrameRendered:
    """The zero-time render barrier ran; ``rendered`` is whether the task committed a frame."""

    rendered: bool = True
    error: str | None = None

    @property
    def priority(self) -> Priority:
        return Priority.CONTROL if self.error else Priority.COMPLETION


@dataclass(frozen=True)
class OutcomeCommitted:
    """The agent received the decision's outcome."""

    decision: int
    error: str | None = None

    @property
    def priority(self) -> Priority:
        return Priority.CONTROL if self.error else Priority.COMPLETION


@dataclass(frozen=True)
class SnapshotFrozen:
    """The scorer's snapshot was taken; the shell's clocks read ``at`` and ``ops_at`` when the
    read returned, but for a paced world, which stood still at ``at`` for it (episode_end.py
    stop_world). The shell may run other commands before the kernel handles this event."""

    at: float
    ops_at: float
    error: str | None = None

    @property
    def priority(self) -> Priority:
        return Priority.CONTROL if self.error else Priority.COMPLETION


# ---- commands ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class Record:
    """Write one episode-log entry. Entries arrive in ``seq`` order."""

    entry: Entry


@dataclass(frozen=True)
class SetTimer:
    """Wake the kernel once ``clock`` reads ``at``."""

    clock: Clock
    at: float


@dataclass(frozen=True)
class CheckEnd:
    """Ask the environment whether the episode is over; answer with EndChecked(request)."""

    request: int


@dataclass(frozen=True)
class Capture:
    """Capture one frame; answer with FrameCaptured."""


@dataclass(frozen=True)
class SampleFrames:
    """Wall clock, with frames_per_look: from now on take the screen at each environment tick from
    ``first`` on and before ``before``, for the next look to give. Nothing answers it: a frame
    that cannot be taken is left out (evaluation/earlier_frames.py)."""

    first: float
    before: float | None = None


@dataclass(frozen=True)
class TakeFrame:
    """Token clock, with frames_per_look: take the screen as the world stands, for the next look to
    give. Nothing answers it, as SampleFrames."""


@dataclass(frozen=True)
class StartGeneration:
    """Hand the last captured frame to the agent and start one generation on a worker."""

    generation: int
    decision: int
    observation_id: str | None
    remaining_clock_tokens: int | None  # the finite-B allowance left before the horizon
    # Turn-based: when the token clock's watchdog falls due, in operational seconds, and the wall
    # clock's deadline; None without one. The kernel's timers give the generation up there, and the
    # shell settles no result that came back past either (shell.py _late).
    bound_at: float | None = None
    deadline: float | None = None


@dataclass(frozen=True)
class AbortGeneration:
    """Interrupt a generation the kernel gave up on. Its late result will be discarded."""

    generation: int
    # Why: as GenerationAbandoned names it, the end's cause or the policy's own reason, but for
    # an invalidation the invalid run's reason, such as the provider watchdog's.
    reason: str


@dataclass(frozen=True)
class AcceptResult:
    """The generation's result counts: the shell keeps it for the decision's records."""

    generation: int


@dataclass(frozen=True)
class DiscardResult:
    """Drop a stale generation's result."""

    generation: int


@dataclass(frozen=True)
class Execute:
    """Run one action in the environment; answer with ActionExecuted.

    On the wall clock the environment's own timer releases the keys of a hold_key, outside the
    kernel, and the answer says when (sandbox/actions.py _execute_wall_hold)."""

    decision: int
    action: Action


@dataclass(frozen=True)
class AdvanceClock:
    """Token clock: advance the environment by ``step`` ticks; answer with ClockStepped."""

    step: float
    # Whether a failed step counts as an error of the decision loop: all but a wait action's own
    # steps, which are part of the action and fail it alone.
    escapes: bool


@dataclass(frozen=True)
class ReleaseKeys:
    """Token clock: release keys whose lease ended at this tick; answer with KeysReleased."""

    keys: tuple[str, ...]
    escapes: bool  # as AdvanceClock's


@dataclass(frozen=True)
class RenderFrame:
    """Token clock: commit the action's pixels without advancing time; answer with FrameRendered."""


@dataclass(frozen=True)
class ListedOutcome:
    """What came of one action of a list. ``action`` and ``protocol_failure`` are as Outcome's."""

    action: Action
    status: str
    detail: str
    protocol_failure: str | None


@dataclass(frozen=True)
class Outcome:
    """What one decision came to, for the agent's feedback and the lifecycle record."""

    decision: int
    status: str
    detail: str
    terminal_after_action: bool
    action_clock_position: float
    next_observation_tick: float
    dropped_intermediate_frames: int
    post_action_rendered: bool
    # Seconds from the capture of the frame the action was decided on until the action landed, on
    # the turn-based clocks (simulated seconds on the token clock); until it arrived on streaming,
    # which may be before it executes. The lifecycle record's
    # frame_age_at_action_s either way.
    frame_age_s: float | None
    token_delay_frames: float | None
    action_output_tokens: int | None
    post_horizon_output_tokens: int
    # The action the decision came to, a DONE or FAIL already the wait it became, and its protocol
    # failure, whatever came of it: the status says whether it was executed, as in today's
    # lifecycle record. Both are None when it came to no action.
    action: Action | None = field(default=None, compare=False)
    protocol_failure: str | None = field(default=None, compare=False)
    # Streaming: the call the action came in, and when the message carrying it came off the wire,
    # in semantic seconds. None on turn-based decisions, and for a reply that came to no action.
    call_id: str | None = None
    arrived_at: float | None = None
    # Turn-based, of a list: what came of each of its actions, in order, those that did not run
    # too. ``status``, ``detail`` and ``action`` are then those of the action the list stopped at.
    listed: tuple[ListedOutcome, ...] | None = None


@dataclass(frozen=True)
class Commit:
    """Report the decision's outcome to the agent; answer with OutcomeCommitted."""

    outcome: Outcome


@dataclass(frozen=True)
class FreezeSnapshot:
    """Take the scorer's snapshot now; answer with SnapshotFrozen. The turn-based shell takes it
    on its own thread, after the operation that thread ran across the end; the streaming shell
    takes it next after the action executing, waiting for it, and a capture alongside it, at most
    the larger of the action's budget and a capture's (evaluation/streaming_shell.py
    ``_freeze``)."""


@dataclass(frozen=True)
class ReleaseInputs:
    """Release every held key and mouse button, after the snapshot."""


@dataclass(frozen=True)
class Termination:
    """How the episode ended. Reports and metrics read this, not the clock after teardown.

    Semantic times are environment ticks on the token clock and seconds since the origin on the
    wall clock; the shell writes them as world seconds in the run's termination record."""

    stop_reason: str
    cause: str  # the first end signal
    # Semantic time by rule: the deadline, the horizon, the answering check, or the time of the
    # first end signal's handling for the other causes; a later invalidation leaves it unchanged.
    ended_at: float
    snapshot_at: float | None  # semantic time the snapshot was taken; None when it failed
    ops_ended_at: float
    ops_snapshot_at: float | None
    invalid: Invalidated | None


@dataclass(frozen=True)
class Finish:
    """The episode is over; nothing more will be asked."""

    termination: Termination
    # What the turn-based policy counted for the run summary: the deliberation charged to the
    # world, in seconds, and on the token clock the input frames the decisions crossed
    # unobserved. A streaming episode counts neither.
    think_spent: float = 0.0
    dropped_intermediate_frames: int = 0
