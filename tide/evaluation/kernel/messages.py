"""The user's messages in the middle of a task (tasks/contract.py UserMessage), on the event
kernel, for both interaction policies.

A message with a time is a timer on the semantic clock. One with a condition is said when a state
read finds the condition true, which the environment posts as MessageMet. Each is said once, in the
order they come due, and never after the end, which stops the timers.

Said, a message waits for its policy to hand it to the agent (DeliverMessages): turn-based, just
before the generation on the next frame starts, so one that comes due while the model thinks waits
for that frame; streaming, at once. The access layer posts MessagesReceived when the agent has it.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import ClassVar

from tide.evaluation.kernel.events import Clock, Priority

TIMER = "user_message"  # the kind of the timer a message with a time is said by


@dataclass(frozen=True)
class Message:
    """A message as the policies are configured with it."""

    text: str
    at_s: float | None  # world seconds since the episode's start; None: its task judges when


@dataclass(frozen=True)
class SaidMessage:
    number: int  # its place among the task's messages, from 0
    text: str
    said_at_s: float


# ---- events ----


@dataclass(frozen=True)
class MessageMet:
    """A state read found the condition of message ``number`` true."""

    number: int

    priority: ClassVar[Priority] = Priority.COMPLETION


@dataclass(frozen=True)
class UserSpoke:
    """The user says something now that nobody knew before, as an answer to the agent's question."""

    text: str

    priority: ClassVar[Priority] = Priority.COMPLETION


@dataclass(frozen=True)
class MessagesReceived:
    """The agent first got these messages, at this world second: turn-based, with the frame of
    ``decision``."""

    numbers: tuple[int, ...]
    received_at_s: float
    decision: int | None = None

    priority: ClassVar[Priority] = Priority.COMPLETION


# ---- command ----


@dataclass(frozen=True)
class DeliverMessages:
    """Hand the agent what the user said; wants no answer (KernelAgent.user_said)."""

    messages: tuple[SaidMessage, ...]


def _outcome(message: Message) -> dict:
    return {"text": message.text, "said_at_s": None, "received_at_s": None, "decision": None}


class UserMessages:
    """One episode's messages, for the policy that says them. The semantic clock counts
    ``ticks_per_s`` to the world second."""

    def __init__(self, declared: tuple[Message, ...], ticks_per_s: float) -> None:
        self._declared = declared
        self._ticks_per_s = ticks_per_s
        self._waiting: list[SaidMessage] = []  # said, not handed over yet
        # What became of each, as the snapshot, the run summary and the viewer have it.
        self.outcomes = [_outcome(message) for message in declared]

    def start(self, kernel) -> None:
        self._kernel = kernel
        for number, message in enumerate(self._declared):
            if message.at_s is not None:
                # A time that falls on a tick is that tick, whatever the product rounds to.
                at = round(message.at_s * self._ticks_per_s, 9)
                kernel.set_timer(TIMER, Clock.SEMANTIC, at, Priority.COMPLETION, number=number)

    def add(self, text: str) -> int:
        """The number of a message that was not declared, for ``say``."""
        message = Message(text, None)
        self._declared += (message,)
        self.outcomes.append(_outcome(message))
        return len(self._declared) - 1

    def say(self, number: int) -> None:
        """The user says message ``number``: at its own time, however late the timer is handled,
        or now, for one whose condition was met."""
        message = self._declared[number]
        at_s = message.at_s
        if at_s is None:
            at_s = round(self._kernel.semantic / self._ticks_per_s, 9)
        said = SaidMessage(number, message.text, at_s)
        self._kernel.record("UserMessageSaid", **asdict(said))
        self.outcomes[number]["said_at_s"] = at_s
        self._waiting.append(said)

    def deliver(self) -> None:
        """Hand the agent what was said since the last delivery, if anything was."""
        if self._waiting:
            self._kernel.emit(DeliverMessages(tuple(self._waiting)))
            self._waiting.clear()

    def received(self, event: MessagesReceived) -> None:
        for number in event.numbers:
            self.outcomes[number].update(
                received_at_s=round(event.received_at_s, 9), decision=event.decision
            )
