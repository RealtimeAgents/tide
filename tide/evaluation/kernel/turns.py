"""The turn-based interaction policy: today's decision loop as rules on the event kernel.

One decision at a time: check for the end, capture one frame, start one generation on it, land the
returned action under the skip order, pace to the next observation, and report the outcome before
the next decision starts. The four turn-based limits follow from that order alone: at most one
generation in flight, a frame only when a generation starts, nothing sent to the model during a
generation, and the next generation only once the previous outcome is reported.

The state is read once more after every action the environment executed, a refused one
excepted, and otherwise not twice over the same thing (TurnPolicy._read_already). The token
clock reads the tick each step of a move comes to, and the loop top and the check before landing
read only a tick not read yet; a tap's own reads, in the environment, are the reads of the ticks
it steps to. On the wall clock the periodic check, during generations too, and the loop top read
only an environment frame not read yet, the periodic check the frame it is handled in; the check
before landing reads unless the state was read at that same reading, as real time moves on
within a frame. A periodic check an execution delays is left to the check right after the
action, or, for a refused action, which gets none, made when the refusal is handled. A check left
out for a read made already goes on once that read has answered.

A reply may list several actions (events.py GenerationResult.actions). They land one right after the
other, each as it would alone, with no frame between them, and the decision settles once. The first
lands at the reply's action time, each later one where the one before it left the clock; the state
read right after an action is the read before the next, as nothing happens between the two. The
list stops at the end of the episode, at a refused action, since the rest were planned on it, and at
the action that uses up ``max_actions`` (limits.py). A list that reaches ``max_cost_usd`` is paid for
as a whole, and runs whole.

Under a world tempo the wall clock's rules run in world seconds, ``tempo`` of them to a real
second, and the operational clock apart from them: a generation's latency, which is real, is
charged that many times.

With an ``action_delay_s`` a wall action lands that much after its decision came back, whatever it
is; time, the periodic checks and the ends go on meanwhile, and the decision's latency leaves it
out. A list is delayed once: its actions run in order from there. A decision that comes to no
action has nothing to delay.

The three clocks differ in five places: the bound on one call, the action time, whether the clock
moves to the action time before landing, the finite-B allowance, and the frame age. Frame times use
both rates: B counts tokens per input frame, observations sit on the input-frame
grid at the first environment tick at or after each grid point, and the horizon is in environment
ticks. With both rates equal to 1 every expression reduces to the runner's.

The environment has a clock of its own for this (sandbox/actions.py GuestEnvironment.wait_until_tick).
Nothing is shared with it, so that the two can be compared.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any

from tide.entity.actions import Action, ActionType
from tide.entity.config import RunnerTimingConfig
from tide.entity.records import TraceEvent
from tide.evaluation.kernel.action_list import ActionList, as_run
from tide.evaluation.kernel.events import (
    END_CAUSES,
    ActionExecuted,
    AdvanceClock,
    Capture,
    CheckEnd,
    Clock,
    ClockStepped,
    Commit,
    EndChecked,
    Execute,
    FrameCaptured,
    FrameRendered,
    GenerationResult,
    KeysReleased,
    Outcome,
    OutcomeCommitted,
    Priority,
    ReleaseKeys,
    RenderFrame,
    SampleFrames,
    TakeFrame,
)
from tide.evaluation.kernel.limits import UNKNOWN_COST, Limits
from tide.evaluation.kernel.messages import (
    TIMER,
    Message,
    MessageMet,
    UserSpoke,
    MessagesReceived,
    UserMessages,
)

# The run is invalid once this many state reads in a row have failed; a read that answers starts
# the count over. A failed read short of it answers "not over".
READ_FAILURE_LIMIT = 3


@dataclass(frozen=True)
class TurnConfig:
    """One episode's clock. ``tokens_per_frame`` is None on the wall clock and when paused.
    ``tempo`` is how many world seconds pass in a real one on the wall clock; None where the world
    runs by itself, and the two are one. ``action_delay_s`` is how much later than it would an action
    lands, on the wall clock only. ``frames_per_look`` is how many frames a look gives at most, the
    current one last; None for that one alone. ``max_actions`` and ``max_cost_usd`` end the episode
    (limits.py)."""

    clock_mode: str  # "token" or "wall"
    duration_s: float  # the task horizon in world seconds
    env_fps: float = 1.0
    input_fps: float = 1.0
    tokens_per_frame: int | None = None  # B, per input frame
    timing: RunnerTimingConfig = field(default_factory=RunnerTimingConfig)
    tempo: float | None = None
    action_delay_s: float | None = None  # world seconds
    frames_per_look: int | None = None
    max_actions: int | None = None
    max_cost_usd: float | None = None
    messages: tuple[Message, ...] = ()  # what the user says in the middle of the task

    def __post_init__(self) -> None:
        if self.clock_mode not in {"token", "wall"}:
            raise ValueError(f"unsupported clock mode: {self.clock_mode!r}")
        if self.tokens_per_frame is not None and (
            type(self.tokens_per_frame) is not int or self.tokens_per_frame <= 0
        ):
            raise ValueError("tokens_per_frame must be a positive integer or None")

    @property
    def max_ticks(self) -> float:
        """The horizon T in environment ticks. Within 1e-9 of a whole tick it is that tick, where
        the environment's clock snaps to (sandbox/actions.py GuestEnvironment.wait_until_tick):
        0.17 min at 5 fps is tick 51, not 51.00000000000001."""
        ticks = self.duration_s * self.env_fps
        whole = round(ticks)
        return float(whole) if abs(ticks - whole) < 1e-9 else ticks


def recorded_config(config) -> dict:
    """A policy's configuration as its first record holds it: without the options that are off and,
    where there are none, the ``messages``. ``tokens_per_frame`` is there on every clock."""
    recorded = {
        name: value
        for name, value in asdict(config).items()
        if value is not None or name == "tokens_per_frame"
    }
    if not config.messages:
        del recorded["messages"]
    return recorded


class _Phase(str, Enum):
    GUARD = "guard"  # the end check at the top of the loop
    CAPTURE = "capture"
    GENERATE = "generate"
    APPROACH = "approach"  # moving to the action time, or waiting out the action delay
    PRE_CHECK = "pre_check"  # the end check right before execution
    EXECUTE = "execute"
    WAIT = "wait"  # a wait action letting its time pass
    POST_CHECK = "post_check"  # the end check right after execution
    PACE = "pace"  # moving to the next observation
    RENDER = "render"
    COMMIT = "commit"
    HORIZON = "horizon"  # finite B with no allowance left: moving to the horizon
    SETTLED = "settled"


@dataclass
class _Decision:
    index: int
    observation_id: str | None
    t_k: float
    timestamp: float | None
    remaining: int | None = None
    timeout: int | None = None  # the timer bounding the generation
    action: Action | None = None
    protocol_failure: str | None = None
    listed: ActionList | None = None  # of a reply that lists several; ``action`` is the one in hand
    output_tokens: int | None = None
    post_horizon: int = 0
    d_frames: float | None = None  # token clock: the action's delay in input frames
    d_ticks: float = 0.0
    tau: float = 0.0
    lands_at: float = 0.0  # where the action in hand lands: tau, but for a list's later ones
    target: float = 0.0
    approach_from: float = 0.0
    arrived_at: float | None = None  # with an action delay, when its action came
    landing_at: float | None = None
    execute_at: float = 0.0
    wait: tuple[float, float] | None = None  # (start position, requested seconds)
    failed: str | None = None  # the error of a step of the wait's own clock move
    status: str | None = None
    applied: bool = False  # an action was applied, a list's too that went on after it
    detail: str = ""
    terminal_after_action: bool = False
    execution_result: Any = None
    next_tick: float = 0.0
    post_before: float = 0.0
    rendered: bool = False
    dropped: int = 0
    seen: int = 0  # the last frame looked at, or on the token clock taken (frames_per_look)


def _ceil(value: float) -> int:
    """The next integer, or this one when ``value`` is within 1e-9 of it."""
    rounded = round(value)
    return int(rounded) if abs(value - rounded) < 1e-9 else math.ceil(value)


def _floor(value: float) -> int:
    return math.floor(value + 1e-9)


class _FrozenStream:
    """The same producer identity ``threshold`` times while operational time moves on: the stream
    is replaying one frame instead of advancing."""

    def __init__(self, threshold: int) -> None:
        self.threshold = max(2, int(threshold))
        self._fingerprint = None
        self._first_seen_at: float | None = None
        self._count = 0

    def observe(self, fingerprint: tuple, now: float) -> bool:
        if fingerprint != self._fingerprint:
            self._fingerprint = fingerprint
            self._first_seen_at = now
            self._count = 1
            return False
        self._count += 1
        return self._count >= self.threshold and now > self._first_seen_at


class TurnPolicy:
    """Rules of one turn-based episode; ``Kernel(TurnPolicy(config))`` runs it."""

    def __init__(self, config: TurnConfig) -> None:
        self.config = config
        self.token = config.clock_mode == "token"
        self.merged_clocks = not self.token and config.tempo is None
        self.kernel = None
        self.phase = _Phase.SETTLED
        self.decision: _Decision | None = None
        self.decisions = 0
        self.tau_prev = -1.0
        self.spent = 0.0  # cumulative deliberation, for the run summary
        self.limits = Limits(config)
        self.held_to = 0.0  # the tick the last key hold ends at
        self.dropped_frames = 0
        self.messages = UserMessages(config.messages, config.env_fps if self.token else 1.0)
        # Token-clock key leases in press order: key -> release tick.
        self.leases: dict[str, float] = {}
        self._frozen = _FrozenStream(config.timing.observation_freeze_n)
        self._failed_reads = 0  # state reads failed in a row
        self._read_at: float | None = None  # the semantic reading of the last state read
        self._unanswered: int | None = None  # the last state read, until its answer is handled
        self._periodic_owed = False  # an execution delayed a periodic check, left to the next read
        self._awaited: tuple[int, Callable] | None = None  # the end check the loop waits on
        self._then: Callable | None = None  # what follows the clock move in progress
        self._target = 0.0
        self._released: Callable | None = None  # what follows the key release in progress
        self._stepping = False  # an AdvanceClock or ReleaseKeys not answered yet

    @property
    def settled(self) -> bool:
        return self.phase is _Phase.SETTLED

    @property
    def totals(self) -> dict:
        return {"think_spent": self.spent, "dropped_intermediate_frames": self.dropped_frames}

    # ---- kernel callbacks -------------------------------------------------------------------

    def start(self, kernel) -> None:
        self.kernel = kernel
        # Two limits that no run has: the record says so with null.
        limits = {"think_budget_s": None, "per_move_cap_s": None}
        kernel.record("TurnPolicyStarted", **recorded_config(self.config), **limits)
        if not self.token:
            # The wall horizon is the deadline; the tick limit coincides with it (runner.py
            # run_stream).
            kernel.set_timer("deadline", Clock.SEMANTIC, self.config.duration_s, Priority.CONTROL)
            self._schedule_end_check()
        self.messages.start(kernel)
        self._loop_top()

    def on_event(self, event) -> None:
        match event:
            case EndChecked():
                self._end_checked(event)
            case FrameCaptured():
                self._captured(event)
            case ActionExecuted():
                self._executed(event)
            case ClockStepped():
                self._clock_stepped(event)
            case KeysReleased():
                self._keys_released(event)
            case FrameRendered():
                self._rendered(event)
            case OutcomeCommitted():
                self._committed(event)
            case MessageMet():
                if self.kernel.ending is None:
                    self.messages.say(event.number)
            case UserSpoke():
                if self.kernel.ending is None:
                    self.messages.say(self.messages.add(event.text))
            case MessagesReceived():
                self.messages.received(event)

    def on_result(self, result: GenerationResult) -> None:
        self.kernel.cancel_timer(self.decision.timeout)
        self.decision.timeout = None
        self._accept(result)

    def on_timer(self, handle: int, timer) -> None:
        kernel = self.kernel
        if timer.kind == "deadline":
            kernel.end("deadline", timer.at)
        elif timer.kind == "end_check":
            # A check a synchronous command delayed past the deadline is not asked: the deadline
            # comes first. Nor is one an execution
            # delayed: the check right after the action reads at that reading, or, for an action
            # refused, which gets none, the check made in its place (_executed).
            if kernel.semantic < self.config.duration_s:
                if self.phase is _Phase.EXECUTE:
                    self._periodic_owed = True
                else:
                    self._check_end(None)
                self._schedule_end_check()
        elif timer.kind == "generation_watchdog":
            seconds = self.config.timing.provider_watchdog_s
            kernel.invalidate(
                "agent", "generation_watchdog_timeout", f"generation exceeded {seconds:g}s"
            )
        elif timer.kind in ("wake", "landing"):
            self._moved()
        elif timer.kind == TIMER:
            self.messages.say(timer.data["number"])

    def on_end(self) -> None:
        """Settle the decision in hand once the episode is over; nothing lands after the end. A
        clock step or key release out settles it on its answer, as an execution does: another end
        can come before that answer, and a wait whose own step failed is still a failed action."""
        self._awaited = None
        self._then = None
        self._released = None
        if not self._stepping:
            self._settle()

    def _settle(self) -> None:
        phase = self.phase
        if phase in (_Phase.GUARD, _Phase.CAPTURE, _Phase.GENERATE, _Phase.HORIZON):
            self.phase = _Phase.SETTLED
        elif phase is _Phase.APPROACH:
            self._approached()
        elif phase is _Phase.PRE_CHECK:
            self._resolve(self._skipped())
        elif phase is _Phase.WAIT:
            self._waited()
        elif phase is _Phase.POST_CHECK:
            self._resolve(self.decision.status, terminal_after_action=True)
        elif phase is _Phase.PACE:
            self._paced()
        # EXECUTE, RENDER and COMMIT settle when their answer arrives.

    # ---- the loop ---------------------------------------------------------------------------

    def _loop_top(self) -> None:
        self.phase = _Phase.GUARD
        self._check_end(self._guarded)

    def _past_deadline(self) -> bool:
        """Wall clock: an answer filed before the deadline can be handled after it, behind a
        synchronous command that ran across it. Then the answer leads to nothing in the world,
        and nothing lands after the end: the deadline's timer, due by now, ends the episode once
        what is filed before it has been handled, an end a check asked before the deadline saw
        among it."""
        return not self.token and self.kernel.semantic >= self.config.duration_s

    def _guarded(self) -> None:
        if self._past_deadline():
            return
        # The horizon is tested after the end check.
        if self.token and self._horizon_reached():
            self.phase = _Phase.SETTLED
            return self.kernel.end("horizon", self.config.max_ticks)
        self.phase = _Phase.CAPTURE
        self.kernel.emit(Capture())

    def _captured(self, event: FrameCaptured) -> None:
        kernel, config = self.kernel, self.config
        # Also once the episode is over: the capture was under way at the end, and every frame
        # captured is judged, failed or frozen.
        if event.error is not None:
            self.phase = _Phase.SETTLED
            return kernel.invalidate("environment", "observation_capture_failed", event.error)
        if self._frozen.observe(event.fingerprint, kernel.ops):
            self.phase = _Phase.SETTLED
            return kernel.invalidate(
                "environment", "observation_stream_frozen", repr(event.fingerprint)
            )
        if self.phase is not _Phase.CAPTURE:
            return
        if self._past_deadline():
            return
        d = self.decision = _Decision(
            self.decisions, event.observation_id, event.tick, event.timestamp
        )
        d.seen = _floor(d.t_k)
        if self.token and config.tokens_per_frame is not None:
            # The allowance left before the horizon is the input frames left times B, rounded
            # down within float noise, which grows with it.
            allowance = self._frames(config.max_ticks - d.t_k) * config.tokens_per_frame
            d.remaining = max(0, math.floor(allowance + max(1e-9, allowance * 1e-12)))
            if d.remaining <= 0:
                self.phase = _Phase.HORIZON
                return self._move(config.max_ticks, self._at_horizon)
        # The bound on one call: an operational watchdog on the token clock, the deadline, a timer
        # of its own, on the wall clock.
        # The shell is told when they fall due, as it settles no result back past them.
        watchdog = config.timing.provider_watchdog_s
        bound_at = kernel.ops + watchdog if self.token and watchdog > 0 else None
        deadline = None if self.token else config.duration_s
        self.messages.deliver()
        kernel.start_generation(d.index, d.observation_id, d.t_k, d.remaining, bound_at, deadline)
        self.phase = _Phase.GENERATE
        self._sample(d.seen + 1)
        if bound_at is not None:
            d.timeout = kernel.set_timer(
                "generation_watchdog", Clock.OPS, bound_at, Priority.CONTROL
            )

    def _at_horizon(self) -> None:
        self.phase = _Phase.SETTLED
        self.kernel.end("horizon", self.config.max_ticks)

    def _accept(self, result: GenerationResult) -> None:
        kernel, config, d = self.kernel, self.config, self.decision
        tokens_per_frame = config.tokens_per_frame
        action, protocol_failure = as_run(result.action, result.protocol_failure)
        listed = None if result.actions is None else ActionList(result.actions)
        tokens = result.output_tokens
        # Output past the horizon is billed but not charged to the clock (episode_records.py
        # account_tokens).
        if d.remaining is not None and tokens is not None and tokens > d.remaining:
            d.post_horizon = tokens - d.remaining
            tokens = d.remaining
        d.output_tokens = tokens
        if listed is not None:
            proposed = [
                {"action": each, "action_index": index}
                for index, (each, failure) in enumerate(listed.actions)
                if failure is None
            ]
        elif action is not None and protocol_failure is None:
            proposed = [{"action": action}]
        else:
            proposed = []
        for each in proposed:
            kernel.record(
                TraceEvent.ACTION_PROPOSED.value,
                decision=d.index,
                observation_id=d.observation_id,
                **each,
                action_output_tokens=tokens,
            )
        if result.invalid is not None:
            invalid = result.invalid
            return self._unusable(proposed, invalid.category, invalid.reason, invalid.detail)
        if self.token and tokens_per_frame is not None and tokens is None:
            return self._unusable(
                proposed,
                "provider",
                "missing_output_token_usage",
                "finite token-clock decisions require provider or deterministic local usage",
            )
        if not self.limits.pay(result.spent_usd):
            return self._unusable(proposed, *UNKNOWN_COST)
        # The action time: n tokens are n / B input frames on the token clock; paused, the action
        # lands on the observed tick; on the wall clock it lands at the clock position when the
        # result is handled.
        if self.token and tokens_per_frame is not None:
            d.d_frames = tokens / tokens_per_frame
            d.d_ticks = tokens * config.env_fps / (tokens_per_frame * config.input_fps)
            if d.post_horizon:
                # The whole response ends past the horizon, so the action lands there, though the
                # allowance, whole tokens, can fall short of it: an action whose completed response
                # lands beyond the horizon is not applied.
                d.d_ticks = config.max_ticks - d.t_k
                d.d_frames = self._frames(d.d_ticks)
            deliberation = d.d_ticks / config.env_fps
        elif self.token:
            d.d_frames = 0.0
            deliberation = 0.0
        else:
            deliberation = max(0.0, result.latency or 0.0) * (config.tempo or 1.0)
            d.d_ticks = deliberation * config.env_fps
        self.spent += deliberation
        delay = 0.0
        if config.action_delay_s is not None and action is not None:
            delay, d.arrived_at = config.action_delay_s, kernel.semantic
        d.tau = (
            d.t_k + d.d_ticks
            if self.token
            else max(self._position() + delay * config.env_fps, self.tau_prev)
        )
        self.tau_prev = d.lands_at = d.tau
        d.target = min(d.tau, config.max_ticks)
        d.action, d.protocol_failure = action, protocol_failure
        d.listed = listed
        d.approach_from = self._tick()
        self.phase = _Phase.APPROACH
        if self.token:
            # Token time stood still during the generation: move it to the action time first.
            return self._move(d.target, self._approached)
        # The shell accepts the result first, in this step's commands, and that takes time: the
        # action lands at the reading after it, or after the action delay, where the deadline and
        # the end are judged right before it executes.
        self._then = self._approached
        self.kernel.set_timer(
            "landing", Clock.SEMANTIC, self.kernel.semantic + delay, Priority.COMPLETION
        )

    def _unusable(self, proposed: list[dict], category, reason, detail) -> None:
        """An unusable result invalidates the run before anything is paced or reported to the agent
        (episode_records.py result_invalid). A ``proposed`` action still gets its outcome, as every
        proposed action does."""
        d = self.decision
        self.phase = _Phase.SETTLED
        self.kernel.invalidate(category, reason, detail)
        for each in proposed:
            self.kernel.record(
                TraceEvent.ACTION_RESOLVED.value,
                decision=d.index,
                observation_id=d.observation_id,
                **each,
                status="invalid_run",
                terminal_after_action=False,
            )

    def _approached(self) -> None:
        d = self.decision
        tick = self._tick()
        self.kernel.record(
            TraceEvent.CLOCK_ADVANCED.value,
            decision=d.index,
            phase="inference_to_action",
            clock_mode=self.config.clock_mode,
            from_tick=d.approach_from,
            requested_tick=d.target,
            to_tick=tick,
            delta_ticks=tick - d.approach_from,
            output_tokens=d.output_tokens,
            tokens_per_frame=self.config.tokens_per_frame,
        )
        d.landing_at = self.kernel.semantic
        status = self._skipped()
        if status is not None:
            return self._resolve(status)
        self.phase = _Phase.PRE_CHECK
        self._check_end(self._pre_checked, before_landing=True)

    def _skipped(self) -> str | None:
        """The skip order before execution, or None to go on."""
        d, kernel = self.decision, self.kernel
        if kernel.invalid is not None:
            return "invalid_run"
        if d.action is None:
            return "none"
        if kernel.ending is not None:
            return END_CAUSES[kernel.ending.cause].not_applied
        return None

    def _pre_checked(self) -> None:
        if self._past_deadline():
            return
        # At the horizon the action is not applied, and the episode ends at the next loop top.
        if self.token and self._horizon_reached():
            return self._resolve(END_CAUSES["horizon"].not_applied)
        d, kernel = self.decision, self.kernel
        d.execute_at = kernel.semantic
        self.limits.actions += 1
        if d.action.action_type is ActionType.WAIT:
            return self._start_wait()
        self.phase = _Phase.EXECUTE
        kernel.emit(Execute(d.index, d.action))

    def _executed(self, event: ActionExecuted) -> None:
        if self.phase is not _Phase.EXECUTE:
            return
        d, kernel = self.decision, self.kernel
        # A tap's end checks were made before the action finished, the last on the tick it
        # stopped at, which the check right after the action reads again. One that saw the end
        # ends the episode there, by the task's reason, and no check follows. A repeated tap
        # presses on after a read saw the end (sandbox/actions.py
        # GuestEnvironment._execute_clock_key), so the end is dated where the whole action
        # stopped, and the reads after it count for nothing.
        for ended, reason, error in event.end_checks:
            if self._count_read(error):
                break
            if ended:
                kernel.end("environment", kernel.semantic, reason=reason)
                break
        # A refusal or a failure leaves its own execution record (sandbox/actions.py
        # GuestEnvironment._execution_failed).
        d.execution_result = event.result
        if event.error is not None:
            kernel.invalidate("environment", "action_execution_failed", event.error)
            return self._resolve("invalid_run")
        if event.rejection is not None:
            # A refused action skips the check after execution, but not a periodic check its
            # execution delayed, unless the episode ended meanwhile.
            d.detail = event.rejection
            if self._periodic_owed and kernel.ending is None:
                self._check_end(None)
            return self._resolve("rejected")
        if event.held_until is not None:
            self.held_to = max(self.held_to, event.held_until * self.config.env_fps)
            kernel.record("KeyReleaseScheduled", decision=d.index, at=event.held_until)
        if self.token:
            for key in event.released_keys:
                del self.leases[key]
            if event.held_keys:
                self._lease(event.held_keys)
        self._after_execution("applied")

    def _after_execution(self, status: str) -> None:
        # An executed action can end the task at once: check before any time passes.
        self.decision.status = status
        if self.kernel.ending is not None:
            return self._resolve(status, terminal_after_action=True)
        self.phase = _Phase.POST_CHECK
        self._check_end(lambda: self._resolve(status), after_action=True)

    def _lease(self, keys: tuple[str, ...]) -> None:
        """Token clock: a hold keeps each key down until its lease ends, a key_down until a key_up
        ends it, and a held key is only extended (sandbox/actions.py
        GuestEnvironment._execute_clock_key)."""
        d = self.decision
        start = d.execute_at
        if d.action.action_type is ActionType.KEY_DOWN:
            end = math.inf
        else:
            end = start + float(d.action.parameters.get("duration", 1.0)) * self.config.env_fps
            self.held_to = max(self.held_to, end)
        for key in keys:
            self.leases[key] = max(self.leases.get(key, start), end)

    def _start_wait(self) -> None:
        """A wait action is time passing: token ticks under end checks, or a wall timer that any end
        interrupts."""
        d = self.decision
        duration = float(d.action.parameters.get("duration", 0.0))
        d.wait = (self._position(), duration)
        self.phase = _Phase.WAIT
        if duration <= 0:
            return self._waited()
        if self.token:
            return self._move(self.kernel.semantic + duration * self.config.env_fps, self._waited)
        until = self.kernel.semantic + duration
        ends_at = until * self.config.env_fps
        # The next look opens on its frame, or as the wait ends where that is later.
        next_look = self._next_observation_tick(d.t_k, _floor(ends_at))
        self._sample(d.seen + 1, max(next_look, _ceil(ends_at)))
        self._move(until, self._waited, Priority.COMPLETION)

    def _waited(self) -> None:
        d, config = self.decision, self.config
        if d.failed is not None:
            # A wait whose step failed is a failed action, the step's error its result.
            d.execution_result = {"error": d.failed}
            return self._resolve("invalid_run")
        started, duration = d.wait
        # The wait lasts until its own time or the end, whichever comes first, though either can
        # be handled later, behind a synchronous command.
        ending = self.kernel.ending
        if self.token:
            due = started + duration * config.env_fps
        else:
            due = started / config.env_fps + duration
        until = min(self.kernel.semantic, due)
        if ending is not None:
            until = min(until, ending.at)
        position = until if self.token else until * config.env_fps
        elapsed = round(max(0.0, (position - started) / config.env_fps), 9)
        horizon_truncates = self.token and started + duration * config.env_fps > (
            config.max_ticks + 1e-9
        )
        by_horizon = horizon_truncates and self._horizon_reached()
        # The wall deadline cuts a wait without flagging either truncation; the task's end or an
        # invalidation cuts it on either clock.
        by_deadline = ending is not None and ending.cause == "deadline"
        d.execution_result = {
            "duration_simulated_seconds": elapsed,
            "requested_duration_simulated_seconds": duration,
            "truncated_by_episode_horizon": by_horizon,
            "truncated_by_terminal_condition": (
                elapsed + 1e-9 < duration and not by_horizon and not by_deadline
            ),
        }
        self._after_execution("wait")

    def _resolve(self, status: str, terminal_after_action: bool = False) -> None:
        d, kernel = self.decision, self.kernel
        d.status, d.terminal_after_action = status, terminal_after_action
        record = {
            "decision": d.index,
            "observation_id": d.observation_id,
            "action": d.action,
            "status": status,
            "terminal_after_action": terminal_after_action,
            "action_clock_position": round(d.lands_at, 9),
            "environment_tick": self._tick(),
            "execution_result": d.execution_result,
        }
        if d.arrived_at is not None:
            record["arrived_at"] = d.arrived_at
        if d.listed is not None:
            record["action_index"] = d.listed.index
        kernel.record(TraceEvent.ACTION_RESOLVED.value, **record)
        if d.action is not None and status in {"applied", "wait"}:
            kernel.record(TraceEvent.ACTION_APPLIED.value, **record)
        d.applied = d.applied or status == "applied"
        if d.listed is not None:
            d.listed.settle(status, d.detail)
            if (
                status in {"applied", "wait"}
                and not terminal_after_action
                and not d.listed.done
                and self.limits.reached != "action_limit"
            ):
                return self._next_listed()
            self._leave_rest()
        d.next_tick = self._tick()
        # Pace whether or not an action landed, so an empty decision cannot repeat within one
        # frame; never after the end, nor from the horizon on, on either clock: on the wall clock
        # an answer filed before the deadline can be handled after it.
        if (
            not terminal_after_action
            and status not in {"not_applied_terminal", "invalid_run"}
            and kernel.ending is None
            and not self._horizon_reached()
        ):
            action_end = max(float(d.tau), float(self._tick()))
            if self.limits.reached:
                # The last action: no other follows while its keys are held.
                action_end = max(action_end, self.held_to)
            d.next_tick = self._next_observation_tick(d.t_k, action_end)
            d.post_before = self._tick()
            self.phase = _Phase.PACE
            self._sample(d.seen + 1, d.next_tick)
            return self._move(self._semantic_of(d.next_tick), self._paced)
        self._commit()

    def _next_listed(self) -> None:
        """Land the list's next action where the one before it left the clock. The read right after
        that one saw no end, and stands for the check before this one."""
        d = self.decision
        d.action, d.protocol_failure = d.listed.actions[d.listed.index]
        d.lands_at = self._position()
        d.wait = d.execution_result = None
        self.kernel.record("ListedActionReached", decision=d.index, action_index=d.listed.index)
        # A wait before it had the frames taken only up to its own end.
        self._sample(d.seen + 1)
        self.phase = _Phase.PRE_CHECK
        self._pre_checked()

    def _leave_rest(self) -> None:
        """The list stops at the action in hand, whose status, detail and action stay the
        decision's: what is left of it does not run."""
        d = self.decision
        left = self._skipped() or ("skipped_rejection" if d.status == "rejected" else d.status)
        if left in {"applied", "wait"}:
            # An action that ran, in an episode that goes on, leaves some only as the last allowed.
            left = END_CAUSES["action_limit"].not_applied
        while not d.listed.done:
            self.kernel.record(
                TraceEvent.ACTION_RESOLVED.value,
                decision=d.index,
                observation_id=d.observation_id,
                action=d.listed.actions[d.listed.index][0],
                status=left,
                terminal_after_action=False,
                action_clock_position=round(self._position(), 9),
                environment_tick=self._tick(),
                action_index=d.listed.index,
                **({} if d.arrived_at is None else {"arrived_at": d.arrived_at}),
            )
            d.listed.settle(left)

    def _paced(self) -> None:
        d = self.decision
        # At an exact boundary the move was empty, so commit the action's pixels at the same tick
        # before the next capture.
        if (
            self.token
            and d.applied
            and abs(float(self._tick()) - float(d.post_before)) < 1e-9
            and self.kernel.ending is None
        ):
            self.phase = _Phase.RENDER
            return self.kernel.emit(RenderFrame())
        self._boundary_reached()

    def _rendered(self, event: FrameRendered) -> None:
        if self.phase is not _Phase.RENDER:
            return
        if event.error is not None:
            self.kernel.invalidate("environment", "frame_render_failed", event.error)
        else:
            self.decision.rendered = event.rendered
        self._boundary_reached()

    def _boundary_reached(self) -> None:
        d = self.decision
        post_after = self._tick()
        # Every input frame the decision crossed but one was dropped.
        crossed = max(0, int(_floor(self._frames(post_after)) - _floor(self._frames(d.t_k))))
        d.dropped = max(0, crossed - 1)
        self.kernel.record(
            TraceEvent.CLOCK_ADVANCED.value,
            decision=d.index,
            phase="action_to_observation_boundary",
            clock_mode=self.config.clock_mode,
            from_tick=d.post_before,
            requested_tick=d.next_tick,
            to_tick=post_after,
            delta_ticks=post_after - d.post_before,
            post_action_rendered=d.rendered,
            dropped_intermediate_frames=d.dropped,
        )
        if self.token:
            self.dropped_frames += d.dropped
        self._commit()

    def _commit(self) -> None:
        d, config = self.decision, self.config
        # The frame age: simulated time on the token clock, wall time on the wall clock, the
        # world's under a tempo.
        if d.timestamp is None:
            frame_age = None
        elif self.token:
            frame_age = max(0.0, (d.tau - d.t_k) / config.env_fps)
        else:
            frame_age = max(0.0, d.landing_at - d.timestamp)
        outcome = Outcome(
            decision=d.index,
            status=d.status,
            detail=d.detail,
            terminal_after_action=d.terminal_after_action,
            action_clock_position=round(d.tau, 9),
            next_observation_tick=d.next_tick,
            dropped_intermediate_frames=d.dropped,
            post_action_rendered=d.rendered,
            frame_age_s=frame_age,
            token_delay_frames=d.d_frames,
            action_output_tokens=d.output_tokens,
            post_horizon_output_tokens=d.post_horizon,
            action=d.action,
            protocol_failure=d.protocol_failure,
            listed=None if d.listed is None else tuple(d.listed.outcomes),
        )
        self.phase = _Phase.COMMIT
        if self.kernel.ending is None and not self.limits.reached:
            # An agent that comes for its next look only later still gets the frames up to it; the
            # one the look may open on right now stays out of its way.
            self._sample(d.next_tick + 1)
        self.kernel.emit(Commit(outcome))
        # A limit ends the episode here, whenever the agent looks next.
        if self.limits.reached and not self._horizon_reached():
            self.kernel.end(self.limits.reached, self.kernel.semantic)

    def _committed(self, event: OutcomeCommitted) -> None:
        if self.phase is not _Phase.COMMIT:
            return
        kernel = self.kernel
        self.phase = _Phase.SETTLED
        self.decision = None
        self.decisions += 1
        if event.error is not None:
            kernel.invalidate("provider", "action_commit_feedback_failed", event.error)
        if kernel.ending is not None:
            return
        self._loop_top()

    # ---- end checks -------------------------------------------------------------------------

    def _check_end(
        self, then: Callable | None, *, after_action: bool = False, before_landing: bool = False
    ) -> None:
        """Ask whether the episode is over; ``then`` runs when it is not. A check right after an
        action always reads; any other is not asked when it would read what was read already
        (_read_already), and ``then`` runs once that read has answered: at once, or when its
        answer is handled, should another event due earlier have come first. Should a periodic
        check read again before that answer is handled, ``then`` waits for the later read's
        answer (_end_checked)."""
        if then is not None and self._past_deadline():
            return
        if not after_action and self._read_already(before_landing=before_landing):
            if then is not None and self._unanswered is not None:
                self._awaited = (self._unanswered, then)
                return None
            return None if then is None else then()
        self._read_at = self.kernel.semantic
        self._periodic_owed = False
        request = self._unanswered = self.kernel.request()
        if then is not None:
            self._awaited = (request, then)
        self.kernel.emit(CheckEnd(request))

    def _schedule_end_check(self) -> None:
        # The wall clock's world comes to a new environment frame at each of these; the state is
        # read then, during generations too, unless that frame was read already.
        fps = self.config.env_fps
        at = (_floor(self.kernel.semantic * fps) + 1) / fps
        self.kernel.set_timer("end_check", Clock.SEMANTIC, at, Priority.START)

    def _end_checked(self, event: EndChecked) -> None:
        kernel = self.kernel
        asked_at = kernel.asked_at(event.request)
        if self._unanswered == event.request:
            self._unanswered = None
        if kernel.ending is not None:
            return
        if self._count_read(event.error, asked_at):
            return
        if event.ended:
            return kernel.end("environment", asked_at, reason=event.reason)
        if self._awaited is not None and self._awaited[0] == event.request:
            then = self._awaited[1]
            self._awaited = None
            # A periodic check has read since: what waits goes on from that later read's answer,
            # which may be the end, and nothing lands after the end.
            if self._unanswered is not None:
                self._awaited = (self._unanswered, then)
                return
            then()

    def _count_read(self, error: str | None, asked_at: float | None = None) -> bool:
        """Count one state read; True when it is the failure that invalidates the run, which ends
        when that read was asked, as an end a read sees does."""
        if error is None:
            self._failed_reads = 0
            return False
        self._failed_reads += 1
        if self._failed_reads < READ_FAILURE_LIMIT:
            return False
        self.kernel.invalidate("environment", "terminal_state_check_failed", error, at=asked_at)
        return True

    # ---- moving the semantic clock ----------------------------------------------------------

    def _move(self, at: float, then: Callable, priority: Priority = Priority.START) -> None:
        """Bring the semantic clock to ``at``: token ticks advanced in steps, or a wall timer."""
        self._then = then
        if self.token:
            self._target = min(float(at), self.config.max_ticks)
            return self._advance()
        self.kernel.set_timer("wake", Clock.SEMANTIC, at, priority)

    def _moved(self) -> None:
        then, self._then = self._then, None
        then()

    def _advance(self) -> None:
        """One step of at most one tick, cut where a lease ends; each step is followed by the
        release of leases that ended and an end check (sandbox/actions.py
        GuestEnvironment.wait_until_tick)."""
        self._take_frame()
        tick = self._tick()
        if not tick + 1e-9 < self._target:
            return self._moved()
        step = min(1.0, self._target - tick)
        if self.leases:
            step = min(step, max(0.0, min(self.leases.values()) - tick))
            if step <= 1e-9:
                # A lease ending at this tick is released without an end check.
                return self._release(self._advance)
        self._stepping = True
        self.kernel.emit(AdvanceClock(step, escapes=self.phase is not _Phase.WAIT))

    def _clock_stepped(self, event: ClockStepped) -> None:
        if not self._stepping:
            return
        self._stepping = False
        if event.error is not None:
            return self._step_failed("clock_advance_failed", event.error)
        if self.kernel.ending is not None:
            return self._settle()
        self._release(lambda: self._check_end(self._advance))

    def _step_failed(self, reason: str, error: str) -> None:
        """A step of a token-clock move failed to advance or to release keys: the run is invalid,
        for the environment's reasons (sandbox/actions.py GuestEnvironment.wait_until_tick,
        GuestEnvironment._release_clock_keys). A wait whose own step failed is a failed action."""
        if self.phase is _Phase.WAIT:
            self.decision.failed = error
        ended = self.kernel.ending is not None
        self.kernel.invalidate("environment", reason, error)
        if ended:
            self._settle()

    def _release(self, then: Callable) -> None:
        tick = self._tick()
        keys = tuple(key for key, end in self.leases.items() if end <= tick + 1e-9)
        if not keys:
            return then()
        for key in keys:
            del self.leases[key]
        self._released = then
        self._stepping = True
        self.kernel.emit(ReleaseKeys(keys, escapes=self.phase is not _Phase.WAIT))

    def _keys_released(self, event: KeysReleased) -> None:
        if not self._stepping:
            return
        self._stepping = False
        if event.error is not None:
            return self._step_failed("clock_key_release_failed", event.error)
        if self.kernel.ending is not None:
            return self._settle()
        then, self._released = self._released, None
        then()

    # ---- the frames between two looks (frames_per_look) ------------------------------------

    def _sample(self, first: float, before: float | None = None) -> None:
        """Wall clock: which frames to take from now on, by a clock of their own: a timer of
        the kernel's would wait for the action the shell is running. ``before`` keeps one from
        being taken at the very time the next look captures its own."""
        if self.config.frames_per_look is not None and not self.token:
            self.kernel.emit(SampleFrames(first, before))

    def _take_frame(self) -> None:
        """Token clock: the world stands between two steps of a move; take its frame if it is a new
        one and the next look can still give it: one of the last before the look, which comes no
        earlier than the move in hand allows."""
        d, frames = self.decision, self.config.frames_per_look
        if frames is None or self.phase is _Phase.HORIZON:
            return
        frame = _floor(self._tick())
        if self.phase is _Phase.PACE:
            look = d.next_tick
        else:
            look = self._next_observation_tick(d.t_k, self._target)
        if d.seen < frame < look and frame > look - frames:
            d.seen = frame
            self.kernel.emit(TakeFrame())

    # ---- clock arithmetic -------------------------------------------------------------------

    def _horizon_reached(self) -> bool:
        """The tick is at the horizon, within 1e-9 as a move is at its target (_advance): a move
        cut at a horizon off the tick grid stops a float short of it."""
        return self._tick() >= self.config.max_ticks - 1e-9

    def _read_already(self, *, before_landing: bool) -> bool:
        """Whether a state read now would read what the last one read. On the token clock that is
        the same position, which every step of a move makes new. On the wall clock it is the same
        environment frame, except right before landing, where it must be the same reading: real
        time moves on within a frame, and an end since keeps the action from landing."""
        last = self._read_at
        if last is None:
            return False
        if self.token or before_landing:
            return last == self.kernel.semantic
        return _floor(last * self.config.env_fps) == self._tick()

    def _tick(self) -> float:
        """The environment tick: the token clock itself, or whole wall frames since the origin."""
        if self.token:
            return self.kernel.semantic
        return _floor(self.kernel.semantic * self.config.env_fps)

    def _position(self) -> float:
        """The unquantized clock position in environment ticks."""
        if self.token:
            return self.kernel.semantic
        return self.kernel.semantic * self.config.env_fps

    def _semantic_of(self, tick: float) -> float:
        """The semantic time of a tick. On the wall clock the horizon's is the deadline, a few ulp
        past horizon / env_fps once the horizon snapped to a whole tick."""
        if self.token:
            return tick
        if tick >= self.config.max_ticks - 1e-9:
            return self.config.duration_s
        return tick / self.config.env_fps

    def _frames(self, ticks: float) -> float:
        """Environment ticks as input frames."""
        return ticks * self.config.input_fps / self.config.env_fps

    def _ticks(self, frames: float) -> float:
        """Input frames as environment ticks."""
        return frames * self.config.env_fps / self.config.input_fps

    def _next_observation_tick(self, t_k: float, action_end: float) -> float:
        """The first input frame after the observed one and not before the action ends, at the first
        environment tick at or after it, and never past the horizon."""
        frame = max(_floor(self._frames(t_k)) + 1, _ceil(self._frames(action_end)))
        return min(_ceil(self._ticks(frame)), self.config.max_ticks)
