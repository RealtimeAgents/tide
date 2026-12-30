"""What ``config.json`` of tide's public repository says, so that it can change without a new tide:

    register_url   where finished episodes are registered (register.py)
    upload_url     where packages are handed in (upload.py)
    benches        the names, without a version, of the benches of our leaderboard: the only ones of which either is done

The server that takes the packages reads the same list."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import requests

CONFIG = "https://raw.githubusercontent.com/RealtimeAgents/tide/main/config.json"
_SAFE = "https://"
_ANSWER_S = 3  # not waited for longer


@dataclass(frozen=True)
class Published:
    register_url: str | None = None
    upload_url: str | None = None
    benches: tuple[str, ...] = ()

    def has(self, bench: str | None) -> bool:
        """Whether ``bench``, a name with or without ``@VERSION``, is one of our leaderboard."""
        return (bench or "").partition("@")[0] in self.benches


def read() -> Published:
    """What it says now, or when it was read last if it is out of reach. What is not there, or wrong, is as in
    ``Published()``."""
    last = Path.home() / ".cache/tide/config.json"
    try:
        answer = requests.get(CONFIG, timeout=_ANSWER_S)
        answer.raise_for_status()
        said = answer.text
        last.parent.mkdir(parents=True, exist_ok=True)
        last.write_text(said)
    except requests.RequestException:
        said = last.read_text() if last.is_file() else ""
    try:
        config = json.loads(said)
    except ValueError:
        return Published()
    if not isinstance(config, dict):
        return Published()
    urls = {
        name: url.rstrip("/")
        for name in ("register_url", "upload_url")
        if isinstance(url := config.get(name), str) and url.startswith(_SAFE)
    }
    benches = config.get("benches")
    names = [name for name in benches if isinstance(name, str)] if isinstance(benches, list) else []
    return Published(**urls, benches=tuple(names))
