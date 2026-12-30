"""The streaming interaction policy: an agent that gets frames while its actions arrive at any time.

Wall clock only, which the config insists on, so the two clocks are one, but under a world tempo:
then the deadline, the two grids and the actions run in world seconds. Frames are captured on
the input-frame grid and pushed to the agent one at a time. A frame captured while one is being
pushed waits in a single slot and a newer one takes its place; the older one counts as dropped, as
does a grid point that comes while the capture before is still under way or passes before it can
be handled. The whole episode is one generation, the reply: it starts once the first frame went in,
hands over each of its actions as it comes, with the call it came in and the time it came, and is
given up at the end.

One action executes at a time; one that arrives meanwhile waits in a single slot, and a newer one
takes its place and supersedes it. Two refusals keep an action from executing: the episode is
over or past its deadline, or the frame it names cannot be found. An
action executes only once a read asked since it arrived, or at that very reading, said the task
goes on: it holds the execution lane, not the slot, while the read asked for it
runs. A call the agent cancels is withdrawn while its action waits or holds the lane for that
read; one that executed is recorded as it ran. A wait ends where it arrives and goes neither into
the execution lane nor into its slot. With an ``action_delay_s`` each action lands that much after
it arrived, on a timer of its own: actions come to the lane and its slot in the order they arrived
in and as far apart, and one that has not landed is withdrawn as the one waiting is.
A refusal, which lands nothing, is not delayed. A frame the agent did not take invalidates the run.

The state is read at most once an environment frame, at the frame's grid point,
once more right before an action that arrived since the last read, and once more right after every
action executed. The read before an action finds whether the task ended before it executes, as the
turn-based clock reads right before landing (turns.py ``_pre_checked``); an end it finds, and the
failure of a third read in a row, are dated when it was asked. The read after an action
settles it, as the one that ended the task or not, before anything else runs, so nothing executes
once the task has ended but after a failed read, which tells nothing, as on the turn-based clock
(turns.py ``_end_checked``). It stands for one right as the action finished: an end it finds is
dated there, and the deadline waits for it, as the turn-based clock reads right then. A failed read
counts as the frame's.
Three failed reads in a row invalidate the run. Every outcome, the refusals included, is committed
to the agent as its feedback.

Captures, reads and actions run on lanes of their own. A capture runs beside either, so that frames
keep coming during a long action and a slow capture delays no action; a read and an action never
run at once, as the shell's lock has it (evaluation/env_lanes.py). The policy keeps to that itself:
a grid point's read, or an action arriving, that comes due while it cannot run waits, and goes in
the order it came due once what it waits for is answered. A read that waits for an action executing
holds nothing back, as the read after that action stands for it. So each operation takes the
environment when it is sent: a read samples the task, and an action presses its keys, at the time
the policy sent it, which is the time the policy judges it by; the shell reports when an action
really held the environment, and the records keep that.

The kernel freezes the snapshot at the first end signal. An action executing then finishes first,
and a capture out with it: the shell takes the snapshot next after them, bounded by the larger of
the action's budget and the capture's, as the turn-based shell takes it right after the
action on its one thread (evaluation/streaming_shell.py ``_freeze``). A push out holds up neither
the snapshot nor the finish, and a frame found invalid once the episode stopped changes nothing
(FrameFoundInvalid).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, ClassVar, Literal

from tide.entity.actions import Action, ActionType
from tide.entity.config import RunnerTimingConfig
from tide.entity.records import TraceEvent
from tide.evaluation.kernel.events import (
    END_CAUSES,
    ActionExecuted,
    Capture,
    CheckEnd,
    Clock,
    Commit,
    EndChecked,
    Execute,
    FrameCaptured,
    GenerationResult,
    Outcome,
    OutcomeCommitted,
    Priority,
)
from tide.evaluation.kernel.limits import UNKNOWN_COST, Limits
from tide.evaluation.kernel.messages import (
    TIMER,
    Message,
    MessageMet,
    MessagesReceived,
    UserMessages,
    UserSpoke,
)
from tide.evaluation.kernel.turns import (
    READ_FAILURE_LIMIT,
    _floor,
    _FrozenStream,
    recorded_config,
)

# Outcomes of an action that never executed, besides the end's (events.END_CAUSES) and
# a frame that cannot be found (interface/streaming.py INVALID_GROUNDING_FRAME).
SUPERSEDED = "superseded"  # a newer action took its place in the waiting slot
CANCELLED_CALL = "cancelled_call"  # the agent cancelled its call while it waited


@dataclass(frozen=True)
class StreamingConfig:
    """One streaming episode on the wall clock, in world seconds, ``tempo`` of them to a real one;
    None where the world runs by itself, and the two are one."""

    duration_s: float  # the task horizon in seconds
    env_fps: float = 1.0  # the end checks' cadence
    input_fps: float = 1.0  # frames fed to the model
    timing: RunnerTimingConfig = field(default_factory=RunnerTimingConfig)  # the frozen stream
    # The run's. A capture and an action run at once, which the wall clock's
    # environment lets them; on the token clock an action moves the clock a capture reads.
    clock_mode: Literal["token", "wall"] = "wall"
    tempo: float | None = None
    action_delay_s: float | None = None  # how much later than it would an action lands
    max_actions: int | None = None  # these two end the episode (limits.py)
    max_cost_usd: float | None = None
    messages: tuple[Message, ...] = ()  # what the user says in the middle of the task

    def __post_init__(self) -> None:
        # A grid of no rate divides by zero.
        for name in ("duration_s", "env_fps", "input_fps"):
            if not getattr(self, name) > 0:
                raise ValueError(f"{name} must be positive, not {getattr(self, name)!r}")
        if self.clock_mode != "wall":
            raise ValueError(f"native streaming runs on the wall clock, not {self.clock_mode!r}")


# ---- streaming's own events and commands -------------------------------------------------------


@dataclass(frozen=True)
class PushFrame:
    """Push a captured frame to the agent; answer with FramePushed."""

    observation_id: str | None


@dataclass(frozen=True)
class FramePushed:
    """The agent took the frame, or failed to."""

    observation_id: str | None
    sent_at: float | None = None  # semantic seconds the frame went out
    error: str | None = None

    priority: ClassVar[Priority] = Priority.COMPLETION


@dataclass(frozen=True)
class FrameGiven:
    """An external agent's look got the frame, for the first time: posted for the record alone."""

    observation_id: str
    given_at: float  # semantic seconds
    frame_age_s: float  # since its capture

    priority: ClassVar[Priority] = Priority.COMPLETION


