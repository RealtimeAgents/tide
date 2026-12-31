"""SkyBench's job application. The task seed selects a fictional CV."""

import json
from collections.abc import Iterator
from pathlib import Path

from kit import Git, TaskFolder

HERE = Path(__file__).parent
SOURCES = (
    Git(
        "https://github.com/0xtigerclaw/skybench",
        "7a7fe8e0c8b908325cc69e6120ad7b6ca784bb0e",
        paths=("challenges/job-application",),
    ),
)


def tasks(bench: Path) -> Iterator[TaskFolder]:
    challenge = bench / "challenges/job-application"
    info = json.loads((challenge / "challenge.json").read_text())
    yield TaskFolder(
        name=challenge.name,
        say=[{"id": "correct", "text": info["prompt"], "limit_s": info["limit_seconds"]}],
        grade=HERE / "grade.py",
        desktop={"serve": {"command": ["python3", "server.py"], "begin": "/begin"}},
        environment={
            "server.py": HERE / "server.py",
            "held_page.py": HERE.parent / "held_page.py",
            "skybench.py": bench / "skybench.py",
            "bench.js": bench / "bench.js",
            "LICENSE": bench / "LICENSE",
            "rules.py": challenge / "rules.py",
            "page.html": challenge / "page.html",
            "challenge.json": challenge / "challenge.json",
        },
        tests={"plays.py": HERE / "plays.py"},
        tide={"observations": ["screenshot"], "reload_starts_over": False},
        origin={"id": challenge.name, "commit": SOURCES[0].commit},
    )
