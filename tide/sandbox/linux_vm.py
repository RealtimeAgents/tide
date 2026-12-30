"""The Linux machine for a task that brings a computer of its own (``computer`` in its desktop.yaml): a virtual
one (virtual_machine.py) with a desktop from a disk image, in place of tide's sandbox. Commands reach it over
SSH; all else is as in the sandbox (linux_machine.py), with tide's guest server in it for the picture, the
mouse and the keyboard. Only a task's folder is played on it, and only in real time.

An image is a disk and what stands in it, NAME.qcow2 and NAME.json, in images_folder(). Whoever brings the task
says how it is made. It must have:

- ``user``, whose number is 1000, signed in to an X desktop of 1920x1080 at display :0 as soon as it starts;
- an SSH server that lets tide's key in as that user (direct/ssh.py public_key);
- xdotool, wmctrl and ffmpeg, and a python3 with what guest_server/requirements.in names.

NAME.json has its ``id``, new for each that is made, and the ``applications`` that its menu shows.
"""

from __future__ import annotations

import atexit
import json
import shlex
import shutil
import subprocess
import tempfile
from collections.abc import Sequence
from contextlib import AbstractContextManager, ExitStack
from pathlib import Path
from typing import TYPE_CHECKING

from tide.clock import SystemClock
from tide.direct import ssh
from tide.direct.guest import GuestError
from tide.entity import actions
from tide.sandbox import desktop, watch
from tide.sandbox.apptainer import build_image, image_path
from tide.sandbox.guest import GuestClient
from tide.sandbox.lane import Lane
from tide.sandbox.linux_desktop import LinuxDesktop, SandboxGuest
from tide.sandbox.linux_machine import LinuxMachine
from tide.sandbox.machine import Equipment, Screen
from tide.sandbox.virtual_machine import QEMU, VirtualMachine, problem
from tide.sandbox.watch import Load
from tide.tasks import stage
from tide.tasks.chrome import PORT as CHROME_PORT
from tide.tasks.serve import free_port

if TYPE_CHECKING:
    from tide.tasks.desktop import Computer
    from tide.tasks.folder import Task
    from tide.tasks.grade import Stage

USER, DISPLAY = "user", ":0"
_SERVER = Path(__file__).with_name("guest_server") / "server.py"
_ITS_SERVER = "/tmp/tide"  # in it; gone with the machine
_SERVER_PORT = 6010  # there
# From its start until it takes commands and shows a desktop. OSWorld's took 210 on a computer that had six times as
# much to do as it has processors.
_START_S = 600
# A card for virtual machines, which Linux has a driver for. Of a plain VGA the memory is slow to read: a picture took
# 1.6 seconds in the median, and 0.13 with this one, on a computer that had three times as much to do as it can.
_GRAPHICS = "virtio-vga"
# One request to the guest server. Now and then a picture takes over 10 seconds there, the sandbox's limit, which
# voids the episode: 20 were seen.
_REQUEST_S = 60
# noVNC for as long as the input is held open, which whoever is shown the screen does.
_SHOW = "websockify --web /usr/share/novnc $1 $2 & cat; kill $!"
_CLOCK = SystemClock()


def images_folder() -> Path:
    """Where the disk images are, in the directory tide runs in."""
    return Path.cwd() / ".cache" / "machines"


def disk_of(image: str) -> Path:
    return images_folder() / f"{image}.qcow2"


def identity_file(image: str) -> Path:
    return images_folder() / f"{image}.json"


