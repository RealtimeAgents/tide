"""A leaderboard, which the benchmark that keeps it registers with tide in its task catalog (tasks/catalog.py
TaskCatalog.leaderboard), for its maintainers' official report (harbor/report.py official_suite). tide keeps
none of its own: without a registered one that report refuses.
"""

from __future__ import annotations

from dataclasses import dataclass

from tide.tasks import catalog


@dataclass(frozen=True)
class Leaderboard:
    name: str
    # The suite the maintainers run themselves, whose official report withholds its tasks.
    private_suite: str


def private_leaderboard(suite_id: str) -> Leaderboard | None:
    """The registered leaderboard whose maintainers run suite ``suite_id`` themselves."""
    registered = (entry.leaderboard for entry in catalog.catalogs() if entry.leaderboard)
    return next((board for board in registered if board.private_suite == suite_id), None)
