"""What the access layer remembers of the actions an agent submits.

The access layer is the part of tide that turns interface requests into the referee's events.
It asks this store about every submission before the referee sees it: the streaming referee makes
a new action of every arrival, and a newer waiting action supersedes the one before
(evaluation/kernel/streaming.py ``_arrived``), so a resend that reached it would replace the very
action it repeats. The store keeps each action from the moment it is first received:

- A resend with the same action id and the same content gets the action's current state, and its
  result once settled; it is never posted again. The same id with other content is an invalid
  request.
- It remembers the replies the agent cancelled. The referee only knows the actions it has received,
  so the actions of a cancelled reply that arrive later are cancelled here, before it sees them. Only
  an explicit cancellation counts: reconnecting a model session cancels nothing. An action cancelled
  by its id before it arrived is cancelled alike.
- Once the episode has ended, it takes no new submission, while known actions stay fetchable for
  ``retention_s`` on the episode's operational clock.

It decides only what reaches the referee. The referee decides whether an action executes, and the
access layer reports here what it decided. Not thread-safe: the access layer calls it from one
thread at a time.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import TYPE_CHECKING

from tide.clock import Clock
from tide.interface.server import RequestInvalid
from tide.entity.actions import Action, ActionType
from tide.protocol.act import AskUser, DesktopAction, NoAction

if TYPE_CHECKING:
    from tide.protocol.sheet import TaskSheet


def fault_category(reason: str) -> str:
    """The category of the invalid run an agent's fault makes, by the code it reports
    (Submission.status_reason): provider for a model service's failure, whose codes start with
    provider_ (provider_rate_limited, provider_unavailable, provider_stream_interrupted, ...),
    agent for any other."""
    return "provider" if reason.startswith("provider_") else "agent"


def unknown_frame(frame_id: str) -> RequestInvalid:
    """The answer to an action on a frame no look gave."""
    return RequestInvalid(
        "unknown_frame",
        f"no look answered with frame {frame_id!r}; name the frame_id of the look's own frame, not of "
        "one in its earlier",
    )


class State(str, Enum):
    RECEIVED = "received"  # taken in; the referee has not settled it yet
    SETTLED = "settled"  # the referee settled it, with a result
    # The agent cancelled it, or its reply: the referee withdrew it, with a result, or it came after
    # that and was never posted, and has none.
    CANCELLED = "cancelled"


@dataclass(frozen=True)
class Receipt[R]:
    """The answer to a submission."""

    state: State
    result: R | None = None
    # The action's first receipt: post its arrival to the referee now. No later one has it.
    post: bool = False
    first: bool = field(default=False, compare=False)  # whether it is the first one, posted or not


@dataclass
class _Action[C, R]:
    reply_id: str
    content: C
    state: State
    result: R | None = None


class ActionStore[C, R]:
    """One episode's actions, from their first submission until the retention after the end has
    passed. ``C`` is what a submission carries besides its ids, compared whole on a resend; ``R``
    is the referee's result of an action."""

    def __init__(self, clock: Clock, retention_s: float) -> None:
        self._clock = clock  # the operational clock: it still runs after the end
        self._retention_s = retention_s
        self._actions: dict[str, _Action[C, R]] = {}  # by action id, in arrival order
        self._cancelled_replies: set[str] = set()
        self._cancelled_actions: set[str] = set()  # cancelled before they arrived
        self._ended_at: float | None = None

    def submit(self, action_id: str, reply_id: str, content: C) -> Receipt[R] | None:
        """The action's receipt; None for a new one once the episode has ended."""
        a = None if self._expired() else self._actions.get(action_id)
        if a is not None:
            if a.reply_id != reply_id or a.content != content:
                raise RequestInvalid(
                    "action_id_conflict",
                    f"{action_id!r} came before with other content; every action has an id of its own",
                )
            return Receipt(a.state, a.result)
        if self._ended_at is not None:
            return None
        cancelled = action_id in self._cancelled_actions or reply_id in self._cancelled_replies
        state = State.CANCELLED if cancelled else State.RECEIVED
        self._actions[action_id] = _Action(reply_id, content, state)
        return Receipt(state, post=not cancelled, first=True)

    def report(self, action_id: str, state: State, result: R | None = None) -> None:
        """What the referee did with a posted action: SETTLED, or CANCELLED when it withdrew it for
        its cancelled reply, with its result. It may settle actions after the end, as the end
        settles those still waiting."""
        a = self._actions[action_id]
        a.state, a.result = state, result

    def cancel_reply(self, reply_id: str) -> tuple[str, ...]:
        """Remember that the agent gave the reply up, and name its actions not settled yet, in
        arrival order: the ones the referee may still withdraw. It may have started one of them
        already; that one it settles as any other."""
        self._cancelled_replies.add(reply_id)
        return tuple(
            i
            for i, a in self._actions.items()
            if a.reply_id == reply_id and a.state is State.RECEIVED
        )

    def cancel_actions(self, action_ids: list[str]) -> tuple[str, ...]:
        """Cancel actions by id, as ``cancel_reply`` does a reply's: an id not received yet is
        remembered and cancelled when it comes, and of the others, the ones not settled yet are
        named."""
        self._cancelled_actions |= {i for i in action_ids if i not in self._actions}
        return tuple(i for i in action_ids if self.state(i) is State.RECEIVED)

    def unsettled(self) -> tuple[str, ...]:
        """The actions the referee has not done with yet, in arrival order."""
        return tuple(i for i, a in self._actions.items() if a.state is State.RECEIVED)

    def state(self, action_id: str) -> State | None:
        """The action's state; None when it was never received."""
        a = self._actions.get(action_id)
        return None if a is None else a.state

    def end(self) -> None:
        """Take no new action from now on, and keep the known ones for the retention."""
        self._ended_at = self._clock.monotonic()

    def _expired(self) -> bool:
        return (
            self._ended_at is not None
            and self._clock.monotonic() >= self._ended_at + self._retention_s
        )


def ends(action: DesktopAction | NoAction) -> bool:
    """Whether the agent says by it that it has finished."""
    return action.type in ("done", "fail")


def as_action(action: DesktopAction | AskUser) -> Action:
    """The action as the referee runs it. A question goes to the user, and the desktop has a wait."""
    if isinstance(action, AskUser):
        return Action.wait()
    return Action(ActionType(action.type), dict(action.parameters))


def asks(action: DesktopAction | AskUser | NoAction, sheet: TaskSheet) -> str | None:
    """What the agent asks its user by it, in an episode whose user answers."""
    return action.parameters.text if sheet.task.user_answers and action.type == "ask" else None
