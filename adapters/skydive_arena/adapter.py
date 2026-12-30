"""Skydive-Arena, the benchmark of MiniSkydive (arXiv 2612.35593): thirteen games in the browser that do not
wait, each a ladder of five levels, scored from 0 to 1000 by its own page."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import yaml
from kit import Git, TaskFolder

SOURCES = (
    Git(
        "https://github.com/MiG-NJU/MiniSkydive",
        "6b1879aba6bfd1e5c805eb148313190ae6629417",
        paths=("skydive-arena",),
    ),
)
HERE = Path(__file__).parent


@dataclass(frozen=True)
class Game:
    # The longest its page lets it last: every level to its own limit, the four seconds between two levels,
    # and some for the page to load. The test is over before that, and the episode with it.
    limit_s: int
    # What it is played with beside the mouse; None for any key.
    keys: tuple[str, ...] | None = ()
    # Whether something that counts is only said or played, and nowhere to be seen.
    sound: bool = False
    files: tuple[str, ...] = ()  # what its page loads beside the files of every game
    holds: bool = False  # whether keys are held down in it


VOICES = ("voice",)
GAMES = {
    "cups": Game(300, tuple("1234567")),
    "penguin": Game(480, ("z", "e")),
    "that": Game(460, sound=True, files=VOICES),
    "chorus": Game(270, ("space",), sound=True, files=VOICES),
    "foley": Game(240, tuple("12345")),
    "stop": Game(180, ("enter", "space"), sound=True, files=VOICES),
    "studio": Game(480, files=VOICES),
    "courier": Game(420, sound=True, files=VOICES),
    "festival": Game(750, files=VOICES),
    "duet": Game(200, tuple("asdfghjkl;wetyuop")),
    "desk": Game(560, None, sound=True, files=(*VOICES, "desk/sheet.js")),
    "mask": Game(260, sound=True, files=VOICES),
    "robot": Game(
        900,
        ("arrowleft", "arrowright", "arrowup", "arrowdown", *"wsqe", "space", "shift"),
        sound=True,
        files=(*VOICES, "robot"),
        holds=True,
    ),
}


def tasks(repository: Path) -> Iterator[TaskFolder]:
    arena = repository / "skydive-arena"
    script = (arena / "arena.js").read_text("utf-8")
    cups = (arena / "cups.html").read_text("utf-8")
    codes = dict(re.findall(r"\['(\w+)','([A-E]\d)',t\(", script))
    for name, game in GAMES.items():
        if name == "cups":
            page, said, site = "cups.html?lang={}&role=agent", _cups_words(cups), ["cups.html"]
        else:
            page, said = f"index.html?lang={{}}#{name}", _words(script, name)
            site = ["index.html", "arena.css", "symbols.css", "prep.css", "desk/desk.css"]
            site += ["art.js", "arena.js", "assets/logo.png", "games", *game.files]
        desktops = {
            language: {
                "serve": {
                    "command": ["python3", "held_page.py", "site", page.format(language)],
                    "begin": "/begin",
                }
            }
            for language in said
        }
        tide = {"observations": ["screenshot"]}
        if game.keys is not None:
            tide["keys"] = list(game.keys)
        if game.holds:
            tide["key_down_up"] = True
        plays = HERE / "plays" / f"{name}.py"
        yield TaskFolder(
            name=f"skydive-{name}",
            say=[{"id": "passed", "text": said["en"], "limit_s": game.limit_s}],
            translations={"zh": {"passed": said["zh"]}},
            grade=HERE / "grade.py",
            desktop=desktops["en"],
            environment={
                "desktop.zh.yaml": yaml.safe_dump(desktops["zh"], sort_keys=False),
                "held_page.py": HERE.parent / "held_page.py",
                "prelude.js": HERE / ("cups.js" if name == "cups" else "arena.js"),
                **{f"site/{file}": arena / file for file in site},
            },
            tests={"plays.py": plays, "world.py": plays.with_name("world.py")}
            if plays.exists()
            else {},
            tide=tide,
            sound=game.sound,
            origin={"id": codes[name], "sound": game.sound},
        )


# Where a text of the page stands in both languages: t('Chinese','English').
_PAIR = r"t\('([^']*)','([^']*)'\)"
LANGUAGES = {"zh": 0, "en": 1}


def _words(script: str, name: str) -> dict[str, str]:
    """What the page has for an agent to be told: its agentText, as it stands in arena.js, the ``script``."""
    pairs = re.findall(_PAIR, script)
    title = re.search(rf"\['{name}','..',{_PAIR}\]", script).groups()
    # The steps of instructions(), from the game's name to the next one's.
    steps = re.search(rf"\n  {name}:(.*?)(\n  \w+:|\n }}\[id\])", script, re.DOTALL)[1]
    if advanced := f"'{name}'" in re.search(r"const variants=\[(.*?)\]", script)[1]:
        steps = steps.partition("]:[")[0]
    ways = [(line, re.findall(_PAIR, line)) for line in steps.splitlines()]
    # plus?t(..):t(..) has the advanced words first, practice?t(..):t(..) those of a whole ladder last.
    steps = [texts[0] if "plus?" in line else texts[-1] for line, texts in ways if texts]
    said = {}
    for language, at in LANGUAGES.items():

        def text(english: str, at: int = at) -> str:
            return next(pair[at] for pair in pairs if pair[1].startswith(english))

        plan = (text("Advanced · ") if advanced else "") + text("Continuous · ") + "L1–5"
        said[language] = _in_paragraphs(
            text("Play “") + title[at] + text("” in the current") + plan + text("."),
            text("Click Start once."),
            [step[at] for step in steps],
            text("One round per level."),
            text("Stop at the final results."),
        )
    return said


def _cups_words(page: str) -> dict[str, str]:
    """The same of cups.html, a page of its own: its agentPromptText."""
    steps = re.search(r"const steps=(.*?)\];", page, re.DOTALL)[1].split("]:[")
    said = {}
    for language, at in LANGUAGES.items():
        texts = page[page.index(f"\n  {language}: {{") :]
        ladder = re.search(r"promptModes: { ladder: '(.*?)'", texts)[1]
        said[language] = _in_paragraphs(
            re.search(r"promptHead: m => `(.*?)`", texts)[1].replace("${m}", ladder),
            re.search(r"const start=.*?'(点击.*?)':'(Click.*?)'", page)[at + 1],
            # two?'..':'..' has the words for a single pearl, as in all ten rounds, last.
            [
                re.findall(r"'(.*?)'", line)[-1]
                for line in steps[at].splitlines()[1:]
                if line.strip()
            ],
        )
    return said


def _in_paragraphs(play: str, start: str, steps: list[str], *more: str) -> str:
    """As the page puts them together, but that nobody has to press Start: prelude.js does."""
    for press, itself in (
        ("Click Start once.", "It starts by itself."),
        ("点击开始按钮一次。", "它会自动开始。"),
        ("点击“开始”一次。", "它会自动开始。"),
    ):
        start = start.replace(press, itself)
    return "\n\n".join([play, start, *(f"{n}. {step}" for n, step in enumerate(steps, 1)), *more])