class OverSsh:
    """The virtual machine by the names that LinuxMachine has for the sandbox's container."""

    display = DISPLAY

    def __init__(self, port: int, folder: Path):
        """``port`` of this computer leads to its SSH server. ``folder`` is for the connection that all
        commands share."""
        # A connection that has gone silent ends within 12 seconds. Each start has the port to itself, and
        # whoever answers there is the machine that was started: its host key says no more.
        settings = (
            f"Port={port}", f"IdentityFile={ssh.KEY}", "IdentitiesOnly=yes", "StrictHostKeyChecking=no",
            "UserKnownHostsFile=/dev/null", "LogLevel=ERROR", "ConnectTimeout=5", "ServerAliveInterval=3",
            "ServerAliveCountMax=3", "ControlMaster=auto", f"ControlPath={folder}/ssh", "ControlPersist=60",
        )  # fmt: skip
        # Nothing of what the user has set for SSH.
        options = [part for one in settings for part in ("-o", one)]
        self.target = ["-F", "none", *options, f"{USER}@127.0.0.1"]
        # A way that is open for a whole episode outlasts three minutes in which the machine stands still, as on a
        # computer with too much to do: nobody opens it again. SSH takes the first of two settings.
        self.lasting = ["-o", "ServerAliveCountMax=60", *self.target]

    def command(self, args: Sequence[str], *, detached: bool = False) -> list[str]:
        """What to run on this computer so that ``args`` run there, in the desktop's session. The exit code
        255 is SSH's own, for a machine that is not reached."""
        given = {
            "DISPLAY": DISPLAY,
            "XDG_RUNTIME_DIR": "/run/user/1000",
            "DBUS_SESSION_BUS_ADDRESS": "unix:path=/run/user/1000/bus",
            "LANG": "C.UTF-8",
        }
        line = shlex.join(["env", *(f"{name}={value}" for name, value in given.items()), *args])
        if detached:
            line = f"nohup {line} </dev/null >/dev/null 2>&1 &"
        return [*ssh.SSH, *(["-n"] if detached else []), *self.target, line]

    def run(
        self, args: Sequence[str], *, timeout: float = 120, input: str | None = None
    ) -> subprocess.CompletedProcess[str]:
        """Run ``args`` there and return their output, whatever their exit code."""
        return subprocess.run(
            self.command(args),
            capture_output=True,
            text=True,
            timeout=timeout,
            input="" if input is None else input,
            check=False,
        )

    def put(self, source: str | Path, destination: str) -> None:
        """Copy a file of this computer, or a directory's content, to ``destination`` there."""
        source, there = Path(source), shlex.quote(destination)
        if source.is_dir():
            pack = ["tar", "-C", str(source), "-cf", "-", "."]
            data = subprocess.run(pack, stdout=subprocess.PIPE, check=True).stdout
            line = f"mkdir -p {there} && tar -C {there} -xf -"
        else:
            data, line = source.read_bytes(), f"cat > {there}"
        put = self.command(["sh", "-c", line])
        subprocess.run(put, input=data, capture_output=True, check=True, timeout=300)

    def copy_out(self, source: str, destination: str | Path) -> None:
        with open(destination, "wb") as output:
            subprocess.run(self.command(["cat", source]), stdout=output, check=True, timeout=300)


class _Guest(SandboxGuest):
    """It by the names a grade and the task's desktop have for the sandbox. Its ports are its own."""

    def __init__(self, machine: LinuxVm, target: list[str]):
        super().__init__(machine)
        self._target = target

    def forward(self, port: int) -> AbstractContextManager[int]:
        """A port of this computer that leads to ``port`` there while the context is open."""
        return ssh.forwarded(self._target, port)

    def lent(self, port: int) -> AbstractContextManager[tuple[str, subprocess.Popen]]:
        """The address there of what this computer serves at ``port``, and the tunnel."""
        return ssh.lent(self._target, port)


