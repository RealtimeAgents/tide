"""The desktop of a task on Windows: what tasks/stage.py asks of it, done in the guest."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from tide.tasks import stage
from tide.tasks.chrome import PORT
from tide.tasks.desktop import Running, Window

if TYPE_CHECKING:
    from tide.direct.windows.guest import WindowsGuest

HOME = "C:/Users/user"
# With these Chrome can be read. The image's entries for Chrome have them, too (image.py), so that it can
# also be read when somebody has closed it and started it again. Another one here wants that image made anew.
CHROME_SWITCHES = (
    f"--remote-debugging-port={PORT}",
    f"--user-data-dir={HOME}/AppData/Local/Google/Chrome-tide",
    "--no-first-run",
    "--no-default-browser-check",
)


def _in_guest(*about: Running | Window) -> list[dict]:
    """With the guest's home for ~/, also inside an argument such as --folder=~/x."""
    return [json.loads(one.model_dump_json().replace("~/", f"{HOME}/")) for one in about]


class WindowsDesktop(stage.System):
    chrome_port = PORT
    page = Window(  # all there is above the taskbar
        app="Google Chrome",
        name="page",
        at=(0, 0, 1920, 1032),
        # The last as on Linux and on a Mac.
        arguments=(*CHROME_SWITCHES, "--autoplay-policy=no-user-gesture-required"),
    )

    def __init__(self, guest: WindowsGuest):
        self.machine = guest

    def prepare(self, script: Path) -> None:
        self.machine.run("bash -es", stdin=script.read_bytes(), timeout=120)

    def start(self, application: Running) -> None:
        self.machine.ask("start", *_in_guest(application))

    def open(self, windows: Sequence[Window]) -> tuple[list[int], list[dict]]:
        back_first = _in_guest(*reversed(windows))
        opened = self.machine.ask("open", *back_first, timeout=60 + 30 * len(back_first))
        return json.loads(opened)[::-1], self.windows()

    def windows(self) -> list[dict]:
        return json.loads(self.machine.ask("windows"))

    def still_open(self, ids: list[int]) -> set[int]:
        return set(json.loads(self.machine.ask("still-open", *ids)))
