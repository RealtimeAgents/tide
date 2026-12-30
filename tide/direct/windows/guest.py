"""A machine with Windows for somebody who plays past tide (../guest.py): a virtual one on this computer
(sandbox/virtual_machine.py), started from an image (image.py), on which nothing stays.

Commands reach it over SSH and run in bash, the one of Git for Windows. Its server is no service of
Windows but a program that the user's sign-in starts, so that a command is in the session of the desktop:
what it starts appears on the screen (disc/tide/first.ps1).
"""

from __future__ import annotations

import json
import shutil
import tempfile
import time
from contextlib import AbstractContextManager
from pathlib import Path
from threading import Thread
from typing import TYPE_CHECKING

from tide.direct.guest import GuestError
from tide.direct.recording import KEPT, FollowedFilm
from tide.direct.ssh import SshGuest
from tide.direct.windows.desktop import WindowsDesktop
from tide.sandbox import watch
from tide.sandbox.machine import this_computer
from tide.sandbox.virtual_machine import VirtualMachine
from tide.tasks.serve import Place, in_container

if TYPE_CHECKING:
    from tide.sandbox.apptainer import ImageSpec
    from tide.tasks.folder import Task

USER = "user"
PROCESSORS, MEMORY_GB = 6, 8
# Without the hv_ ones Windows would ask the clock and wake its processors in ways that are slow in a virtual
# machine. And without svm and vmx it cannot put a virtual machine of its own under itself, which it would, for its
# protection, and which takes much of the speed.
_PROCESSOR = (
    "host,svm=off,vmx=off,hv_relaxed,hv_vapic,hv_spinlocks=0x1fff,hv_vpindex,hv_runtime,hv_time,"
    "hv_synic,hv_stimer,hv_tlbflush,hv_ipi,hv_frequencies"
)
_IN_GUEST = Path(__file__).with_name("in_guest.py")


def windows_machine() -> VirtualMachine:
    """The computer that Windows runs on, switched off."""
    return VirtualMachine(
        "windows", memory=f"{MEMORY_GB}G", processors=PROCESSORS, processor=_PROCESSOR
    )


class WindowsGuest(SshGuest):
    folder = "/c/tide"
    product_folder = f"{folder}/product"
    python = f"{folder}/python/python.exe"
    # By its name Windows would ask at ::1 first, for two seconds each time, where Chrome does not listen.
    _itself = "127.0.0.1"
    # A file that a program has open may be closed to others here, such as a log of the product's.
    _tar_options = "--ignore-failed-read"

    def __init__(self):
        self._machine = windows_machine()
        self._lives_s: int | None = None
        self.name = f"windows-{self._machine.ssh_port}"
        self._folder = Path(tempfile.mkdtemp(prefix="tide-windows-", dir="/tmp"))
        self.ssh_config = self._folder / "ssh"

    # ---- its life ----------------------------------------------------------------------------
    def start(self, disk: Path, *, lives_s: int | None = None) -> None:
        """Start from ``disk``, which stays as it is, and return once the user's desktop is there. It ends by
        itself after ``lives_s`` seconds, and always with tide."""
        self._lives_s = lives_s
        self.boot(disk, lives_s=lives_s)
        self.settle()

    def settle(self) -> None:
        """Bring tide's own script, and return once the desktop is there and Windows is not busy any more."""
        self.put(_IN_GUEST, self._script)
        self.ask("ready", timeout=240)

    def boot(
        self,
        disk: Path,
        *,
        keeps: bool = False,
        lives_s: int | None = None,
        timeout: float = 240,
    ) -> None:
        """Switch it on, and return once it takes commands. With ``keeps`` what is done on it stays on the
        ``disk``."""
        self._machine.start(disk, keeps=keeps, lives_s=lives_s)
        self._lead_ssh_to("127.0.0.1", USER, f"Port {self._machine.ssh_port}")
        deadline = time.monotonic() + timeout
        while True:
            try:
                self.run("true", timeout=15)
                return
            except GuestError as error:
                self._machine.check()
                if time.monotonic() > deadline:
                    raise GuestError(f"{self.name} takes no commands: {error}") from None
            time.sleep(0.5)

    def screen_url(self) -> str:
        """Where the screen can be watched from this computer."""
        return f"vnc://127.0.0.1:{self._machine.vnc_port}"

    def picture(self, target: Path) -> None:
        """Keep what the screen shows now as ``target``, a PNG, also when it takes no commands."""
        self._machine.picture(target)

    def shut_down(self) -> None:
        self.run("shutdown -s -f -t 0")
        self._hang_up()
        self._machine.wait_until_off(180)
        self.delete()

    def delete(self) -> None:
        self._hang_up()
        self._machine.stop()
        shutil.rmtree(self._folder, ignore_errors=True)

    # ---- for an episode (../guest.py) --------------------------------------------------------
    @property
    def _script(self) -> str:
        return f"{self.folder}/{_IN_GUEST.name}"

    def ask(self, what: str, *about: dict | int, timeout: float = 60) -> bytes:
        """What in_guest.py prints when it is asked ``what``."""
        words = json.dumps(about).encode()
        return self.run(f"{self.python} {self._script} {what}", stdin=words, timeout=timeout).stdout

    def beside(self, image: ImageSpec) -> AbstractContextManager[Place]:
        """A place for a server that runs in ``image``: a container of its own on this computer."""
        return in_container(image, self, lives_s=self._lives_s)

    def system(self, task: Task) -> WindowsDesktop:
        return WindowsDesktop(self)

    def film(self) -> FollowedFilm:
        film = f"{self.folder}/film.mp4"
        command = (
            f"exec {self.folder}/bin/ffmpeg.exe -nostats -y -f gdigrab -draw_mouse 1 -framerate 12 "
            f"-i desktop {KEPT} {film}"
        )
        return FollowedFilm(self, command, film, clock_ahead_s=self.ahead_s())

    def presses(self) -> _Presses:
        return _Presses(self)

    def load(self) -> watch.Load:
        program = f"{self.folder}/watch.py"
        self.put(watch.__file__, program)
        inside = self.follow(f"exec {self.python} -I {program}")
        return watch.Load(watch.here(), watch.Watch(inside))

    def computer(self) -> str:
        return this_computer()


class _Presses:
    """As Windows gets them."""

    def __init__(self, guest: WindowsGuest):
        self.seen: list[tuple[float, str]] = []
        self._watch = guest.follow(f"exec {guest.python} {guest._script} presses")
        self._watch.stdout.readline()
        Thread(target=self._note, daemon=True).start()

    def _note(self) -> None:
        for line in self._watch.stdout:
            self.seen.append((time.monotonic(), line.decode().strip()))

    def end(self) -> dict:
        kinds = [kind for _, kind in self.seen]
        return {"clicks": kinds.count("click"), "keys": kinds.count("key")}

    def close(self) -> None:
        self._watch.terminate()
