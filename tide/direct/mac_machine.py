"""The macOS machine: a guest on a Mac (mac_guest.py) for an agent that plays a task folder through tide.

Its desktop, its film and its grade's questions are those that a product has. For the agent a small server
runs in it, mac_server.py, which takes the pictures and has the mouse and the keyboard. An agent on a Mac
has the whole desktop to use, as a product has, and the picture alone to see. Only real time: nothing
stops macOS or slows it down.
"""

from __future__ import annotations

import hashlib
import logging
import os
import shlex
import shutil
import socket
import subprocess
from collections.abc import Sequence
from contextlib import AbstractContextManager, ExitStack
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING

import requests

from tide.clock import SystemClock
from tide.direct.guest import GuestError
from tide.direct.harbor import longest_life_s
from tide.direct.image import IMAGE, ensure_linux_images, identity, images
from tide.direct.mac import mac_at
from tide.direct.mac_guest import MacGuest, built_on_mac, computer_of
from tide.direct.mac_server import KEYS, PORT
from tide.direct.recording import Recording
from tide.entity import actions
from tide.entity.actions import Action, ActionType
from tide.entity.config import GUEST_REQUEST_S
from tide.evaluation.records.run_records import RECORDING_TIMING, write_json
from tide.sandbox.budget import bounded
from tide.sandbox.desktop import make_video
from tide.sandbox.guest import GuestClient
from tide.sandbox.lane import Lane
from tide.sandbox.machine import Equipment, Machine, Screen
from tide.sandbox.watch import Load
from tide.tasks import stage

if TYPE_CHECKING:
    from tide.tasks.folder import Task
    from tide.tasks.grade import Stage

logger = logging.getLogger(__name__)
_CLOCK = SystemClock()
_SERVER = Path(__file__).with_name("mac_server.py")


@cache
def _image(host: str) -> dict:
    """What the image on the Mac ``host`` has on it (image.py identity). ValueError when there is none, or
    the Mac is not reached. A command asks once, however many tasks it runs."""
    try:
        if IMAGE in images(host):
            return identity(host, IMAGE)
    except GuestError as error:
        raise ValueError(str(error)) from None
    mac = mac_at(host)
    raise ValueError(f"{mac.called} has no image {IMAGE}; make it with tide setup{mac.option}")


def _packages() -> Path:
    """The Python packages of mac_server.py for a Mac, in a folder of this computer: macOS brings none,
    and the images have none yet."""
    wanted = _SERVER.with_suffix(".txt")
    there = Path.home() / ".cache/tide" / f"mac-server-{_digest(wanted)[:12]}"
    if not there.exists():
        making = there.with_name(f"{there.name}.{os.getpid()}")
        subprocess.run(
            ["uv", "pip", "install", "--quiet", "--require-hashes", "--requirements", str(wanted)]
            + ["--python-platform", "aarch64-apple-darwin", "--python-version", "3.12"]
            + ["--target", str(making)],
            check=True,
        )
        try:
            making.rename(there)
        except OSError:  # another episode was quicker
            shutil.rmtree(making)
    return there


def _digest(file: Path) -> str:
    return hashlib.sha256(file.read_bytes()).hexdigest()


