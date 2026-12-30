"""QuickGameBench (arXiv 2612.40075): 20 browser games at 24 frames a second, each over within a minute,
which people play well and models do not. All of them, in the benchmark's own player and with its own scoring."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

from kit import Git, TaskFolder

SOURCES = (
    Git(
        "https://github.com/gstar-2026-team-project/QuickGameBench",
        "54a3e19091bd539eba7ff1c1d21a612bc5a68b5a",
        ("games", "leaderboard/humans"),
    ),
)
HERE = Path(__file__).parent
ARROWS = ["arrowleft", "arrowright", "arrowup", "arrowdown"]
WASD = ["w", "a", "s", "d"]
# The keys each game acts on, read from its step(); the other games take the mouse alone.
KEYS = {
    "balloon-guard": ["arrowup", "arrowdown", "space"],
    "beam-up": [*ARROWS, *WASD, "space"],
    "butter-pan": ARROWS,
    "clear-two": ["arrowleft", "arrowright", "arrowdown", "space"],
    "juggle-desk": ["arrowleft", "arrowright", "a", "d"],
    "ledge-hop": ["arrowleft", "arrowright", "arrowup", "space"],
    "paddle-bounce": ARROWS,
    "prism-vault": [*ARROWS, "space"],
    "sinking-floor": [*ARROWS, *WASD],
    "star-corridor": [*ARROWS, "space"],
    "summit-rush": ["arrowleft", "arrowright", "arrowup"],
}
# The first two sentences of its Harbor tasks' instruction; the brief, which a person reads too, follows.
TEXT = (
    "Play the game {title}. The game runs at 24 frames per second whether or not you act.\n{brief}"
)
# No game lasts longer than 60 s, and each ends by itself; the rest is for a computer that is slow.
LIMIT_S = 65
PLAYER = ("result.js", "player.js", "player.css", "username.js", "site-bar.js", "site-bar.css")


def tasks(bench: Path) -> Iterator[TaskFolder]:
    games = bench / "games"
    people = json.loads((bench / "leaderboard/humans/rows.json").read_text())["average"]["games"]
    for name in json.loads((games / "index.json").read_text())["games"]:
        game = json.loads((games / name / "game.json").read_text())
        # What its Harbor task has of the game: not its tests, nor the script that solves it.
        files = [
            file
            for file in (games / name).rglob("*")
            if file.is_file()
            and "oracle" not in file.parts
            and not file.name.startswith("test_")
            and file.suffix != ".md"
            and file.name != "thumbnail.webp"
        ]
        # The seed everybody plays; its Harbor tasks take 0 for a game that names none.
        seed = game.get("seed", 0)
        yield TaskFolder(
            name=name,
            say=[
                {
                    "id": "goal_reached",
                    "text": TEXT.format(title=game["title"], brief=game["brief"]),
                    "limit_s": LIMIT_S,
                }
            ],
            grade=HERE / "grade.py",
            desktop={
                "serve": {
                    "command": [
                        "python3",
                        "held_page.py",
                        "site",
                        f"play.html?{name}/index.html?log=off&seed={seed}",
                    ],
                    "begin": "/begin",
                }
            },
            environment={
                "held_page.py": HERE.parent / "held_page.py",
                "site/play.html": HERE / "play.html",
                **{f"site/games/{file}": games / file for file in PLAYER},
                **{f"site/games/{file.relative_to(games)}": file for file in files},
            },
            # A solver of the original gets the pixels and nothing else.
            tide={
                "keys": KEYS.get(name, []),
                "key_down_up": name in KEYS,
                "observations": ["screenshot"],
            },
            origin={"id": name, "seed": seed, "people_performance": people[name]["performance"]},
        )