@dataclass(frozen=True)
class FrameFoundInvalid:
    """The agent's side found the inspection of the frame pushed to it invalid, as for one whose
    elements kept changing while it was captured, and did not take the frame; posted before the
    push is answered. The run is invalid for it, as a turn-based decision on that frame makes it,
    unless the episode stopped first: the turn-based clock discards a decision's result, and the
    inspection in it, that comes after the end."""

    observation_id: str | None
    detail: str  # the inspection's protocol error

    priority: ClassVar[Priority] = Priority.CONTROL


@dataclass(frozen=True)
class ActionArrived:
    """One action of the agent's, handed over as soon as it comes, in the order they came, and each
    before a cancellation of its call."""

    generation: int
    action: Action | None  # None when its frame cannot be found
    arrived_at: float  # semantic seconds
    call_id: str | None = None  # the action's id, by which its outcome is told apart
    # The frame-table entry it names, and that frame's age when it arrived.
    frame: int | None = None
    frame_age_s: float | None = None
    frame_age_frames: int | None = None
    rejection: str | None = None  # frames.INVALID_GROUNDING_FRAME when its frame cannot be found
    detail: str = ""  # why: frames.MISSING_FRAME, INVALID_FRAME_SYNTAX or FRAME_NOT_IN_TABLE
    spent_usd: float | None = None  # as GenerationResult.spent_usd

    priority: ClassVar[Priority] = Priority.COMPLETION


@dataclass(frozen=True)
class AgentSpent:
    """What the agent has spent by now, with a reply that asked for nothing: it cost a request, too."""

    spent_usd: float | None

    priority: ClassVar[Priority] = Priority.COMPLETION


