"""What macOS itself asks the user while a product works, such as whether it may control another application. A product
gets the permissions of its product.yaml before (image.py); for one that is not among them macOS opens a window, and what
the product was doing waits until somebody answers. Nobody sits there, so the user allows it from here, as they would.

permissions.js does that in the guest. It can press Allow and no more: seeing the screen and the accessibility are
switched on in System Settings, and what wants a password gets none. The result says what was asked and what became of it.
Whatever goes wrong with this itself, the episode goes on: at worst nobody answers.
"""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path
from threading import Thread
from typing import IO, TYPE_CHECKING

from tide.direct.guest import GuestError

if TYPE_CHECKING:
    from tide.direct.guest import Guest

_SCRIPT = Path(__file__).with_name("permissions.js")


@dataclass
class Asked:
    """A window of macOS that asks for something. Times are by time.monotonic()."""

    words: str
    at: float
    gone_at: float | None = None
    allowed: bool = False

    def note(self, first: float) -> str:
        """For the result; ``first`` is when the first sentence was said."""
        if self.allowed:
            became = f"The user allowed it at {round(self.gone_at - first, 1):g} s"
        elif self.gone_at is not None:
            became = f"Nobody answered; it was gone at {round(self.gone_at - first, 1):g} s"
        else:
            became = "Nobody answered"
        return f"{round(self.at - first, 1):g} s: macOS asked: {self.words} {became}"


@contextmanager
def allowed(guest: Guest, after_s: float) -> Iterator[list[Asked]]:
    """While the context is open the user of the ``guest`` allows what its macOS asks, ``after_s`` seconds after it
    did. What that was is in the list, as it comes."""
    script, asked, watch = f"{guest.folder}/{_SCRIPT.name}", [], None
    with suppress(GuestError):
        guest.put(_SCRIPT, script)
        watch = guest.follow(f"exec osascript -l JavaScript {script} {after_s:g}")
        Thread(target=_hear, args=(watch.stdout, asked), daemon=True).start()
    try:
        yield asked
    finally:
        if watch is not None:
            watch.terminate()


def _hear(lines: IO[bytes], asked: list[Asked]) -> None:
    for line in lines:
        now = time.monotonic()
        try:
            said = json.loads(line)
        except ValueError:
            continue
        if not isinstance(said, dict):
            continue
        if isinstance(words := said.get("asked"), str):
            asked.append(Asked(words, now))
        for one in reversed(asked):
            if one.words == said.get("gone"):
                one.gone_at, one.allowed = now, said.get("allowed") is True
                break
