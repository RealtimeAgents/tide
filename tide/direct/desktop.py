"""The desktop of a task on a Mac: what tasks/stage.py asks of macOS, done in the guest."""

from __future__ import annotations

import json
import shlex
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from tide.tasks import stage
from tide.tasks.chrome import PORT
from tide.tasks.desktop import Running, Window

if TYPE_CHECKING:
    from tide.direct.mac_guest import MacGuest

HOME = "/Users/admin"  # the user's of every image
_SCRIPT = "/private/var/tide/desktop.js"


def _in_guest(text: str) -> str:
    """With the guest's home for ~/, also inside an argument such as --folder=~/x."""
    return text.replace("~/", f"{HOME}/")


class MacDesktop(stage.System):
    chrome_port = PORT
    page = Window(  # all there is between the menu bar and the Dock
        app="Google Chrome",
        name="page",
        at=(0, 30, 1920, 950),
        arguments=(
            f"--remote-debugging-port={PORT}",
            "--user-data-dir=~/Library/Application Support/Google/Chrome-tide",
            "--no-first-run",
            "--no-default-browser-check",
            "--autoplay-policy=no-user-gesture-required",  # as on Linux
        ),
    )

    def __init__(self, guest: MacGuest):
        self.machine = guest

    def prepare(self, script: Path) -> None:
        self.machine.run("osascript -", stdin=script.read_bytes(), timeout=120)

    def start(self, application: Running) -> None:
        arguments = shlex.join(_in_guest(argument) for argument in application.arguments)
        self.machine.run(
            f"open -g -a {shlex.quote(application.app)}"
            + (f" --args {arguments}" if arguments else "")
        )

    def open(self, windows: Sequence[Window]) -> tuple[list[int], list[dict]]:
        folder = Path(_SCRIPT).parent
        self.machine.run(f"sudo mkdir -p {folder}; sudo chown $USER {folder}")
        self.machine.put(Path(__file__).with_name("desktop.js"), _SCRIPT)
        back_first = [json.loads(_in_guest(w.model_dump_json())) for w in reversed(windows)]
        found = self._ask(open=back_first)
        return found["opened"][::-1], found["windows"]

    def windows(self) -> list[dict]:
        return self._ask()["windows"]

    def still_open(self, ids: list[int]) -> set[int]:
        # macOS may list a closed window for as long as its application runs. It is then on a Space,
        # as every window is but a tab behind another, and yet neither ordered in nor accessible.
        return {
            w["id"]
            for w in self._ask(states=ids)["states"]
            if w["ordered_in"] or w["accessible"] or not w["spaces"]
        }

    def _ask(self, **job: list) -> dict:
        """What desktop.js prints for the ``job``."""
        text = shlex.quote(json.dumps(job, ensure_ascii=False))
        timeout = 60 + 30 * len(job.get("open", ()))
        return json.loads(
            self.machine.run(f"osascript -l JavaScript {_SCRIPT} {text}", timeout=timeout).stdout
        )
