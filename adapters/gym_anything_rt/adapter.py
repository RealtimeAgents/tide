"""Gym-Anything-RT (arXiv 2610.37567): 100 small games in a web page that go on while the player thinks. Its
own server makes each challenge and grades each submission; it runs in an image, behind server.py."""

from __future__ import annotations

import ast
import json
from collections.abc import Iterator
from pathlib import Path

from kit import Git, TaskFolder

SOURCES = (
    Git(
        "https://github.com/gym-anything/gym-anything-rt",
        "4671a9615d3f0cd9ec0346ce26420e47c2f9ee78",
        paths=("benchmarks/gym_anything_rt", "src/gym_anything_rt"),
    ),
)
HERE = Path(__file__).parent
# Of its five difficulties and two ways to act. The paper's results are those of 5 and "full"; "simplified"
# has buttons in place of dragging and holding.
DIFFICULTIES = (1, 5)
INTERACTION = "full"
# The seconds of a task. None: the play time that the benchmark has for each game, 60 to 600. The paper's
# runs switched that off and ended after 100 steps instead, and those of a finished product after 600.
LIMIT_S = None
# What every game needs of the benchmark, beside its own files in the three folders of GAMES_FILES.
SHARED = (
    "shared_runtime/app/index.html",
    "shared_runtime/app/app.js",
    "shared_runtime/app/styles.css",
    "shared_runtime/app/time_controller.js",
    "shared_runtime/app/vendor",
    "shared_runtime/server/minigame_server.py",
    "shared_runtime/server/grillmaster_witness.py",
    "shared_runtime/server/slot_reel_witness.py",
    "shared_runtime/server/task_clock.py",
    "shared_runtime/server/legacy_browser_grader.py",
    "shared_runtime/verifier_helpers.py",
    "shared_scripts/setup_task.py",
    "shared_scripts/export_result.sh",
)
GAMES_FILES = (
    "shared_runtime/app/mechanics",
    "shared_runtime/server/incubator_graders",
    "shared_scripts/incubator_generators",
)


def tasks(repository: Path) -> Iterator[TaskFolder]:
    bench = repository / "benchmarks/gym_anything_rt"
    told = _told_to_every_agent(repository / "src/gym_anything_rt/evaluate.py")
    play_times = json.loads((bench / "real_time.json").read_text())["environments"]
    for pair in json.loads((bench / "pairs.json").read_text())["pairs"]:
        environment = pair["real_time_environment"]
        game = environment.removesuffix("_env")
        script = bench / f"shared_runtime/app/mechanics/{game}.js"
        # Played across tabs that it opens; tide lets a connected agent use the task's page and no other.
        if script.exists() and "window.open(" in script.read_text():
            continue
        for difficulty in DIFFICULTIES:
            configuration = f"{game}_d{difficulty}_{INTERACTION}_seed_0001"
            folder = f"environments/{environment}/tasks/{configuration}"
            task = json.loads((bench / folder / "task.json").read_text())
            files = [*_files_of(bench, task["metadata"]["mechanic_id"]), folder]
            files.append(f"environments/{environment}/controls.json")  # some make challenges by it
            yield TaskFolder(
                name=f"{game}-d{difficulty}".replace("_", "-"),
                say=[
                    {
                        "id": "passed",
                        "text": " ".join((task["natural_language"], *told)),
                        "limit_s": LIMIT_S or play_times[game]["play_time_seconds"],
                    }
                ],
                grade=HERE / "grade.py",
                desktop={
                    "serve": {
                        "image": "game.def",
                        "command": ["python3", "server.py"],
                        "begin": "/begin",
                    }
                },
                environment={
                    "game.def": HERE / "game.def",
                    "server.py": HERE / "server.py",
                    **{f"game/{name}": bench / name for name in (*SHARED, *files)},
                },
                tests={"plays.py": HERE / "plays.py"},
                # As its agents have them: pixels alone, and keys that can be held.
                tide={"observations": ["screenshot"], "key_down_up": True},
                origin={"id": configuration, "name": pair["name"], "difficulty": difficulty},
            )


def _told_to_every_agent(evaluate: Path) -> list[str]:
    """What the benchmark tells an agent after the words of the task: that it may use the page alone, and
    that only what is submitted counts (_task_description in its evaluate.py)."""
    said = {
        node.targets[0].id: ast.literal_eval(node.value)
        for node in ast.walk(ast.parse(evaluate.read_text()))
        if isinstance(node, ast.Assign)
        and getattr(node.targets[0], "id", None) in ("VISIBLE_UI_ONLY_RULE", "submit_rule")
    }
    return [said["VISIBLE_UI_ONLY_RULE"], said["submit_rule"]]


def _files_of(bench: Path, mechanic: str) -> list[str]:
    """The files of one game: those with its name, and those that these name."""
    there = [file for folder in GAMES_FILES for file in (bench / folder).iterdir()]
    ours = [file for file in there if file.stem == mechanic]
    text = "".join(file.read_text() for file in ours)
    ours += [file for file in there if file.name in text and file not in ours]
    return [str(file.relative_to(bench)) for file in ours]
