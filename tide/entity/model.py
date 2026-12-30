"""What the referee's shells hold of the agent's decisions."""

from dataclasses import dataclass


@dataclass(frozen=True)
class PendingDecision:
    """One generation's result, as the agent hands it to the shell."""

    generation: int  # the kernel's generation number
    decision: int
    result: dict  # the decision result