class LinuxVm(LinuxMachine):
    """The one that ``computer`` names."""

    def __init__(self, computer: Computer, *, memory_mb: int, cpus: float):
        super().__init__()
        self._computer, self._size = computer, {"memory_mb": memory_mb, "cpus": cpus}
        self._used = ExitStack()  # what stop() ends

    # ---- before an episode, on the host tide runs on ---------------------------------------
    def prepare(self) -> None:
        """Only what it runs in. The image takes long and much, and is made by hand."""
        build_image(QEMU)

    def problems(self) -> list[str]:
        try:
            self._identity()
        except ValueError as error:
            return [str(error)]
        return []

    def identity(self) -> dict:
        image = {"image": self._computer.image, **self._size}
        return {"system": "linux", **image, "id": self._identity()["id"]}

    def equipment(self) -> Equipment:
        image = self._computer.image
        has = frozenset(self._identity()["applications"])
        return Equipment(f"the computer {image}", "linux", has, computer=image)

    def _identity(self) -> dict:
        """What stands in NAME.json. ValueError when it cannot be started here."""
        if why := problem():
            raise ValueError(why)
        file = identity_file(self._computer.image)
        if not file.is_file():
            raise ValueError(
                f"The computer {self._computer.image} is not here; make it with {self._computer.made_by}"
            )
        return json.loads(file.read_text())

    # ---- start over ------------------------------------------------------------------------
    def start(self, lane: Lane) -> None:
        # Its ports are free ones, so that it needs none of the lane's. The runner ends without a word to it.
        atexit.register(self._used.close)
        folder = Path(tempfile.mkdtemp(prefix="tide-vm-", dir="/tmp"))  # a socket's path is short
        self._used.callback(shutil.rmtree, folder, ignore_errors=True)
        self._machine = VirtualMachine(
            self._computer.image,
            memory=f"{self._size['memory_mb']}M",
            processors=int(self._size["cpus"]),
            graphics=_GRAPHICS,
        )
        self._used.callback(self._machine.stop)
        try:
            self._machine.start(disk_of(self._computer.image))
            self._sandbox = OverSsh(self._machine.ssh_port, folder)
            self._wait_for_desktop()
            self._start_server()
            desktop.keep_awake(self._sandbox)
        except BaseException:
            self.stop(lane)
            raise

    def _wait_for_desktop(self) -> None:
        deadline = _CLOCK.monotonic() + _START_S
        while why := self._shows_no_desktop():
            self._machine.check()
            if _CLOCK.monotonic() > deadline:
                raise GuestError(f"The virtual machine has no desktop after {_START_S} s: {why}")
            _CLOCK.sleep(1)

    def _shows_no_desktop(self) -> str | None:
        """What is in the way of its first command, which asks for the window manager; None once there is one."""
        try:
            asked = self._sandbox.run(["wmctrl", "-m"], timeout=30)
        except subprocess.TimeoutExpired:
            return "it does not answer"
        return (asked.stderr.strip() or "no window manager") if asked.returncode else None

    def _start_server(self) -> None:
        """tide's guest server, as it is in the sandbox's image."""
        guest = self._sandbox
        guest.run(["mkdir", "-p", f"{_ITS_SERVER}/tide/entity"]).check_returncode()
        guest.put(_SERVER, f"{_ITS_SERVER}/server.py")
        guest.put(actions.__file__, f"{_ITS_SERVER}/tide/entity/actions.py")
        run = f"GUEST_AGENT_PORT={_SERVER_PORT} exec python3 server.py >log 2>&1"
        line = f"cd {_ITS_SERVER} && {run}"
        subprocess.run(guest.command(["sh", "-c", line], detached=True), check=True, timeout=30)
        self._guest = GuestClient(port=self._lead(_SERVER_PORT), timeout=_REQUEST_S)
        if not self._guest.wait_until_ready(max_wait=60, poll_interval=0.5):
            said = guest.run(["tail", "-n", "20", f"{_ITS_SERVER}/log"]).stdout.strip()
            raise GuestError(f"The guest server did not start: {said}")

    def _lead(self, port: int) -> int:
        """The port of this computer that leads to ``port`` there until the end."""
        return self._used.enter_context(ssh.forwarded(self._sandbox.lasting, port))

    def stop(self, lane: Lane) -> None:
        # One that another process started ended with that (virtual_machine.py).
        self._used.close()

    def load(self) -> Load:
        program = f"{_ITS_SERVER}/watch.py"
        self._sandbox.put(watch.__file__, program)
        inside = subprocess.Popen(
            self._sandbox.command(["python3", "-I", program]),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
        )
        return Load(watch.here(), watch.Watch(inside))

    # ---- the screen, for people ------------------------------------------------------------
    def screen(self) -> Screen:
        """That of the virtual machine itself, for a browser by the noVNC that the sandbox's image has."""
        shown = Screen(vnc_port=self._machine.vnc_port, novnc_port=free_port())
        ports = (f"127.0.0.1:{port}" for port in reversed(shown))
        show = subprocess.Popen(
            ["apptainer", "exec", "--containall", "--cleanenv", str(image_path())]
            + ["sh", "-c", _SHOW, "tide", *ports],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )  # fmt: skip
        self._used.callback(show.wait)
        self._used.callback(show.stdin.close)
        return shown

    # ---- the desktop of a task's folder ----------------------------------------------------
    def stage(self, task: Task, *, seed: int) -> AbstractContextManager[Stage]:
        guest = _Guest(self, self._sandbox.lasting)
        return stage.set_stage(task, LinuxDesktop(guest, CHROME_PORT), seed=seed)

    def chrome_port(self) -> None:
        return None

    # ---- an agent that plays through tide: look --------------------------------------------
    def screenshot(self) -> tuple[bytes, float]:
        # It has a clock of its own. By this computer's the picture is a little younger than said, and never
        # older.
        asked_at = _CLOCK.time()
        return self._guest.screenshot()[0], asked_at

    # ---- what it is not for ----------------------------------------------------------------
    def sound_problem(self) -> str:
        return "A task's own virtual machine gives tide no sound"

    def application_problem(self) -> str:
        return "A virtual machine of a task's own plays that task's folder alone"

    def clock_problem(self) -> str:
        return "A virtual machine of a task's own runs in real time alone"
