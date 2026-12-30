"""The list a turn-based reply gives when it names several actions, as the turn policy runs it
(turns.py): which action is in hand, and what came of those before it. The rules are the policy's;
this only keeps the place."""

from __future__ import annotations

from tide.entity.actions import Action, ActionType
from tide.evaluation.kernel.events import ListedOutcome


def as_run(action: Action | None, protocol_failure: str | None) -> tuple[Action | None, str | None]:
    """The action as the loop runs it, with its protocol failure. The loop has no terminal actions:
    a DONE or FAIL is a wait."""
    if action is not None and action.action_type in (ActionType.DONE, ActionType.FAIL):
        return Action.wait(), "unsupported_terminal_action"
    return action, protocol_failure


class ActionList:
    def __init__(self, actions: tuple[Action, ...]) -> None:
        self.actions = [as_run(action, None) for action in actions]
        self.outcomes: list[ListedOutcome] = []

    @property
    def index(self) -> int:
        """The place in the list of the action in hand, from 0."""
        return len(self.outcomes)

    def settle(self, status: str, detail: str = "") -> None:
        """The action in hand came to ``status``; the next one is in hand now."""
        action, protocol_failure = self.actions[self.index]
        self.outcomes.append(ListedOutcome(action, status, detail, protocol_failure))

    @property
    def done(self) -> bool:
        return self.index == len(self.actions)
