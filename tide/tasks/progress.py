"""How far an episode got: a task's progress, from 0, where the episode starts, to 1, its goal. The
reports show it beside the verdict, which it never changes.

A task says it itself as ``progress`` in what evaluate_snapshot returns (contract.py). ``None``
there means that the result has no partial score, as when the target is an outcome, won or not,
and no score to climb. It is None whether the task was solved or not: a progress given only to
solved episodes would raise the average.
"""

from __future__ import annotations


def score_progress(first, best, target) -> float | None:
    """A game's progress: the share of the way from its first score to its target that its best
    score covers. The best score, so one that falls again takes nothing away. None without a score,
    and when the target is not above the first score, which the game then does not climb from."""
    if first is None or best is None or target <= first:
        return None
    return round(min(1.0, max(0.0, (best - first) / (target - first))), 4)


def episode_progress(evaluation: dict) -> float | None:
    """The progress an evaluation gives: the task's own, or else the share of its checkpoints that
    were reached, all of them when the task was solved another way. None when it gives neither. An
    unsolved task can have reached every checkpoint, and broken one of its rules."""
    if "progress" in evaluation:
        return evaluation["progress"]
    checkpoints = evaluation.get("checkpoints")
    if not checkpoints:
        return None
    if evaluation["resolved"]:
        return 1.0
    return round(sum(c["reached_at_s"] is not None for c in checkpoints) / len(checkpoints), 4)