@dataclass(frozen=True)
class CallsCancelled:
    """The agent cancelled calls of its own. A completion like an arrival, so that it is handled
    after the arrivals of the calls it names, posted before it."""

    generation: int
    call_ids: tuple[str, ...]

    priority: ClassVar[Priority] = Priority.COMPLETION


class _Lane(str, Enum):
    """What the action lane, which one action holds at a time, is doing."""

    IDLE = "idle"
    PRE_CHECK = "pre_check"  # the read right before the action, due or out
    EXECUTE = "execute"  # the action's Execute is out
    POST_CHECK = "post_check"  # the read right after the action, due or out


@dataclass
class _Action:
    index: int  # in arrival order over the episode
    arrival: ActionArrived
    action: Action | None  # a DONE or FAIL became a wait
    protocol_failure: str | None = None
    landed_at: float | None = None  # when it came to the lane: its arrival, but for the delay
    reads_from: int = 0  # the first end check whose answer may let it execute
    started_at: float | None = None
    finished_at: float | None = None
    status: str | None = None
    execution_result: Any = None
    superseded_by: int | None = None


# The one decision the records and outcomes of a streaming episode name: its reply.
DECISION = 0


class StreamingPolicy:
    """Rules of one streaming episode; ``Kernel(StreamingPolicy(config))`` runs it."""

    def __init__(self, config: StreamingConfig) -> None:
        self.config = config
        self.merged_clocks = config.tempo is None
        self.kernel = None
        self.actions: list[_Action] = []
        self.current: _Action | None = None  # the action holding the lane
        self._lane = _Lane.IDLE  # what it does with it
        self.waiting: _Action | None = None  # the newest action that arrived meanwhile
        self._delayed: dict[int, _Action] = {}  # by the timer each lands at, in arrival order
        # Arrived, or landed, while the end waited for a read, or arrived once a limit was reached.
        self._late: list[_Action] = []
        self.limits = Limits(config)
        self._held_until = 0.0  # when the last key hold ends
        self.dropped_frames = 0
        self._calls: dict[str, _Action] = {}  # call id -> its action
        self._replying = False  # the reply has started
        self._capturing = False
        self._pushing: FrameCaptured | None = None
        self._queued: FrameCaptured | None = None  # the newest frame captured meanwhile
        self._asked: dict[int, float] = {}  # the end check out: request -> semantic time asked
        self._last_asked: tuple[int, float | None] = (0, None)  # the newest end check, when asked
        self._read_on = 0  # the newest end check whose answer let the episode go on
        # The read and the action waiting that came due while they could not run, in that order.
        self._line: list[str] = []
        self._read_frame: int | None = None  # the environment frame read last
        self._deadline_due = False  # the deadline passed while a read asked before it was out
        self._failed_reads = 0  # state reads failed in a row
        self._feedback: list[Outcome] = []  # resolved in this step, committed at its end
        self._commits = 0  # commits not answered yet
        self.messages = UserMessages(config.messages, 1.0)
        self._frozen = _FrozenStream(config.timing.observation_freeze_n)

    @property
    def settled(self) -> bool:
        """Nothing is out whose answer can still change the run: an action executing, a capture
        or an end check whose failure invalidates it, or feedback. A push changes nothing of it
        then: a frame found invalid once the episode stopped is not judged (``_found_invalid``)."""
        return (
            self._lane is _Lane.IDLE
            and not self._capturing
            and not self._asked
            and not self._commits
        )

    @property
    def totals(self) -> dict:
        """None of the turn-based counts Finish carries: no budget is charged, and the frames
        dropped here are counted otherwise (``dropped_frames``)."""
        return {}

    # ---- kernel callbacks -------------------------------------------------------------------

    def start(self, kernel) -> None:
        self.kernel = kernel
        kernel.record("StreamingPolicyStarted", **recorded_config(self.config))
        kernel.set_timer("deadline", Clock.SEMANTIC, self.config.duration_s, Priority.CONTROL)
        self._schedule("end_check", self.config.env_fps)
        self._schedule("next_frame", self.config.input_fps)
        self.messages.start(kernel)
        self._due("read")
        self._proceed()
        self._capture()

    def on_event(self, event) -> None:
        match event:
            case EndChecked():
                self._end_checked(event)
            case FrameCaptured():
                self._captured(event)
            case FramePushed():
                self._pushed(event)
            case FrameFoundInvalid():
                self._found_invalid(event)
            case ActionArrived():
                self._arrived(event)
            case AgentSpent():
                self._spent(event)
            case CallsCancelled():
                self._calls_cancelled(event)
            case ActionExecuted():
                self._executed(event)
            case OutcomeCommitted():
                self._committed(event)
            case MessageMet():
                if not self._stopped():
                    self._say(event.number)
            case UserSpoke():
                if not self._stopped():
                    self._say(self.messages.add(event.text))
            case MessagesReceived():
                self.messages.received(event)
        self._report()

    def on_result(self, result: GenerationResult) -> None:
        """The reply ended before it was given up, which it does only when it fails."""
        invalid = result.invalid
        self.kernel.invalidate(invalid.category, invalid.reason, invalid.detail)
        self._report()

    def on_timer(self, handle: int, timer) -> None:
        kernel, config = self.kernel, self.config
        if timer.kind == "deadline":
            self._apply_deadline(at_its_timer=True)
        elif timer.kind == "end_check":
            if not self._stopped():
                if self._frame() != self._read_frame:
                    self._due("read")
                    self._proceed()
                self._schedule("end_check", config.env_fps)
        elif timer.kind == "next_frame":
            if not self._stopped():
                if self._used_up():
                    return kernel.end(self.limits.reached, kernel.semantic)
                # The grid points that passed before this one could be handled are skipped.
                fps = config.input_fps
                for _ in range(_floor(kernel.semantic * fps) - _floor(timer.at * fps)):
                    self._drop(None, "late")
                if self._capturing:
                    # The capture before is still under way: this one is skipped.
                    self._drop(None, "capture_busy")
                else:
                    self._capture()
                self._schedule("next_frame", fps)
        elif timer.kind == "landing":
            a = self._delayed.pop(handle)
            if not self._over(a):
                self._land(a)
        elif timer.kind == TIMER:
            self._say(timer.data["number"])
        self._report()

    def on_end(self) -> None:
        """The action whose read before it was due, the action waiting, and those that have not
        landed, will not execute; an action whose read after it was due is the episode's last, and
        one executing settles when its answer arrives."""
        if self._queued is not None:
            self._drop(self._queued.observation_id, "ended")
            self._queued = None
        self._line.clear()
        self._deadline_due = False
        if self._lane is _Lane.POST_CHECK:
            self._resolve(self._free(), "applied", terminal_after_action=True)
        elif self._lane is _Lane.PRE_CHECK:
            self._resolve(self._free(), self._ended())
        if self.waiting is not None:
            waiting, self.waiting = self.waiting, None
            self._resolve(waiting, self._ended())
        late, self._late = [*self._late, *self._delayed.values()], []
        self._delayed.clear()
        for a in sorted(late, key=lambda a: a.index):
            self._resolve(a, self._ended())
        self._report()

    def _say(self, number: int) -> None:
        self.messages.say(number)
        self.messages.deliver()

    # ---- the environment ----------------------------------------------------------------------

    def _due(self, operation: str) -> None:
        if operation not in self._line:
            self._line.append(operation)

    def _proceed(self) -> None:
        """Start the read or the action that came due, in that order, as far as what is out lets
        it: a read waits for the action out, and an action for the read out. The action waiting
        may have been withdrawn meanwhile. It executes once a read asked since it
        arrived, or at that very reading, said the task goes on: none did, and it takes the lane
        for the read before it, which goes first. Past the deadline only the read after an action
        goes, which the end waits for."""
        if self._stopped():
            if self._deadline_due and self._lane is _Lane.POST_CHECK and not self._asked:
                self._ask()
            return
        for operation in list(self._line):
            if self._asked:
                return
            if operation == "read":
                if self._lane is not _Lane.EXECUTE:
                    self._ask()
            elif self._lane is _Lane.IDLE:
                self._line.remove(operation)
                if self.waiting is not None:
                    waiting, self.waiting = self.waiting, None
                    if self._read_on >= waiting.reads_from:
                        self._execute(waiting)
                    else:
                        self.current, self._lane = waiting, _Lane.PRE_CHECK
                        if "read" in self._line:
                            self._line.remove("read")
                        self._line.insert(0, "read")
                        return self._proceed()

    # ---- frames -----------------------------------------------------------------------------

    def _capture(self) -> None:
        self._capturing = True
        self.kernel.emit(Capture())

    def _captured(self, event: FrameCaptured) -> None:
        self._capturing = False
        kernel = self.kernel
        # Also once the episode is over: the capture was under way at the end, and every frame
        # captured is judged, failed or frozen, as on the turn-based clock; a good one is dropped.
        if event.error is not None:
            return kernel.invalidate("environment", "observation_capture_failed", event.error)
        if self._frozen.observe(event.fingerprint, kernel.ops):
            return kernel.invalidate(
                "environment", "observation_stream_frozen", repr(event.fingerprint)
            )
        if self._stopped():
            self._drop(event.observation_id, "ended")
        elif self._pushing is None:
            self._push(event)
        else:
            if self._queued is not None:
                self._drop(self._queued.observation_id, "superseded")
            self._queued = event

    def _drop(self, observation_id: str | None, reason: str) -> None:
        self.dropped_frames += 1
        self.kernel.record(
            "FrameDropped",
            observation_id=observation_id,
            reason=reason,
            dropped=self.dropped_frames,
        )

    def _push(self, frame: FrameCaptured) -> None:
        self._pushing = frame
        self.kernel.emit(PushFrame(frame.observation_id))

    def _pushed(self, event: FramePushed) -> None:
        kernel = self.kernel
        frame, self._pushing = self._pushing, None
        # Dropped also once the episode is over: every frame captured goes in or is dropped, but
        # one that invalidates the run and one in a push still out when the run finishes. A push
        # that fails once the episode ended, as that of a frame found invalid does, is no failed
        # push: the end kept its frame out.
        if event.error is not None:
            self._drop(frame.observation_id, "push_failed" if kernel.ending is None else "ended")
        if self._stopped():
            return
        if event.error is not None:
            return kernel.invalidate("provider", "frame_push_failed", event.error)
        if not self._replying:  # it waits for the first frame
            self._replying = True
            kernel.start_generation(DECISION, frame.observation_id, frame.tick, None)
        if self._queued is not None:
            queued, self._queued = self._queued, None
            self._push(queued)

    def _found_invalid(self, event: FrameFoundInvalid) -> None:
        """Judged only before the episode stopped, whether it finishes before the push is
        answered or not."""
        if not self._stopped():
            self.kernel.invalidate("harness", "inspection_protocol_error", event.detail)

    # ---- actions ----------------------------------------------------------------------------

    def _arrived(self, event: ActionArrived) -> None:
        action, protocol_failure = event.action, None
        # There are no terminal actions here either: a DONE or FAIL is a wait.
        if action is not None and action.action_type in (ActionType.DONE, ActionType.FAIL):
            action, protocol_failure = Action.wait(), "unsupported_terminal_action"
        a = _Action(len(self.actions), event, action, protocol_failure)
        self.actions.append(a)
        if event.call_id is not None:
            self._calls[event.call_id] = a
        # As on the turn-based clock, a DONE or FAIL turned wait is no proposal.
        if action is not None and protocol_failure is None:
            self.kernel.record(TraceEvent.ACTION_PROPOSED.value, **self._fields(a))
        if self._over(a):
            return None
        if event.rejection is not None:
            return self._resolve(a, event.rejection, event.detail)
        if self.limits.reached:
            return self._late.append(a)
        self.limits.actions += 1
        if not self.limits.pay(event.spent_usd):
            self._late.append(a)
            return self.kernel.invalidate(*UNKNOWN_COST)
        if self.config.action_delay_s is None:
            return self._land(a)
        at = self.kernel.semantic + self.config.action_delay_s
        timer = self.kernel.set_timer("landing", Clock.SEMANTIC, at, Priority.COMPLETION)
        self._delayed[timer] = a

    def _spent(self, event: AgentSpent) -> None:
        if self._stopped() or self.limits.reached:
            return
        if not self.limits.pay(event.spent_usd):
            return self.kernel.invalidate(*UNKNOWN_COST)
        self._proceed()

    def _over(self, a: _Action) -> bool:
        """Whether the episode stopped before the action: its end settles it."""
        if not self._stopped():
            return False
        if self.kernel.ending is None:
            self._late.append(a)  # the end waits for a read
        else:
            self._resolve(a, self._ended())
        return True

    def _used_up(self) -> bool:
        """Whether a limit is reached and the actions taken up before it are done, their key holds
        too."""
        return (
            self.limits.reached is not None
            and self._lane is _Lane.IDLE
            and self.waiting is None
            and not self._delayed
            and self.kernel.semantic >= self._held_until
        )

    def _land(self, a: _Action) -> None:
        """The action comes to the lane: as it arrives, or once the action delay is over."""
        action = a.action
        a.landed_at = self.kernel.semantic
        if action.action_type is ActionType.WAIT:
            # A wait ends where it lands, whatever executes or waits.
            a.started_at = a.finished_at = self.kernel.semantic
            a.execution_result = {
                "duration_simulated_seconds": 0.0,
                "requested_duration_simulated_seconds": float(
                    action.parameters.get("duration", 0.0)
                ),
            }
            return self._resolve(a, "wait")
        # The first read that tells whether it may execute: one asked from now on, or one asked
        # at this very reading.
        request, asked_at = self._last_asked
        a.reads_from = request if asked_at == self.kernel.semantic else request + 1
        if self.waiting is not None:
            self.waiting.superseded_by = a.index
            self._resolve(self.waiting, SUPERSEDED)
        else:
            self._due("action")
        self.waiting = a
        self._proceed()

    def _execute(self, a: _Action) -> None:
        """Run the action now: no read is out, so it takes the environment at once."""
        a.started_at = self.kernel.semantic
        self.current, self._lane = a, _Lane.EXECUTE
        self.kernel.emit(Execute(DECISION, a.action))

    def _free(self) -> _Action:
        """The action holding the lane, which it lets go of."""
        a, self.current, self._lane = self.current, None, _Lane.IDLE
        return a

    def _executed(self, event: ActionExecuted) -> None:
        """Settle the action before an end it brings settles the one waiting, so that the agent
        hears of the two in that order."""
        kernel = self.kernel
        a = self.current
        # When the action took the environment and returned, as the lane read them; a run that
        # raised before it was read has neither.
        if event.finished_at is None:
            a.finished_at = kernel.semantic
        else:
            a.started_at, a.finished_at = event.started_at, event.finished_at
        # A refusal or a failure leaves its own execution record (sandbox/actions.py
        # GuestEnvironment._execution_failed).
        a.execution_result = event.result
        if event.error is not None:
            self._resolve(self._free(), "invalid_run")
            return kernel.invalidate("environment", "action_execution_failed", event.error)
        if event.rejection is not None:
            # A refused action changed nothing to read, as on the turn-based clock.
            self._resolve(self._free(), "rejected", event.rejection)
            return self._proceed()
        if kernel.ending is not None:
            # The end came while it ran, and the snapshot waited for it: it is the last action.
            return self._resolve(self._free(), "applied", terminal_after_action=True)
        if event.held_until is not None:
            self._held_until = max(self._held_until, event.held_until)
            kernel.record(
                "KeyReleaseScheduled", decision=DECISION, index=a.index, at=event.held_until
            )
        # An action can end the task at once: the read after it settles it before anything else
        # starts. Its answer was filed before the deadline, so the deadline waits for that read.
        self._lane = _Lane.POST_CHECK
        if "read" in self._line:
            self._line.remove("read")
        self._line.insert(0, "read")
        self._proceed()

    def _calls_cancelled(self, event: CallsCancelled) -> None:
        # Past the deadline the end settles the action waiting.
        stopped = self._stopped()
        for call_id in event.call_ids:
            a = self._calls.get(call_id)
            if a is None:
                continue  # no action arrived in this call
            landing = next((timer for timer, b in self._delayed.items() if b is a), None)
            if landing is not None and not stopped:
                self.kernel.cancel_timer(landing)
                self._resolve(self._delayed.pop(landing), CANCELLED_CALL)
            elif a is self.waiting and not stopped:
                self.waiting = None
                self._resolve(a, CANCELLED_CALL)
            elif a is self.current and self._lane is _Lane.PRE_CHECK and not stopped:
                self._resolve(self._free(), CANCELLED_CALL)
            else:
                # Executed, executing, or resolved otherwise: it stays as it is.
                self.kernel.record(
                    "CallCancelled",
                    index=a.index,
                    generation=event.generation,
                    call_id=call_id,
                    status=a.status,
                )

    def _ended(self) -> str:
        """The status of an action the end keeps from executing."""
        kernel = self.kernel
        if kernel.invalid is not None:
            return END_CAUSES["invalid"].not_applied
        return END_CAUSES[kernel.ending.cause].not_applied

    def _fields(self, a: _Action) -> dict:
        arrival = a.arrival
        return {
            "index": a.index,
            "decision": DECISION,
            "generation": arrival.generation,
            "call_id": arrival.call_id,
            "action": a.action,
            "protocol_failure": a.protocol_failure,
            "arrived_at": arrival.arrived_at,
            "frame": arrival.frame,
            "frame_age_s": arrival.frame_age_s,
            "frame_age_frames": arrival.frame_age_frames,
        }

    def _resolve(
        self, a: _Action, status: str, detail: str = "", terminal_after_action: bool = False
    ) -> None:
        """The action's one outcome: recorded now, committed at the end of the step."""
        kernel = self.kernel
        a.status = status
        record = self._fields(a) | {
            "status": status,
            "detail": detail,
            "terminal_after_action": terminal_after_action,
            "started_at": a.started_at,
            "finished_at": a.finished_at,
            "execution_result": a.execution_result,
            "superseded_by": a.superseded_by,
        }
        if self.config.action_delay_s is not None:
            record["landed_at"] = a.landed_at
        kernel.record(TraceEvent.ACTION_RESOLVED.value, **record)
        if status in {"applied", "wait"}:
            kernel.record(TraceEvent.ACTION_APPLIED.value, **record)
        arrival = a.arrival
        landed_at = kernel.semantic if a.started_at is None else a.started_at
        self._feedback.append(
            # The action lands where it executed, or where it was resolved. The fields of the
            # turn-based pacing and of the token clock stay empty.
            Outcome(
                decision=DECISION,
                status=status,
                detail=detail,
                terminal_after_action=terminal_after_action,
                action_clock_position=round(landed_at * self.config.env_fps, 9),
                next_observation_tick=0.0,
                dropped_intermediate_frames=0,
                post_action_rendered=False,
                frame_age_s=arrival.frame_age_s,
                token_delay_frames=None,
                action_output_tokens=None,
                post_horizon_output_tokens=0,
                action=a.action,
                protocol_failure=a.protocol_failure,
                call_id=arrival.call_id,
                arrived_at=arrival.arrived_at,
            )
        )

    def _report(self) -> None:
        """Commit this step's outcomes after its commands for the world: the shell gives feedback
        on its own thread, and must not hold an execution up behind it."""
        for outcome in self._feedback:
            self._commits += 1
            self.kernel.emit(Commit(outcome))
        self._feedback.clear()

    def _committed(self, event: OutcomeCommitted) -> None:
        self._commits -= 1
        if event.error is not None:
            self.kernel.invalidate("provider", "action_commit_feedback_failed", event.error)

    # ---- end checks and the deadline --------------------------------------------------------

    def _apply_deadline(self, at_its_timer: bool = False) -> None:
        """End the episode once the deadline has passed. An answer filed before the deadline can
        be handled after it, behind a command the shell ran across it; the deadline then ends the
        episode before the answer leads to anything, but for an action's. Two reads decide first,
        and the end waits for them: one asked before the deadline that is still out, which dates
        a task's end it finds by when it was asked, as the turn-based kernel files such an answer
        (core.py ``step``); and the read after an action that finished before the deadline, which
        dates it where the action finished. The read's budget bounds the wait. The reply in flight
        is given up at the deadline all the same: nothing it says past it may land. An action
        executing is left to the deadline's own timer, which comes after every answer filed
        before the deadline, the action's among them when it finished before it (core.py
        ``step``): then the read after it decides."""
        kernel = self.kernel
        if kernel.ending is not None or self._deadline_due:
            return
        if kernel.semantic < self.config.duration_s:
            return
        if self._asked or self._lane is _Lane.POST_CHECK:
            self._deadline_due = True
            kernel.abandon_generation("deadline")
        elif at_its_timer or self._lane is not _Lane.EXECUTE:
            kernel.end("deadline", self.config.duration_s)

    def _stopped(self) -> bool:
        """Whether nothing more may be done in the world: the deadline has passed, whether it has
        ended the episode yet or not. Asking ends the episode at a deadline that has passed, once
        nothing it waits for is out (_apply_deadline)."""
        self._apply_deadline()
        kernel = self.kernel
        return (
            kernel.ending is not None
            or self._deadline_due
            or kernel.semantic >= self.config.duration_s
        )

    def _ask(self) -> None:
        """Read the state now: no action is out, so the read samples the task now, the
        time its end is dated by, but for the read after an action, which stands for one as the
        action finished. It is this frame's read, and whichever came due meanwhile. An action
        waiting, which arrived before, takes the lane for it: it is the read before that action."""
        if "read" in self._line:
            self._line.remove("read")
        if self._lane is _Lane.IDLE and self.waiting is not None:
            self.current, self.waiting, self._lane = self.waiting, None, _Lane.PRE_CHECK
            if "action" in self._line:
                self._line.remove("action")
        kernel = self.kernel
        self._read_frame = self._frame()
        request = kernel.request()
        self._asked[request] = kernel.semantic
        self._last_asked = (request, kernel.semantic)
        kernel.emit(CheckEnd(request))

    def _end_checked(self, event: EndChecked) -> None:
        kernel = self.kernel
        asked_at = self._asked.pop(event.request)
        # No action executes while a read is out: one holding the lane is the one this read
        # follows, which stands for one as the action finished, or the one it comes before.
        at = self.current.finished_at if self._lane is _Lane.POST_CHECK else asked_at
        # A read that fails once the episode is over still counts.
        if self._count_read(event.error, at):
            return
        if event.ended:
            return kernel.end("environment", at, reason=event.reason)
        if self._deadline_due:
            return kernel.end("deadline", self.config.duration_s)
        if kernel.ending is not None:
            return
        self._read_on = event.request
        if self._lane is _Lane.POST_CHECK:
            self._resolve(self._free(), "applied")
        elif self._lane is _Lane.PRE_CHECK and not self._stopped():
            # The read asked for the action holding the lane, since it arrived: it executes now,
            # unless the deadline passed while the read ran.
            self._execute(self.current)
        self._proceed()

    def _frame(self) -> int:
        """The environment frame the clock is in."""
        return _floor(self.kernel.semantic * self.config.env_fps)

    def _count_read(self, error: str | None, at: float) -> bool:
        """Count one state read; True when it is the failure that invalidates the run, which ends
        where that read stands, as an end a read sees does."""
        if error is None:
            self._failed_reads = 0
            return False
        self._failed_reads += 1
        if self._failed_reads < READ_FAILURE_LIMIT:
            return False
        self.kernel.invalidate("environment", "terminal_state_check_failed", error, at=at)
        return True

    def _schedule(self, kind: str, fps: float) -> None:
        """A timer at the next point after now of a grid of ``fps`` points per second."""
        kernel = self.kernel
        at = (_floor(kernel.semantic * fps) + 1) / fps
        kernel.set_timer(kind, Clock.SEMANTIC, at, Priority.START)
