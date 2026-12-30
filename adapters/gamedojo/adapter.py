"""GameDojo (arXiv 2611.30771): boss fights in 20 well-known games, made anew as web pages. The 114 fights of
the 19 games that need no server of their own, each at the tiers easy and normal."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from pathlib import Path

from kit import Git, TaskFolder

# The authors' whole package: the pages, and the code that is on GitHub as well. The recordings came later.
SOURCES = (
    Git(
        "https://huggingface.co/datasets/THUSI-Lab/GameDojo",
        "f6e5d7408cd9352fcf8bd43afc2a638b58212e16",
    ),
)
HERE = Path(__file__).parent
TIERS = ("easy", "normal")
# Without a graphics card its page draws 8 pictures a second, and the race is another one.
SLOW = "nfsmw_remake"
START_S = 5  # for the page to load; then the game's own clock ends the fight
# How far to drag for 10 degrees, from what each game's source turns for one count of the mouse.
PIXELS = {
    "doom_remake": 70,
    "genshin_remake": 70,
    "hexen2_remake": 152,
    "mario64_remake": 39,
    "quake2_remake": 152,
    "sekiro_remake": 58,
    "tombraider_remake": 100,
    "zelda_oot_remake": 50,
}
# For `tide check`: doing nothing, and doing anything, must not win. No actions planned ahead win such a fight.
PLAYS = "SEEDS = (42,)\nPLAYS = {}\n"
BUTTONS = {"LMB": "Left mouse button", "RMB": "Right mouse button"}
# Of the original's own steps of 200 ms, which are not there on a page that runs by itself.
STEPS = re.compile(r"\bpackets?\b|sub-steps?\b")
OF_THEIR_INTERFACE = {
    "In the action options, a sub-step is one of six slices of a 200 ms packet; jump, parry and dash only count "
    "on a new press, which is why options differ in press timing": "Jump, parry and dash only count on a new press",
    "A compact packet of 200 ms has 6 sub-steps; punching on a sub-step where the stick is released gives": (
        "Punching while no direction is pressed gives"
    ),
    "Which logic frame of a 200 ms packet an action lands on matters; the shield": "The shield",
    "LMB": "the left mouse button",
    "about ten packets": "about two seconds",
    " (double-click the screen to lock it)": "",
    ". The compact actions offer only Q/E/R": "",
}


def tasks(package: Path) -> Iterator[TaskFolder]:
    prompts = package / "environments/games/prototype/bossbench_llm/prompts/games"
    for file in sorted(prompts.glob("*.json")):
        data = _english(json.loads(file.read_text("utf-8")))
        if data["game"] == "minecraft":  # its page needs a Python server that draws with OpenGL
            continue
        for scene in data["scenes"]:
            for tier in TIERS:
                yield _task(package / "environments/games/web", data, scene, tier)


def _task(web: Path, data: dict, scene: dict, tier: str) -> TaskFolder:
    game, fight, folder = data["game"], scene["case_id"], f"games/{data['game']}"
    page, manifest = web / folder / "index.html", web / folder / "manifest.json"
    # A game without a manifest has the engine's MAX_SECONDS, in engine/core.js.
    seconds = json.loads(manifest.read_text())["max_seconds"] if manifest.exists() else 300
    # What the games share: their page names it as ../_native/shell.js or ../../engine/core.js.
    shared = ("engine", "games/_native", "games/_boss3d")
    parts = [part for part in shared if f"/{Path(part).name}/" in page.read_text("utf-8")]
    chosen = json.dumps({"id": fight, "tier": tier, "mouse": data["mouse"]["kind"]})
    name = f"{game.removesuffix('_remake')}-{fight.split('/')[1]}-{tier}"
    return TaskFolder(
        name=name.replace("_", "-"),
        say=[{"id": "won", "text": _words(data, scene), "limit_s": seconds + START_S}],
        grade=HERE / "grade.py",
        desktop={
            "serve": {
                "command": ["python3", "held_page.py", "site", f"{folder}/index.html"],
                "begin": "/begin",
            }
        },
        environment={
            "held_page.py": HERE.parent / "held_page.py",
            "prelude.js": f"const FIGHT = {chosen};\n{(HERE / 'fight.js').read_text()}",
            **{f"site/{part}": web / part for part in (folder, *parts)},
        },
        tests={"plays.py": PLAYS},
        tide={
            "keys": [key["key"].lower() for key in data["keys"] if key["key"] not in BUTTONS],
            "key_down_up": True,
        },
        default=game != SLOW,
        origin={"id": fight, "tier": tier},
    )


def _english(data):
    """The prompt's data with each {"en": words} as its words alone."""
    if isinstance(data, list):
        return [_english(one) for one in data]
    if isinstance(data, dict):
        return data["en"] if data.keys() == {"en"} else {k: _english(v) for k, v in data.items()}
    return data


def _words(data: dict, scene: dict) -> str:
    """What a player has to know, from the original's own files, which are fetched: the game, its keys, the boss and its
    moves. The mouse is as it is on the page."""
    who = (
        f'Play "{data["title"]}" with keyboard and mouse, on the page that fills the screen, and win the fight. '
        "The game does not wait for you."
    )
    lines = [
        who,
        "",
        "Game",
        _sentence(data["view"]),
        _sentence(data["goal"]),
        "Controls (only these keys do anything in this game)",
        *(f"- {BUTTONS.get(key['key'], key['key'])}: {key['en']}" for key in data["keys"]),
        _mouse(data),
        "Mechanics",
        *(f"- {_sentence(note)}" for note in map(_here, data["notes"]) if not STEPS.search(note)),
        "",
        f"Boss: {scene['boss']}",
        _sentence(scene["summary"]),
        "Moves:",
    ]
    for number, move in enumerate(scene["moves"], 1):
        only = f" [{move['only']}]" if move.get("only") else ""
        does = " ".join(_sentence(move[part]) for part in ("tell", "effect") if move.get(part))
        lines.append(f"{number}. {move['name']}{only}: {does}")
    if phases := scene.get("phases"):
        lines += ["Phases:", *(f"- {_sentence(phase)}" for phase in phases)]
    lines += ["", "Health bars and other status are shown on the screen; read them yourself."]
    return "\n".join(lines)


def _mouse(data: dict) -> str:
    kind, more = data["mouse"]["kind"], _sentence(_here(data["mouse"]["en"]))
    if kind == "none":
        return "- Mouse: not used in this game."
    if kind == "pointer" and data["game"] == "terraria_remake":
        return f"- Mouse: the crosshair follows the pointer. {more}"
    if kind == "pointer":
        return f"- Mouse: hold a button and drag to move the crosshair as far. {more}"
    return (
        f"- Mouse: hold a button and drag over the picture to turn the view; {PIXELS[data['game']]} pixels "
        f"are about 10°. X is to the right, Y down. {more}"
    )


def _here(text: str) -> str:
    for theirs, ours in OF_THEIR_INTERFACE.items():
        text = text.replace(theirs, ours)
    return text


def _sentence(text: str) -> str:
    text = text.strip()
    return text if re.search(r'([.!?;:"]|[.!?]\))$', text) else f"{text}."
