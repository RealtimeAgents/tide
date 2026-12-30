"""The turn-based access layer: an external agent's look and act, turned into the turn-based
shell's agent calls.

``TurnAccess`` is the agent the shell (evaluation/shell.py) drives, and the interface server's
backend (server.py Backend): the server calls ``sheet``, ``look``, ``act`` and ``cancel`` from
threads of its own; a look and an act block until they have an answer.

- ``generate`` takes the decision's frame and waits for the act that settles it. A look returns
  that frame, as often as it is asked, until it has an action; nothing is posted, so no new
  decision starts. Each time it has a cursor of its own (cursors.py), and a look that names one of
  them has asked for the next frame too early.
- ``act`` finds the decision by the frame it names. It hands its submission to ``generate`` as the
  result dict the shell settles, and answers once the shell commits the decision's outcome. A frame
  takes its first action id only; a resent one gets its stored result (actions.py ActionStore). A
  submission of several actions is one act too, answered once with a result per action.
- The outcome is confirmed by the next look, whatever cursor it names: only then is
  OutcomeCommitted posted and the referee captures the next frame, which the look waits for.
- The end is pushed as a notice.
- The end posts OutcomeCommitted for an outcome still unconfirmed, so the episode can finish; an
  agent that never confirms is invalidated after ``confirm_timeout_s`` (None: never).
- What the user says while the agent works (``user_said``) goes with the next frame. It counts as
  received when a look first returns that frame.

The frame packet, page structure included, is look.py's.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING

from tide.clock import Clock
from tide.entity.actions import Action, Observation
from tide.entity.model import PendingDecision
from tide.evaluation.kernel.events import Invalidated, Outcome, OutcomeCommitted
from tide.evaluation.kernel.messages import MessagesReceived, SaidMessage
from tide.interface.actions import (
    ActionStore,
    State,
    as_action,
    asks,
    ends,
    fault_category,
    unknown_frame,
)
from tide.interface.cursors import Cursors
from tide.interface.look import Ears, UnboundFrame, end_notice, frame_packet, user_message
from tide.interface.results import action_settled
from tide.interface.server import RequestInvalid
from tide.protocol.act import (
    ActionList,
    ActionSettled,
    ActReceipt,
    CancelRequest,
    CancelResult,
    Submission,
    Usage,
)
from tide.protocol.base import EpisodeEnded
from tide.protocol.look import FramePacket, LookRequest, LookResult
from tide.protocol.schema import Notice
from tide.protocol.sheet import TaskSheet

if TYPE_CHECKING:
    from tide.sandbox.sound import DesktopSound


@dataclass
class _Turn:
    """One decision, from its frame until its outcome is confirmed."""

    decision: int
    generation: int
    packet: FramePacket | None  # without a cursor, which each look adds; dropped once confirmed
    given: threading.Event  # set when an act hands the result, or the generation is aborted
    result: dict | None = None  # the act's, as the shell settles it
    handed_at: float | None = None  # when a look first returned its frame, operational seconds
    action_id: str | None = None  # of the action it took
    outcome: ActionSettled | None = None
    confirmed: bool = False
    # The confirmation timed out: decided under the lock, so a later confirmation no longer counts
    # and the end confirms it, after the run was invalidated.
    timed_out: bool = False
    timer: object | None = None  # the confirmation timeout while unconfirmed, if there is one


@dataclass
class _Ended:
    notice: EpisodeEnded
    # The decision in hand at the end still reports an outcome (the kernel is past its
    # generation); its act waits for it.
    outcome_pending: bool


class TurnAccess:
    """The KernelAgent of an external agent under the turn-based rules."""

    def __init__(
        self,
        clock: Clock,
        sheet: TaskSheet,
        *,
        confirm_timeout_s: float | None,
        retention_s: float,
        finished: Callable[[str], None] = lambda said: None,
        asked: Callable[[str], None] = lambda question: None,
        sound: DesktopSound | None = None,
        lands_after_s: float = 0.0,
    ) -> None:
        """``clock`` is the episode's operational clock; ``sheet`` the episode's task sheet, which
        decides what a frame packet carries. ``finished`` gets a done or a fail where the sheet has the
        agent end the episode, and ``asked`` a question where it says that the user answers. ``sound`` is
        what an agent that hears gets to hear. An action lands ``lands_after_s`` seconds after it came, where the run
        has such a delay: so do these two, unless the episode is over by then."""
        self._lands_after_s = lands_after_s
        self._ears, self._heard_to = Ears(sound), 0
        self._finished, self._asked = finished, asked
        self._clock = clock
        self._sheet = sheet
        self._confirm_timeout_s = confirm_timeout_s
        self._notify: Callable[[Notice], bool] | None = None
        self._store: ActionStore[Submission, ActionSettled] = ActionStore(clock, retention_s)
        self._lock = threading.Lock()
        self._changed = clock.event()  # set and replaced on every change the waiters watch
        self._turns: dict[int, _Turn] = {}  # by decision
        self._by_generation: dict[int, _Turn] = {}
        self._by_frame: dict[str, _Turn] = {}  # those whose frame a look returned
        self._cursors: Cursors[_Turn] = Cursors()
        self._latest: _Turn | None = None
        self._aborted: set[int] = set()  # generations aborted, also before generate() ran
        self._ended: _Ended | None = None
        self._unheard: tuple[SaidMessage, ...] = ()  # said, on no frame a look returned yet
        self._post: Callable[[object], None] | None = None
        self._origin = 0.0
        self.started = clock.event()  # the first look came: the runner starts the episode

    # ---- the shell's side -----------------------------------------------------------------

    def bind_inbox(self, post: Callable[[object], None], origin: float) -> None:
        self._post, self._origin = post, origin
        self._heard_to = self._ears.begin(post, origin)

    def user_said(self, messages: tuple[SaidMessage, ...]) -> None:
        with self._lock:
            self._unheard += messages

    def generate(
        self, generation: int, decision: int, observation: Observation, remaining_tokens: int | None
    ) -> PendingDecision:
        """The worker: hand the frame to the looks, and wait for the act that settles it."""
        sheet = self._sheet
        # The token clock's timestamps are world seconds; the wall clock's are Unix seconds, of the
        # world's time under a tempo.
        seconds = observation.timestamp - (self._origin if sheet.rules.clock == "wall" else 0.0)
        error = packet = None
        sound, self._heard_to = self._ears.since(self._heard_to)
        try:
            packet = frame_packet(
                observation,
                sheet,
                cursor="",
                origin=self._origin,
                remaining_s=max(0.0, sheet.limits.time_s - seconds),
                remaining_tokens=remaining_tokens,
                sound=sound,
                user_messages=tuple(user_message(m, sheet) for m in self._unheard) or None,
            )
        except UnboundFrame as unbound:
            error = unbound.reason
        turn = _Turn(decision, generation, packet, self._clock.event())
        with self._lock:
            self._by_generation[generation] = turn
            if error is None:
                self._turns[decision] = turn
                self._latest = turn
                self._changed_now()
            # Aborted before this worker ran, the kernel gave the generation up already.
            if generation in self._aborted or self._ended is not None:
                turn.given.set()
        if error is not None:
            # As the SoM inspection invalidates the run for it, but before the agent sees it.
            return PendingDecision(
                generation,
                decision,
                {
                    "action": None,
                    "latency": 0.0,
                    "invalid_category": "tool",
                    "invalid_reason": "inspection_protocol_error",
                    "invalid_detail": error,
                },
            )
        self._clock.wait(turn.given, None)
        with self._lock:
            result = turn.result
        if result is None:  # aborted; the kernel discards it
            result = {"action": None, "latency": 0.0, "stale": True}
        return PendingDecision(generation, decision, result)

    def abort(self, generation: int) -> None:
        with self._lock:
            self._aborted.add(generation)
            turn = self._by_generation.get(generation)
        if turn is not None:
            turn.given.set()

    def _lands(self, effect: Callable[[], object]) -> None:
        if self._lands_after_s:
            self._clock.timer(self._lands_after_s, lambda: self._ended or effect())
        else:
            effect()

    def commit(self, outcome: Outcome) -> None:
        """Store the decision's outcome and wake its act; the next look confirms it. After the end
        it is confirmed here."""
        with self._lock:
            turn = self._turns[outcome.decision]
            turn.outcome = action_settled(turn.action_id, outcome)
            self._store.report(turn.action_id, State.SETTLED, turn.outcome)
            ended = self._ended is not None
            if ended:
                turn.confirmed = True
            elif self._confirm_timeout_s is not None:
                turn.timer = self._clock.timer(
                    self._confirm_timeout_s, lambda: self._confirm_timed_out(turn)
                )
            self._changed_now()
        if ended:
            self._post(OutcomeCommitted(turn.decision))

    def episode_ended(self, cause: str, reason: str | None, outcome_pending: bool) -> None:
        """The referee's first end signal (FreezeSnapshot): refuse new actions, answer looks and
        acts with the end, and confirm the outcome still unconfirmed, which the kernel waits
        for to finish."""
        notice = end_notice(cause, reason)
        with self._lock:
            self._ended = _Ended(notice, outcome_pending)
            self._store.end()
            turn = self._latest
            release = turn is not None and turn.outcome is not None and not turn.confirmed
            if release:
                self._confirm(turn)
            self._changed_now()
        if release:
            self._post(OutcomeCommitted(turn.decision))
        if self._notify is not None:
            self._notify(notice)

    def _confirm(self, turn: _Turn) -> None:
        """The caller holds the lock."""
        turn.confirmed = True
        turn.packet = None
        if turn.timer is not None:
            turn.timer.cancel()

    def _confirm_timed_out(self, turn: _Turn) -> None:
        """The agent never confirmed the outcome: the run is invalid, and the end confirms it."""
        with self._lock:
            if turn.confirmed or self._ended is not None:
                return
            turn.timed_out = True
        self._post(
            Invalidated(
                "agent",
                "feedback_confirm_timeout",
                f"decision {turn.decision} unconfirmed after {self._confirm_timeout_s:g}s",
            )
        )

    # ---- the transport's side -------------------------------------------------------------

    def bind_notify(self, notify: Callable[[Notice], bool]) -> None:
        self._notify = notify

    def sheet(self) -> TaskSheet:
        return self._sheet

    def cancel(self, request: CancelRequest) -> CancelResult:
        # A frame takes one action, settled before the next frame: nothing waits to be withdrawn.
        raise RequestInvalid("cancel_not_turn_based", "turn-based rules have no cancel")

    def look(self, request: LookRequest) -> LookResult:
        """The frame that waits for its action; once it has one, the frame after it, which the
        referee captures when this look has confirmed the outcome."""
        self.started.set()
        while True:
            confirmed = None
            with self._lock:
                if self._ended is not None:
                    return self._ended.notice
                after = None
                if request.after is not None:
                    _, after = self._cursors.find(request.after)
                turn = self._latest
                if turn is not None and turn.outcome is None:
                    if turn.action_id is None and turn is after:
                        raise RequestInvalid(
                            "not_acted_yet",
                            f"nothing comes after frame {turn.packet.frame_id!r} before an action on "
                            "it, which may be a no_action; a look without a cursor gives it again",
                        )
                    if turn.action_id is None or after is None:
                        return self._answer(turn)
                elif turn is not None and not (turn.confirmed or turn.timed_out):
                    self._confirm(turn)
                    confirmed = turn.decision
                changed = self._changed
            if confirmed is not None:
                self._post(OutcomeCommitted(confirmed))
            self._clock.wait(changed, None)

    def _answer(self, turn: _Turn) -> FramePacket:
        """The turn's frame, for one look (the caller holds the lock)."""
        if turn.handed_at is None:
            turn.handed_at = self._clock.monotonic()
            self._by_frame[turn.packet.frame_id] = turn
            self._heard(turn)
        return turn.packet.model_copy(update={"cursor": self._cursors.give(turn)})

    def _heard(self, turn: _Turn) -> None:
        """A look returns the turn's frame for the first time, and with it what the user said (the
        caller holds the lock)."""
        if not self._unheard:
            return
        numbers, self._unheard = tuple(m.number for m in self._unheard), ()
        if self._sheet.rules.clock == "wall":
            at_s = (self._clock.time() - self._origin) * (self._sheet.rules.tempo or 1.0)
        else:  # the world stands at the frame while the agent has it
            at_s = turn.packet.captured_at.seconds
        self._post(MessagesReceived(numbers, at_s, turn.decision))

    def act(self, submission: Submission) -> ActReceipt:
        """Settle the decision on the submission's frame with it, and answer with what came of it once
        the shell committed that. A resend answers the same; the end answers new actions."""
        action_id = submission.action_id
        with self._lock:
            turn = self._by_frame.get(submission.frame_id)
            refusal = self._refusal(submission, turn)
            if refusal is not None:
                if self._ended is not None:
                    return self._ended.notice
                raise refusal
            receipt = self._store.submit(action_id, submission.reply_id or "", submission)
            if receipt is None:
                return self._ended.notice
            if receipt.post:
                turn.action_id = action_id
                turn.result = self._result(submission, turn)
                turn.given.set()
                if self._sheet.rules.ended_by == "agent" and ends(submission.action):
                    self._lands(partial(self._finished, submission.action.type))
                if question := asks(submission.action, self._sheet):
                    self._lands(partial(self._asked, question))
        while True:
            with self._lock:
                if turn.outcome is not None:
                    return turn.outcome
                ended = self._ended
                if ended is not None and not (ended.outcome_pending and turn is self._latest):
                    return ended.notice
                changed = self._changed
            self._clock.wait(changed, None)

    def _refusal(self, submission: Submission, turn: _Turn | None) -> RequestInvalid | None:
        """What is wrong with the submission on the frame of ``turn``, None for one no look gave (the
        caller holds the lock)."""
        if isinstance(submission.action, ActionList):
            given, most = len(submission.action.actions), self._sheet.actions.per_turn
            if most is None:
                return RequestInvalid("one_action_per_turn", "the task sheet allows no list")
            if given > most:
                return RequestInvalid("too_many_actions", f"{given}, of {most} at most")
            if self._sheet.rules.ended_by == "agent" and any(map(ends, submission.action.actions)):
                return RequestInvalid("end_in_a_list", "send done or fail on its own")
        if turn is None:
            return unknown_frame(submission.frame_id)
        if turn.action_id not in (None, submission.action_id):
            return RequestInvalid("already_acted", turn.action_id)
        return None

    def _result(self, submission: Submission, turn: _Turn) -> dict:
        """The submission as the result dict the shell settles (episode_records.py): its action,
        latency, token count, protocol failure or fault."""
        action = submission.action
        if isinstance(action, ActionList):
            actions = tuple(as_action(each) for each in action.actions)
        else:
            actions = None
        r: dict = {
            "action": (
                actions[0]
                if actions is not None
                else None
                if action.type == "no_action"
                else as_action(action)
            ),
            # From the frame's handing out to the act's arrival, both on the operational clock.
            "latency": self._clock.monotonic() - turn.handed_at,
            "action_id": submission.action_id,
        }
        if actions is not None:
            r["actions"] = actions
        if self._sheet.rules.ended_by == "agent" and ends(action):
            r["asked_to_end"] = True  # the sheet wants this done or fail, which is no error then
        usage = submission.usage or Usage()
        if usage.output_tokens is not None:
            r["provider_output_tokens"] = usage.output_tokens
        else:
            # Unknown on the wall clock and paused; the finite token clock invalidates the run.
            r["provider_usage_missing_reason"] = "agent_reported_no_output_tokens"
        if usage.spent_usd is not None:
            r["spent_usd"] = usage.spent_usd
        # The agent's declared status is the one record of whether its reply was a valid action
        # (reporting.py summarize_run_metrics): tide never sees the reply. A third-party agent
        # declares none, and its decisions have no valid_action.
        if submission.status == "format_broken":
            # Run as one wait and recorded as a protocol failure, unlike a real no action.
            r["action"] = Action.wait()
            r.pop("actions", None)
            r["action_protocol"] = {
                "source": "agent_status",
                "valid_action": False,
                "protocol_failure": submission.status_reason or "format_broken",
            }
        elif submission.status == "normal":
            r["action_protocol"] = {"source": "agent_status", "valid_action": True}
        elif submission.status == "fault":
            reason = submission.status_reason or "agent_fault"
            r.update({"invalid_category": fault_category(reason), "invalid_reason": reason})
        return r

    def _changed_now(self) -> None:
        """Wake every waiter (caller holds the lock)."""
        changed, self._changed = self._changed, self._clock.event()
        changed.set()
