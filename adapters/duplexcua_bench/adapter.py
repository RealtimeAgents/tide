"""DuplexCUA-Bench (arXiv 2612.32416), its Web part: tasks in fifteen self-hosted applications, in English and in
Mandarin, in which the user speaks up while the agent works. The items whose point can be put in words: 367 of 421.

Its items come from Hugging Face, by the benchmark's own command and under its terms, and not from here.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

import yaml
from kit import TaskFolder

SOURCES = ()
HERE = Path(__file__).parent
DATA = Path(os.environ.get("DUPLEXCUA_DATA", "~/.cache/duplexcua/data")).expanduser()
LEFT_OUT = {
    "ask",  # the agent answers aloud, and a language model judges the answer
    "background",  # somebody else is heard: in writing it would be the user's words
}
LIMIT_S = 180  # the original's, for an item that names none


def tasks() -> Iterator[TaskFolder]:
    items = {language: _items(language) for language in ("en", "zh")}
    for name, english in items["en"].items():
        if english["type"] in LEFT_OUT:
            continue
        say, chinese = _say(english), _say(items["zh"][name])
        yield TaskFolder(
            name=name.lower(),
            say=say,
            grade=HERE / "grade.py",
            desktop=_desktop(name, "en"),
            environment={
                "server.py": HERE / "server.py",
                "desktop.zh.yaml": yaml.safe_dump(_desktop(name, "zh"), sort_keys=False),
            },
            translations={"zh": {line["id"]: line["text"] for line in chinese}},
            origin={"id": name, "type": english["type"], "application": english["app"]},
        )


def _items(language: str) -> dict[str, dict]:
    file = DATA / f"tasks/web/{language}.jsonl"
    if not file.is_file():
        raise SystemExit(
            f"{file} is not there. docs/benchmarks/duplexcua_bench.md says how to get the items"
        )
    items = [json.loads(line) for line in file.read_text().splitlines() if line.strip()]
    return {item["item_id"]: item for item in items}


def _desktop(name: str, language: str) -> dict[str, Any]:
    # Only a machine on the network of the computer that has the applications reaches them.
    serve = {"command": ["uv", "run", "server.py", name, language], "begin": "/begin"}
    return {"system": "linux", "serve": serve}


def _say(item: Mapping[str, Any]) -> list[dict[str, Any]]:
    # Its last sentence is judged once, when the agent is done or its time is up, as every item is there.
    pieces = [piece for part in item["opening"] for piece in part.get("segments") or [part]]
    between = "" if item["language"] == "zh" else " "
    opening = _in_one_line(between.join(piece["text"] for piece in pieces))
    limit_s = item.get("timeout_s", LIMIT_S)
    last = {"id": "done", "text": opening, "limit_s": limit_s, "judged": "once"}
    if not item["events"]:
        return [last]
    (interjection,) = item["events"]
    first = {"id": "opening", "text": opening, "limit_s": limit_s}
    return [
        first,
        {**last, "text": _in_one_line(interjection["text"]), "when": "speaks", "cuts_in": True},
    ]


def _in_one_line(text: str) -> str:
    return " ".join(text.split())  # as instruction.md has a line for each sentence
