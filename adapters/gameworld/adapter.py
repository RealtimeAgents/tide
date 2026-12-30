"""GameWorld (arXiv 2604.07429, ECCV 2026): 34 browser games with five tasks each, judged by the state that
the game itself gives. Here a game runs on while the agent thinks, as in the paper's GameWorld-RT."""

from __future__ import annotations

import ast
import json
from collections.abc import Iterator
from pathlib import Path

import yaml
from kit import Git, TaskFolder

SOURCES = (
    Git(
        "https://github.com/gameworld-project/GameWorld", "6a9038309d495dddf040a6a3909067e543dccc6f"
    ),
    Git(
        "https://github.com/gameworld-project/GameWorld-Games",
        "e5ddb16df85b91a1d17bb0577621cc7c5e65d738",
    ),
)
HERE = Path(__file__).parent
# GameWorld counts 100 steps. In GameWorld-RT the fastest agent of the paper took 2.4 s for one (its table of
# real-time results), so this is what it had. It is also more than 100 of the longest actions, 2 s each.
LIMIT_S = 240
# Games in which nothing moves, comes or runs out until the player acts: no test of real time.
WAITING = {"01_2048", "03_astray", "19_minesweeper", "32_wordle"}
# Tasks that are solved when nobody touches a key: they measure nothing. Cubefield 1 was so within six seconds;
# the others in a run of 240 of the game's seconds at four times its speed, Hextris in Node with its own scripts
# and no screen: its blocks land by themselves, it starts anew after each end, and the best of all counts.
FOR_NOTHING = {
    "cubefield-1",
    "cubefield-2",
    "cubefield-3",
    "cubefield-4",
    "cubefield-5",
    "edge-surf-1",
    "hextris-1",
    "hextris-2",
    "hextris-3",
    "hextris-4",
    "hextris-5",
}
# In tide's Linux sandbox it stops with an error in its own script a few metres after the start: "Cannot read properties
# of null (reading 'set_geometry')".
STOPS = {"26_run-3"}
# What play.html calls, from env/game_state_tracker.py.
HOOKS = (
    "GET_GAME_STATE_SCRIPT",
    "INIT_GAME_API_SCRIPT",
    "RESET_GAME_API_SCRIPT",
    "PAUSE_GAME_SCRIPT",
    "RESUME_GAME_SCRIPT",
)


def tasks(framework: Path, library: Path) -> Iterator[TaskFolder]:
    env, texts = framework / "env", _texts(framework / "env/game_state_tracker.py")
    clock = (env / "browser_scripts/dynamic_speed_control.js").read_text()
    before = [
        texts["PRESERVE_WEBGL_DRAWING_BUFFER_SCRIPT"],
        clock.replace("__INITIAL_SPEED_MULTIPLIER__", "1"),
        (env / "browser_scripts/deterministic_random.js").read_text(),
    ]
    keyboard_and_mouse = (HERE / "input.js").read_text()
    for file in sorted((framework / "catalog/tasks").glob("*/*.yaml")):
        game_id = file.parent.name
        game = yaml.safe_load((framework / f"catalog/games/{game_id}.yaml").read_text())
        task = yaml.safe_load(file.read_text())
        if len(game["game_roles"]) > 1:  # each of them is an agent of its own, and tide has one
            continue
        [role] = game["game_roles"]
        controls = role["computer_use_controls"]
        legal = json.dumps([controls["allowed_keys"], controls.get("allow_clicks", True)])
        name = f"{game_id[3:]}-{int(file.stem[-2:])}"
        page = "index.html" + (task.get("game_url_suffix") or "")
        yield TaskFolder(
            name=name,
            say=[{"id": "done", "text": _words(game, role, task), "limit_s": LIMIT_S}],
            grade=HERE / "grade.py",
            desktop={
                "serve": {"command": ["python3", "game_page.py", "game", page], "begin": "/begin"}
            },
            environment={
                "game": library / "benchmark" / game_id,
                "game_page.py": HERE / "game_page.py",
                "held_page.py": HERE.parent / "held_page.py",
                "play.html": HERE / "play.html",
                "hooks.json": json.dumps({name: texts[name] for name in HOOKS}),
                "before_the_game.js": "\n".join([*before, f"{keyboard_and_mouse}(...{legal})"]),
            },
            tests={
                "task_evaluator.py": env / "task_evaluator.py",
                "evaluator_config.json": json.dumps(task["evaluator_config"], indent=2),
            },
            tide={"keys": controls["allowed_keys"]},
            origin={"id": f"{game_id}+{file.stem}", "waits": game_id in WAITING},
            default=game_id not in WAITING | STOPS and name not in FOR_NOTHING,
        )


def _texts(file: Path) -> dict[str, str]:
    """The strings that a Python file gives names to, read and not run."""
    return {
        node.targets[0].id: node.value.value
        for node in ast.parse(file.read_text()).body
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant)
    }


def _words(game: dict, role: dict, task: dict) -> str:
    """What GameWorld tells a computer-use agent, in the order of its prompt (agents/templates), but for
    what is about the model alone: the first lines and the form of its answers."""
    prompt = role["prompt"]
    parts = {
        "Game Rules": game["game_rules"],
        "Role and Controls": f"{prompt['role_section']}\n{prompt['computer_use_controls_section']}",
        "Task Instruction": task["task_prompt"],
    }
    return "\n\n".join(f"# {name}\n{text.strip()}" for name, text in parts.items())
