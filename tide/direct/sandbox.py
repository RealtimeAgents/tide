"""tide's Linux sandbox as a machine for somebody who plays past tide (guest.py), and the image of a
product for it.

A sandbox runs on this computer, on a lane of its own (sandbox/lane.py), and nothing an episode does
outlives it. It reaches the internet and not this computer (sandbox/own_network.py), unless it is told to
share the computer's network. In it only the home, /tmp and /run can be written, and there is no root. A
product's image is the sandbox's with the product installed (product.def).
"""

from __future__ import annotations

import hashlib
import time
from contextlib import AbstractContextManager
from pathlib import Path
from threading import Thread
from types import SimpleNamespace
from typing import TYPE_CHECKING

from tide.direct.guest import Guest
from tide.direct.recording import KEPT, FollowedFilm
from tide.sandbox.apptainer import SANDBOX, ImageSpec
from tide.sandbox.lane import LANE_PORTS, take_lane
from tide.sandbox.linux_desktop import LinuxDesktop, OnThisComputer
from tide.sandbox.linux_machine import LinuxMachine
from tide.sandbox.machine import this_computer
from tide.sandbox.watch import Load, here
from tide.tasks.catalog import task_ports

if TYPE_CHECKING:
    from tide.direct.product import Product
    from tide.tasks.folder import Task

_FILM = "/tmp/film.mp4"
_FILMING = (
    "exec ffmpeg -nostats -y -f x11grab -draw_mouse 1 -framerate 12 -video_size 1920x1080 "
    f"-i $DISPLAY {KEPT} {_FILM}"
)
# The X server's own events, which come before any window's. An empty line says that they are read.
_WATCH = (
    "echo; stdbuf -oL xinput test-xi2 --root | "
    "grep --line-buffered -A 2 -E 'Raw(Button|Key)Press' | grep --line-buffered -E 'Press|detail'"
)
_WHEEL = (4, 5, 6, 7)  # a turn of it is a press of one of these buttons


def product_image(product: Product) -> ImageSpec:
    """The image of a ``product`` for Linux. It is made anew when what installs the product, or the
    sandbox beneath it, has changed (sandbox/apptainer.py build_image)."""
    # Two folders may have a product of one name.
    place = hashlib.sha256(str(product.folder).encode()).hexdigest()[:8]
    return ImageSpec(
        name=f"product-{product.card.name}-{place}",
        definition=Path(__file__).with_name("product.def"),
        context=product.folder,
        sources=(product.file("install.sh"),),
        base=SANDBOX,
    )


class Sandbox(OnThisComputer, Guest):
    folder = "/home/user/.tide"
    product_folder = f"{folder}/product"  # where product.def installs it, too
    python = "/usr/bin/python3"

    def __init__(self, image: ImageSpec, *, lives_s: int, own_network: bool = True):
        """Take a lane for it. ``lives_s`` seconds after its start it ends by itself, whatever has become
        of tide."""
        self._lives_s = lives_s
        self._machine = LinuxMachine(image, lives_s=lives_s, own_network=own_network)
        self._lane, self._lock = take_lane(task_ports=task_ports())
        self.name = f"the sandbox on lane {self._lane.number}"

    def start(self) -> None:
        self._machine.start(self._lane)
        self.run("mkdir -p /tmp/logs")  # /logs is a link there

    def delete(self) -> None:
        self._ended = 0  # an episode that was stopped ends with its next look
        self._machine.stop(self._lane)
        self._lock.close()

    shut_down = delete  # one that has stopped cannot be started again

    def _command(self, line: str) -> list[str]:
        return self._machine.command(["bash", "-c", line])

    def lent(self, port: int) -> AbstractContextManager[tuple[str, SimpleNamespace]]:
        if self._machine.network is not None:
            self._machine.network.lend(port)
        return super().lent(port)

    def system(self, task: Task) -> LinuxDesktop:
        desktop = LinuxDesktop(self, self._lane.port(LANE_PORTS["CHROME_PORT"]))
        desktop.set_up_chrome(task.network)
        return desktop

    def film(self) -> FollowedFilm:
        return FollowedFilm(self, _FILMING, _FILM)

    def presses(self) -> _Presses:
        return _Presses(self)

    def load(self) -> Load:
        return Load(here())

    def computer(self) -> str:
        return this_computer()


class _Presses:
    """As the X server gets them."""

    def __init__(self, guest: Sandbox):
        self.seen: list[tuple[float, str]] = []
        self._clicks = self._keys = 0
        self._watch = guest.follow(_WATCH)
        self._watch.stdout.readline()
        Thread(target=self._note, daemon=True).start()

    def _note(self) -> None:
        # EVENT type 15 (RawButtonPress), and then: detail: 1
        for event in self._watch.stdout:
            detail = int(next(self._watch.stdout).split()[1])
            kind = "key" if b"Key" in event else "wheel" if detail in _WHEEL else "click"
            self.seen.append((time.monotonic(), kind))
            self._keys += kind == "key"
            self._clicks += kind == "click"

    def end(self) -> dict:
        return {"clicks": self._clicks, "keys": self._keys}

    def close(self) -> None:
        self._watch.terminate()
