"""What an agent may use up in an episode besides its time: a number of actions, and US dollars by
its own account (docs/evaluation.md, Limit the actions or the cost). Each policy counts here an
action it takes up, and notes what the agent says it has spent. Once a limit is reached it takes up
no other action, but for the rest of a list that is paid for, and it ends the episode at the first
frame after the last one."""

from __future__ import annotations

# The invalidation of a run with a cost limit whose agent sent an action without saying what it has
# spent: an unknown price is not a price of 0.
UNKNOWN_COST = (
    "provider",
    "missing_cost",
    (
        "a cost limit needs every act to report what the agent has spent (spent_usd); a model "
        "whose price the agent does not know cannot run under one"
    ),
)


class Limits:
    def __init__(self, config) -> None:
        """``config``, a policy's, has ``max_actions`` and ``max_cost_usd``, None for no limit."""
        self.max_actions, self.max_cost_usd = config.max_actions, config.max_cost_usd
        self.actions = 0
        self.spent_usd = 0.0

    def pay(self, spent_usd: float | None) -> bool:
        """Note the agent's total so far; False when a cost limit needs one and there is none."""
        if self.max_cost_usd is None:
            return True
        if spent_usd is None:
            return False
        self.spent_usd = spent_usd
        return True

    @property
    def reached(self) -> str | None:
        """The end cause (events.py END_CAUSES) of the limit that is reached, None while something
        is left."""
        if self.max_actions is not None and self.actions >= self.max_actions:
            return "action_limit"
        if self.max_cost_usd is not None and self.spent_usd >= self.max_cost_usd:
            return "cost_limit"
        return None
