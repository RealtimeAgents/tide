"""A virtual machine on this computer: QEMU with KVM, in a container (qemu.def) that has a network of its
own (sandbox/own_network.py), so that the machine reaches the internet and neither this computer nor its
private networks. Two of its ports are led to 127.0.0.1 here: SSH's and its screen's.

It ends with the process that started it, also when that one is killed, and when its time is up. What it
wrote is gone then, unless it was started to keep that. Its devices are ones that every system brings the
drivers for.
"""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
import tempfile
from collections.abc import Sequence
from pathlib import Path

from tide.clock import SystemClock
from tide.direct.guest import GuestError
from tide.sandbox.apptainer import PACKAGE_PARENT, Container, ImageSpec, build_image, state_folder
from tide.sandbox.own_network import OwnNetwork
from tide.tasks.serve import free_port

QEMU = ImageSpec(
    name="qemu",
    definition=PACKAGE_PARENT / "tide/sandbox/images/qemu.def",
    context=PACKAGE_PARENT,
    sources=(PACKAGE_PARENT / "tide/sandbox/images/scripts/pin-apt.sh",),
)
KVM = Path("/dev/kvm")
SSH_PORT = 22  # in the machine
# The computer's own, always the same. With QEMU's, which countless machines have and which holds no serial number,
# a system can be taken for one that an organisation has registered as its own, and be given that one's settings.
_IDENTITY = (
    "type=1,manufacturer=tide,product=tide,serial=tide,uuid=7469646c-0000-4000-8000-000000000001"
)
_NETWORK_CARD = "52:54:00:74:69:64"
_FIRMWARE = "/usr/share/OVMF/OVMF_{}_4M.fd"
# This process ends the machine when it reaches the end of its input, which whoever started the machine
# holds open and nobody else has, or when the time is up.
_UNTIL_LET_GO = (
    'timeout "$1" cat >/dev/null; apptainer instance stop --timeout 10 "$2"; rm -rf "${3:?}"'
)


def problem() -> str | None:
    """Why this computer runs no virtual machine, for whoever runs tide; None when it does."""
    if (processor := platform.machine()) != "x86_64":
        return f"This computer's processor is {processor}: tide's virtual machines here need an x86-64 one"
    if not KVM.exists():
        return f"This computer has no {KVM}: its virtualization is off, in its firmware or in WSL's settings"
    if not os.access(KVM, os.R_OK | os.W_OK):
        return f"{KVM} is closed to you: run sudo usermod -aG kvm $USER, and sign in again"
    return None


def with_tools(args: Sequence[str], folder: Path, *others: Path) -> None:
    """Run one of the programs of qemu.def in ``folder``. It can read the ``others``, too. GuestError when it
    fails."""
    binds = [str(folder), *(f"{other}:{other}:ro" for other in others)]
    done = subprocess.run(
        ["apptainer", "exec", "--containall", "--cleanenv", "--bind", ",".join(binds)]
        + ["--pwd", str(folder), str(build_image(QEMU)), *args],
        capture_output=True,
        text=True,
        check=False,
    )
    if done.returncode:
        raise GuestError(f"{args[0]}: {(done.stderr or done.stdout).strip()}")


