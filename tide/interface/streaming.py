"""The streaming rules' access layer: the agent the streaming shell drives for an external agent.

The shell runs it as it runs the native streaming agent (evaluation/streaming_shell.py
StreamingKernelAgent), and it is the interface server's backend (server.py Backend): the agent's
three tools come in on the server's threads:

- A push only keeps the frame as the newest. A look returns the newest frame as look.py's
  packet, with the news: the actions that settled and what the user said. The news stays here until
  a look names a cursor (cursors.py) at or after that of the answer which first brought it, so that
  an answer lost on its way costs nothing; a look that names none has received all that was sent. One
  that names a cursor first waits for a newer frame or for news. The first look waits until the
  first reply has started: an action needs its generation.
- The whole episode is one reply, ``generate``, which returns only when the referee gives it up,
  at the end.
- An act posts ActionArrived with the time tide took it in, and the age of the frame it names
  (_Frame below). The action store (actions.py) dedups it first: the referee makes a new action of
  every arrival, which supersedes the one waiting.
- A cancel withdraws actions by id or by reply: the store cancels the ones that come later, and
  the referee withdraws the ones still waiting or waiting for their read, and keeps the ones
  executing or settled (kernel/streaming.py ``_calls_cancelled``). The cancel waits for that
  verdict, which comes back as their outcomes (Commit) and the CallCancelled records.
- What the user says while the agent works (``user_said``) is a notice too, sent at once where a
  notice channel is open. It counts as received the first time it is sent, either way.
- A fault the agent reports invalidates the run.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from tide.clock import Clocks
from tide.entity.actions import Observation
from tide.evaluation.kernel.events import Invalidated, Outcome
from tide.evaluation.kernel.messages import MessagesReceived, SaidMessage
from tide.evaluation.kernel.streaming import (
    CANCELLED_CALL,
    ActionArrived,
    AgentSpent,
    CallsCancelled,
    FrameFoundInvalid,
    FrameGiven,
)
from tide.interface.actions import (
    ActionStore,
    Receipt,
    State,
    as_action,
    asks,
    ends,
    fault_category,
    unknown_frame,
)
from tide.interface.cursors import Cursors
from tide.interface.look import Ears, end_notice, frame_packet, user_message
from tide.interface.results import action_settled, not_run
from tide.interface.server import RequestInvalid
from tide.protocol.act import (
    ActionList,
    ActionSettled,
    CancelActions,
    CancelReply,
    CancelResult,
    NoAction,
    Received,
    Submission,
    Usage,
)
from tide.protocol.base import EpisodeEnded
from tide.protocol.look import FramePacket, LookRequest, UserMessage
from tide.protocol.schema import Notice
from tide.protocol.sheet import TaskSheet

if TYPE_CHECKING:
    from tide.sandbox.sound import DesktopSound


@dataclass(frozen=True)
class _Frame:
    number: int  # in push order, from 1: the frame-table entry ActionArrived names
    captured_at: float  # Observation.timestamp: wall time, the world's under a tempo


@dataclass
class _News:
    """What came of an action, or what the user said, until the agent has received it."""

    what: ActionSettled | UserMessage
    sent: int | None = None  # the place of the cursor of the answer that first brought it
    unheard: int | None = None  # of a message sent in no way yet, its number (SaidMessage)


class StreamingAccess:
    """One streaming episode of an external agent. It waits, and keeps results, on the operational
    clock of ``clocks``, the episode's; an action arrives in the world's time, which is another
    under a tempo. ``sheet`` is the episode's task sheet."""

    def __init__(
        self,
        clocks: Clocks,
        sheet: TaskSheet,
        *,
        retention_s: float,
        finished: Callable[[str], None] = lambda said: None,
        asked: Callable[[str], None] = lambda question: None,
        sound: DesktopSound | None = None,
    ) -> None:
        """``finished``, ``asked`` and ``sound`` as TurnAccess has them (turns.py)."""
        self._ears, self._heard_to = Ears(sound), 0  # up to where some answer has brought it
        self._finished, self._asked = finished, asked
        self._clocks = clocks
        self._clock = clock = clocks.operational
        self._sheet = sheet
        self._notify: Callable[[Notice], bool] | None = None
        self._store: ActionStore[Submission, ActionSettled] = ActionStore(clock, retention_s)
        self._lock = threading.Lock()
        self._waiters: list[threading.Event] = []
        self._post = None
        self._origin = 0.0
        self._newest: tuple[Observation, _Frame] | None = None  # the one frame image kept
        self._pushes = 0
        # The frames a look handed out, by frame id: only their number and time, so that the
        # table stays small over a long episode.
        self._given: dict[str, _Frame] = {}
        # Each with the number of its answer's frame and the place in the sound it brought it up to.
        self._cursors: Cursors[tuple[int, int]] = Cursors()
        self._news: list[_News] = []  # in the order it came
        self._generation: int | None = None
        self._released = clock.event()  # the reply was given up
        # A done or a fail, by its id, that waits for these: itself and the actions sent before it. The
        # referee runs it as a wait, which ends where it lands, whatever is still to run.
        self._ending: dict[str, tuple[str, float, set[str]]] = {}
        self._questions: dict[
            str, str
        ] = {}  # of its user, which they get when the referee takes them
        self._kept: set[str] = set()  # actions the referee would not withdraw (CallCancelled)
        self._ended: EpisodeEnded | None = None

    # ---- the agent's tools, on its threads ----------------------------------------------------

    def sheet(self) -> TaskSheet:
        return self._sheet

    def bind_notify(self, notify: Callable[[Notice], bool]) -> None:
        self._notify = notify

    def look(self, request: LookRequest) -> FramePacket | EpisodeEnded:
        """The newest frame with the news; under ``after`` once there is a frame newer than that
        answer's, or any news."""
        self._wait_until(self._open)
        with self._lock:
            has, heard = (0, 0) if self._ended is not None else self._received(request.after)
        self._wait_until(
            lambda: self._ended is not None or self._news or self._newest[1].number > has
        )
        with self._lock:
            if self._ended is not None:
                return self._ended
            observation, frame = self._newest
            news = [each.what for each in self._news]
            sound, self._heard_to = self._ears.since(heard)
            # The push checked the binding the packet needs.
            packet = frame_packet(
                observation,
                self._sheet,
                cursor=self._cursors.give((frame.number, self._heard_to)),
                origin=self._origin,
                remaining_s=max(
                    0.0, self._sheet.limits.time_s - (frame.captured_at - self._origin)
                ),
                results=tuple(each for each in news if isinstance(each, ActionSettled)),
                sound=sound,
                user_messages=tuple(each for each in news if isinstance(each, UserMessage)) or None,
            )
            if packet.frame_id not in self._given:
                self._given[packet.frame_id] = frame
                now = self._clocks.world(self._clock.time())
                self._post(FrameGiven(packet.frame_id, now - self._origin, now - frame.captured_at))
            for each in self._news:
                each.sent = each.sent or self._cursors.given
            self._heard([each for each in self._news if each.unheard is not None])
            return packet

    def act(self, submission: Submission) -> Received | ActionSettled | EpisodeEnded:
        with self._lock:
            # Read under the lock, so that arrivals are posted in the order of their times.
            arrived = self._clocks.world(self._clock.time())
            action_id = submission.action_id
            if self._ended is None:
                if isinstance(submission.action, ActionList):
                    raise RequestInvalid(
                        "one_action_per_turn",
                        "streaming takes an action at any time; send each on its own",
                    )
                if submission.frame_id not in self._given:
                    raise unknown_frame(submission.frame_id)
            receipt = self._store.submit(action_id, submission.reply_id, submission)
            if receipt is None:
                return self._ended
            if not receipt.post:
                if receipt.first:  # cancelled before it came: the reply cost a request all the same
                    self._post(AgentSpent((submission.usage or Usage()).spent_usd))
                return self._state(action_id, receipt)
            if submission.status == "fault":
                reason = submission.status_reason or "agent_fault"
                self._post(Invalidated(fault_category(reason), reason))
                return self._settle_here(not_run(action_id, "invalid_run"))
            if isinstance(submission.action, NoAction) or submission.status == "format_broken":
                # Nothing runs, as for a native reply's protocol failure. It cost a request all the same.
                self._post(AgentSpent((submission.usage or Usage()).spent_usd))
                return self._settle_here(not_run(action_id, "no_action", submission.status_reason))
            if self._sheet.rules.ended_by == "agent" and ends(submission.action):
                waits = set(self._store.unsettled())
                self._ending[action_id] = submission.action.type, arrived - self._origin, waits
            if question := asks(submission.action, self._sheet):
                self._questions[action_id] = question
            self._post(self._arrival(submission, arrived))
            return Received(action_id=action_id)

    def cancel(self, request: CancelActions | CancelReply) -> CancelResult:
        self._wait_until(self._open)
        with self._lock:
            if isinstance(request, CancelReply):
                named = asked = self._store.cancel_reply(request.reply_id)
                unseen = set()
            else:
                named = tuple(request.action_ids)
                unseen = {i for i in named if self._store.state(i) is None}
                asked = self._store.cancel_actions(request.action_ids)
            if asked and self._ended is None:
                self._post(CallsCancelled(self._generation, asked))
        self._wait_until(lambda: self._ended is not None or all(map(self._answered, asked)))
        with self._lock:
            cancelled = [i for i in named if i in unseen or self._store.state(i) is State.CANCELLED]
            started = [i for i in named if i not in cancelled]
            return CancelResult(cancelled=cancelled, started=started)

    # ---- the shell's side ---------------------------------------------------------------------

    def bind_inbox(self, post, origin: float) -> None:
        self._post, self._origin = post, origin
        self._heard_to = self._ears.begin(post, origin)

    def push(self, observation: Observation) -> None:
        metadata = observation.metadata
        # At the screenshot level a frame carries no page structure to bind.
        error = (
            None if self._sheet.frames.observation == "screenshot" else _inspection_error(metadata)
        )
        if error is not None:
            self._post(FrameFoundInvalid(metadata.get("observation_id"), error))
            raise RuntimeError(f"the frame's inspection is invalid: {error}")
        with self._lock:
            self._pushes += 1
            self._newest = (observation, _Frame(self._pushes, observation.timestamp))
            self._wake()

    def user_said(self, messages: tuple[SaidMessage, ...]) -> None:
        with self._lock:
            for said in messages:
                message = _News(user_message(said, self._sheet), unheard=said.number)
                self._news.append(message)
                if self._notify(message.what):
                    self._heard([message])
            self._wake()

    def generate(self, generation: int) -> None:
        """The episode's one reply: the agent's actions arrive on their own until the referee
        gives it up."""
        with self._lock:
            self._generation = generation
            self._wake()
        self._clock.wait(self._released, None)

    def abort(self, generation: int) -> None:
        self._released.set()

    def commit(self, outcome: Outcome) -> None:
        """One action's outcome: stored first, then handed out by the next look."""
        settled = action_settled(outcome.call_id, outcome)
        cancelled = outcome.status == CANCELLED_CALL
        with self._lock:
            self._store.report(
                outcome.call_id, State.CANCELLED if cancelled else State.SETTLED, settled
            )
            self._news.append(_News(settled))
            question = self._questions.pop(outcome.call_id, None)
            if settled.execution.status != "applied":  # cancelled, or refused as one beyond a limit
                self._ending.pop(outcome.call_id, None)
                question = None
            for _, _, waits in self._ending.values():
                waits.discard(outcome.call_id)
            over = [action_id for action_id, (_, _, waits) in self._ending.items() if not waits]
            finished = [self._ending.pop(action_id) for action_id in over]
            self._wake()
        if question is not None:
            self._asked(question)
        for said, at_s, _ in finished:
            self._finished(said, at_s=at_s)

    def call_cancelled(self, record: dict) -> None:
        """The referee's CallCancelled record: it kept the action, executing or settled."""
        with self._lock:
            self._kept.add(record["call_id"])
            self._wake()

    def episode_ended(self, cause: str, reason: str | None, outcome_pending: bool) -> None:
        """The episode ended (the shell's FreezeSnapshot; evaluation/shell.py KernelAgent): new
        actions are taken no more, and every look and new submission answers the end, which is
        pushed. Streaming has no decision in hand: ``outcome_pending`` is False."""
        with self._lock:
            self._store.end()
            self._ended = notice = end_notice(cause, reason)
            self._wake()
        if self._notify is not None:
            self._notify(notice)

    # ---- helpers --------------------------------------------------------------------------------

    def _received(self, after: str | None) -> tuple[int, int]:
        """Drop the news the agent has: all that was first sent by the answer of the cursor
        ``after`` or before it, and without a cursor all that was sent. The number of that answer's
        frame, 0 without one, and up to where the agent has the sound. The caller holds the lock."""
        place, had = self._cursors.given, (0, self._heard_to)
        if after is not None:
            place, had = self._cursors.find(after)
        self._news = [each for each in self._news if each.sent is None or each.sent > place]
        return had

    def _heard(self, messages: list[_News]) -> None:
        """The agent is sent these for the first time. The caller holds the lock."""
        if messages:
            at_s = self._clocks.world(self._clock.time()) - self._origin
            self._post(MessagesReceived(tuple(each.unheard for each in messages), at_s))
        for each in messages:
            each.unheard = None

    def _open(self) -> bool:
        return self._generation is not None or self._ended is not None

    def _answered(self, action_id: str) -> bool:
        """The referee has said whether it withdrew the action."""
        return action_id in self._kept or self._store.state(action_id) in (
            State.SETTLED,
            State.CANCELLED,
        )

    def _wait_until(self, ready) -> None:
        """Wait until ``ready()``, read under the lock, holds. A waiter never holds the lock."""
        while True:
            with self._lock:
                if ready():
                    return
                woken = self._clock.event()
                self._waiters.append(woken)
            self._clock.wait(woken, None)

    def _wake(self) -> None:
        """The caller holds the lock."""
        for woken in self._waiters:
            woken.set()
        self._waiters.clear()

    def _arrival(self, submission: Submission, arrived: float) -> ActionArrived:
        """The action as the referee gets it, ``arrived`` at that Unix time of the world's. The
        caller holds the lock."""
        frame = self._given[submission.frame_id]
        return ActionArrived(
            self._generation,
            as_action(submission.action),
            arrived - self._origin,
            submission.action_id,
            frame.number,
            arrived - frame.captured_at,
            # Frames pushed after it by now; every push so far was before now.
            self._pushes - frame.number,
            spent_usd=(submission.usage or Usage()).spent_usd,
        )

    def _settle_here(self, settled: ActionSettled) -> ActionSettled:
        """An action that never reaches the referee. The caller holds the lock."""
        self._store.report(settled.action_id, State.SETTLED, settled)
        return settled

    def _state(self, action_id: str, receipt: Receipt) -> Received | ActionSettled:
        """The answer to an action that is not posted: one known already, or cancelled before it
        came."""
        if receipt.state is State.CANCELLED:
            return not_run(action_id, "cancelled")
        return receipt.result or Received(action_id=action_id)


def _inspection_error(metadata: dict) -> str | None:
    """Why the frame's inspection is invalid; None when it is valid."""
    interactables = metadata.get("interactables")
    if not metadata.get("observation_id"):
        return "observation_missing_identity"
    if not isinstance(interactables, dict):
        return "observation_missing_interactables"
    if interactables.get("scene", {}).get("status") != "ok":
        return "interactables_scene_unavailable"
    if not interactables.get("binding", {}).get("stable"):
        return "interactables_binding_unstable"
    return None