class MacMachine(Machine):
    serves_here = False
    holdable_keys = (
        "letters, digits, the arrow keys, space, enter, escape, tab, backspace, delete, home, end, "
        "pageup, pagedown, ctrl, shift, alt, meta and f1 to f12"
    )

    def __init__(self, host: str, task: Task):
        """One for an episode of ``task`` on the Mac ``host`` (mac.py mac_at)."""
        self._host, self._task = host, task
        self._used = ExitStack()
        self._guest: MacGuest | None = None
        self._film: Recording | None = None

    # ---- before an episode ---------------------------------------------------------------------
    def prepare(self) -> None:
        """Have the Mac make the image that the task's server runs in, if it has one. That of macOS is
        made by ``tide setup``."""
        ensure_linux_images(self._host, [self._task])

    def problems(self) -> list[str]:
        try:
            _image(self._host)
        except ValueError as error:
            return [str(error)]
        return []

    def identity(self) -> dict:
        serves = self._task.desktop.image
        server = {} if serves is None else {"server_image": built_on_mac(serves)}
        return {"system": "macos", "image": _image(self._host), **server}

    def equipment(self) -> Equipment:
        there = _image(self._host)
        # An older image does not tell which applications come with macOS: the desktop shows it then.
        of_macos = there.get("macos_applications", self._task.desktop.applications)
        has = {*there["applications"], *of_macos}
        return Equipment(f"{IMAGE} on {mac_at(self._host).called}", "macos", frozenset(has))

    def computer(self) -> str:
        return computer_of(self._host)

    # ---- its life ------------------------------------------------------------------------------
    def _name(self, lane: Lane) -> str:
        # By this computer and its lane, which nobody else has meanwhile: stop() finds it by them.
        return f"tide-run-{socket.gethostname()[:30]}-{lane.number}".lower()

    def start(self, lane: Lane) -> None:
        self.stop(lane)  # what a run that was killed left there
        guest = self._guest = MacGuest(self._name(lane), host=self._host)
        guest.start(IMAGE, lives_s=longest_life_s(self._task.card))
        place = f"{guest.folder}/server"
        guest.put(_packages(), f"{place}/packages")
        guest.put(_SERVER, f"{place}/server.py")
        guest.put(actions.__file__, f"{place}/actions.py")
        # Started over SSH it has SSH's permissions, to see the screen and to press keys (image.py).
        guest.run(f"cd {place} && nohup {guest.python} server.py >log 2>&1 </dev/null &")
        port = self._used.enter_context(guest.forward(PORT))
        self._server = GuestClient(port=port, http=self._used.enter_context(requests.Session()))
        if not self._server.wait_until_ready(max_wait=30, poll_interval=0.2):
            said = (
                guest.run(f"tail -n 20 {place}/log", check=False)
                .stdout.decode(errors="replace")
                .strip()
            )
            raise GuestError(f"{guest.name}: the server for its screen did not start: {said}")

    def stop(self, lane: Lane) -> None:
        self._used.close()
        name = self._name(lane)
        try:
            if name in images(self._host):
                (self._guest or MacGuest(name, host=self._host)).delete()
        except GuestError as error:
            # The Mac deletes it by itself when its time is up, and the next start on this lane.
            logger.warning("%s was not deleted: %s", name, error)
        self._guest = None

    def load(self) -> Load:
        return self._guest.load()

    # ---- the screen, for people and the recording ----------------------------------------------
    def screen(self) -> Screen:
        raise NotImplementedError("A person plays at the Mac itself: tide human --env mac:HOST")

    def start_recording(self, run_dir: Path) -> bool:
        try:
            self._film = self._guest.film()
        except GuestError as error:
            logger.warning("Could not film the screen: %s", error)
            return False
        started = self._film.started_at
        timing = {"kind": "avfoundation", "fps": 12, "first_frame_unix_s": started}
        write_json(run_dir / RECORDING_TIMING, timing)
        return True

    def stop_recording(self, run_dir: Path, frames_dir: Path, fps: float) -> None:
        try:
            self._film.save(run_dir / "video.mp4")
        except GuestError as error:
            logger.warning("The film is lost, and made from the frames: %s", error)
            make_video(frames_dir, run_dir / "video.mp4", fps=fps)

    def open_page(self, url: str, debug_port: int) -> None:
        raise NotImplementedError("A task folder opens its page itself (stage)")

    # ---- files and commands --------------------------------------------------------------------
    def run(
        self, command: Sequence[str], *, timeout: float = 120, input: str | None = None
    ) -> subprocess.CompletedProcess[str]:
        stdin = None if input is None else input.encode()
        done = self._guest.run(shlex.join(command), stdin=stdin, timeout=timeout, check=False)
        out, err = (said.decode(errors="replace") for said in (done.stdout, done.stderr))
        return subprocess.CompletedProcess(command, done.returncode, out, err)

    def put(self, source: Path, destination: str) -> None:
        self._guest.put(source, destination)

    def read_file(self, path: str) -> bytes:
        if self._guest.run(f"test -e {stage.quoted(path)}", check=False).returncode:
            raise FileNotFoundError(path)
        return self._guest.read(path)

    # ---- the task's desktop --------------------------------------------------------------------
    def stage(self, task: Task, *, seed: int) -> AbstractContextManager[Stage]:
        return stage.set_stage(task, self._guest.system(task), seed=seed)

    # ---- the agent -----------------------------------------------------------------------------
    def agent_problem(self) -> str | None:
        return None

    def screenshot(self) -> tuple[bytes, float]:
        # The guest has a clock of its own. By this computer's the picture is a little younger than
        # said, by one way to the Mac, and never older.
        asked_at = _CLOCK.time()
        picture, _ = self._server.screenshot()
        return picture, asked_at

    def execute_action(self, action: Action) -> dict:
        return self._server.execute_action(action)

    def can_hold(self, key: str) -> bool:
        return key in KEYS or (len(key) == 1 and key.isascii() and key.isalnum())

    def press_keys(self, keys: Sequence[str]) -> None:
        self._server.execute_action(Action(ActionType.KEY_DOWN, {"keys": list(keys)}))

    def release_keys(self, keys: Sequence[str]) -> None:
        self._server.execute_action(Action(ActionType.KEY_UP, {"keys": list(keys)}))

    def set_key_repeat(self, delay_ms: int, rate_hz: int) -> None:
        self._server.http.post(
            f"{self._server.base_url}/repeat",
            json={"delay_ms": delay_ms, "rate_hz": rate_hz},
            timeout=bounded(GUEST_REQUEST_S),
        ).raise_for_status()