class VirtualMachine:
    def __init__(
        self,
        name: str,
        *,
        memory: str,
        processors: int,
        processor: str = "host",
        ports: Sequence[int] = (),
        graphics: str = "VGA,vgamem_mb=32,edid=on",
    ):
        """``memory`` as QEMU takes it, such as 8G, and ``processor`` too: the kind, with what the system on
        it needs of that. More ``ports`` of the machine can be led here, beside SSH's. ``graphics`` is its
        card, by default one that every system has a plain driver for."""
        self.ssh_port, self.vnc_port = free_port(), free_port()  # of 127.0.0.1 here
        self.ports = {port: free_port() for port in ports}  # those here, by the machine's
        self._memory, self._processors, self._processor = memory, processors, processor
        self._graphics = graphics
        self._container = Container(f"tide-{name}-{self.ssh_port}", state_folder())
        self._held = self._network = self._qemu = None

    def start(
        self,
        disk: Path,
        *,
        discs: Sequence[Path] = (),
        keeps: bool = False,
        lives_s: int | None = None,
    ) -> None:
        """Switch it on with ``disk`` and in its drives the ``discs``, all of them files in the disk's
        folder. Only with ``keeps`` is what it writes there to stay. After ``lives_s`` seconds it ends."""
        container = self._container
        rights = "rw" if keeps else "ro"
        given = ["--bind", str(KVM), "--bind", f"{disk.parent}:{disk.parent}:{rights}"]
        nothing, pipe = subprocess.DEVNULL, subprocess.PIPE
        try:
            container.start(build_image(QEMU), options=[*OwnNetwork.OPTIONS, *given])
            about = [str(lives_s or 0), container.name, str(container.files)]
            # In sessions of their own: a Ctrl-C is for tide, which still needs the machine to end it well.
            self._held = subprocess.Popen(
                ["sh", "-c", _UNTIL_LET_GO, "tide", *about],
                stdin=pipe, stdout=nothing, stderr=nothing, start_new_session=True,
            )  # fmt: skip
            self._network = OwnNetwork(
                container.pid, (self.ssh_port, self.vnc_port, *self.ports.values())
            )
            self._said = tempfile.TemporaryFile()  # noqa: SIM115
            self._qemu = subprocess.Popen(
                container.command(self._command(disk, discs, keeps)),
                stdin=pipe, stdout=self._said, stderr=subprocess.STDOUT, start_new_session=True,
            )  # fmt: skip
        except BaseException as error:
            self.stop()
            if isinstance(error, (RuntimeError, subprocess.SubprocessError)):
                raise GuestError(f"The virtual machine did not start: {error}") from None
            raise

    def _command(self, disk: Path, discs: Sequence[Path], keeps: bool) -> list[str]:
        # What is not kept goes to a file of QEMU's in $TMPDIR, which has no name and ends with it.
        keeping = "cache=writeback" if keeps else "snapshot=on,cache=unsafe"
        drives = [
            part
            for number, disc in enumerate(discs)
            for part in (
                *("-drive", f"if=none,id=disc{number},media=cdrom,readonly=on,file={disc}"),
                *("-device", f"ide-cd,bus=ide.{number},drive=disc{number},bootindex={number + 2}"),
            )
        ]
        forwards = "".join(
            f",hostfwd=tcp:127.0.0.1:{here}-:{there}"
            for there, here in {SSH_PORT: self.ssh_port, **self.ports}.items()
        )
        return [
            "env", "TMPDIR=/home/user", "qemu-system-x86_64", "-name", "tide",
            "-nodefaults", "-no-user-config", "-monitor", "stdio",
            "-machine", "q35,accel=kvm,smm=off,hpet=off", "-cpu", self._processor,
            "-smp", f"{self._processors},sockets=1,cores={self._processors},threads=1", "-m", self._memory,
            "-smbios", _IDENTITY,
            "-rtc", "base=utc,driftfix=slew", "-global", "kvm-pit.lost_tick_policy=delay",
            "-drive", f"if=pflash,format=raw,unit=0,readonly=on,file={_FIRMWARE.format('CODE')}",
            "-drive", f"if=pflash,format=raw,unit=1,snapshot=on,file={_FIRMWARE.format('VARS')}",
            "-drive", f"if=none,id=disk,format=qcow2,file={disk},{keeping},discard=unmap,detect-zeroes=unmap",
            "-device", "nvme,drive=disk,serial=tide,bootindex=1", *drives,
            "-netdev", f"user,id=net,ipv6=off{forwards}",
            "-device", f"e1000e,netdev=net,mac={_NETWORK_CARD}",
            # A system's plain driver for it keeps the size that the firmware chose, which is this one.
            "-device", f"{self._graphics},xres=1920,yres=1080",
            "-display", "none", "-vnc", f"127.0.0.1:{self.vnc_port - 5900}",
            "-device", "qemu-xhci", "-device", "usb-tablet",  # without a mouse a system may show no pointer
            "-audiodev", "none,id=sound", "-device", "ich9-intel-hda", "-device", "hda-output,audiodev=sound",
        ]  # fmt: skip

    # ---- while it runs -----------------------------------------------------------------------
    def check(self) -> None:
        """GuestError when it has ended."""
        if self._qemu.poll() is not None:
            self._said.seek(0)
            said = self._said.read().decode(errors="replace").strip()
            raise GuestError(f"The virtual machine has ended: {said[-2000:] or 'without a word'}")

    def press(self, key: str) -> None:
        """Press a ``key`` of its keyboard, by QEMU's name for it."""
        self._tell(f"sendkey {key}")

    def picture(self, target: Path) -> None:
        """Keep what its screen shows now as ``target``, a PNG."""
        taken = self._container.files / "tmp/screen.png"
        self._tell("screendump /tmp/screen.png -f png")
        SystemClock().sleep(2)
        shutil.copyfile(taken, target)

    def _tell(self, words: str) -> None:
        self.check()
        self._qemu.stdin.write(f"{words}\n".encode())
        self._qemu.stdin.flush()

    def wait_until_off(self, timeout: float) -> None:
        """Wait for a machine that switches itself off."""
        try:
            self._qemu.wait(timeout)
        except subprocess.TimeoutExpired:
            raise GuestError(f"The machine did not switch off within {timeout:g} s") from None

    def stop(self) -> None:
        """End it, as by its switch, if it runs."""
        if self._held is None:
            return
        self._held.stdin.close()
        self._held.wait()
        if self._network is not None:
            self._network.wait()
        self._held = None
        if self._container.is_running():
            raise GuestError(f"{self._container.name} does not stop")
