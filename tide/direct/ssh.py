"""The ways to a machine over SSH, for guests that have a server for it: a Mac's (mac_guest.py) and those
with Windows (windows/guest.py)."""

from __future__ import annotations

import re
import socket
import subprocess
import time
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path

from tide.direct.guest import Guest, GuestError
from tide.tasks.serve import free_port

KEY = Path.home() / ".cache/tide/mac-guest-key"
# Where the Mac is and who signs in there, the user's own configuration says. A terminal or a command
# it has for that Mac would be in the way.
SSH = ("ssh", "-T", "-o", "BatchMode=yes", "-o", "RemoteCommand=none")


def public_key() -> str:
    """The key this computer signs in to guests with, made at its first use."""
    if not KEY.exists():
        KEY.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        subprocess.run(
            ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "tide", "-f", str(KEY)],
            check=True,
        )
    return KEY.with_suffix(".pub").read_text().strip()


def _tunnel(way: str, ports: str, target: list[str], stderr: int) -> subprocess.Popen:
    return subprocess.Popen(
        [*SSH, "-N", "-o", "ClearAllForwardings=no", "-o", "ControlPath=none",
         "-o", "ExitOnForwardFailure=yes", way, ports, *target],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=stderr,
    )  # fmt: skip


@contextmanager
def forwarded(target: list[str], port: int, itself: str = "localhost") -> Iterator[int]:
    """A free port of this computer that SSH leads to ``port`` of the ``target``, which calls itself
    ``itself``."""
    local = free_port()
    ways = f"127.0.0.1:{local}:{itself}:{port}"
    with _tunnel("-L", ways, target, subprocess.DEVNULL) as tunnel:
        try:
            for _ in range(100):
                with socket.socket() as probe:
                    if probe.connect_ex(("127.0.0.1", local)) == 0:
                        break
                time.sleep(0.1)
            else:
                raise GuestError(f"SSH opened no way to port {port}")
            yield local
        finally:
            tunnel.terminate()


@contextmanager
def lent(target: list[str], port: int) -> Iterator[tuple[str, subprocess.Popen]]:
    """What this computer serves at ``port``, led to a free port of the ``target``: its address there,
    and the tunnel, which stands while the context is open and the connection holds."""
    ways = f"0:127.0.0.1:{port}"
    with _tunnel("-R", ways, ["-o", "LogLevel=INFO", *target], subprocess.PIPE) as tunnel:
        try:
            said = b""
            for line in tunnel.stderr:
                said += line
                if chosen := re.search(rb"Allocated port ([0-9]+)", line):
                    break
            else:
                raise GuestError(
                    f"{target[-1]} cannot reach this computer: {said.decode(errors='replace')}"
                )
            yield f"http://localhost:{int(chosen[1])}", tunnel
        finally:
            tunnel.terminate()


class SshGuest(Guest):
    """A guest that ``ssh -F <ssh_config> <name>`` reaches."""

    ssh_config: Path
    _itself = "localhost"  # how it is called on it

    def _lead_ssh_to(self, address: str, user: str, *way: str) -> None:
        """``way``: more lines for it, on how to get there."""
        # A connection that has gone silent ends within 12 seconds: sooner than a product's script or a
        # sentence can be said to take too long. Every image has a host key of its own, and addresses are
        # used again.
        lines = (
            f"HostName {address}", f"User {user}", f"IdentityFile {KEY}", "IdentitiesOnly yes", *way,
            "StrictHostKeyChecking no", "UserKnownHostsFile /dev/null", "LogLevel ERROR",
            "ConnectTimeout 5", "ServerAliveInterval 3", "ServerAliveCountMax 3",
            "Compression yes", "ControlMaster auto", f"ControlPath {self.ssh_config.parent}/%C",
            "ControlPersist 60",
        )  # fmt: skip
        self.ssh_config.write_text("\n  ".join((f"Host {self.name}", *lines)) + "\n")

    def _hang_up(self) -> None:
        """End the connection that commands share."""
        subprocess.run(
            ["ssh", "-F", str(self.ssh_config), "-O", "exit", self.name],
            capture_output=True,
            check=False,
        )

    def _command(self, line: str) -> list[str]:
        return [*SSH, "-F", str(self.ssh_config), self.name, line]

    def forward(self, port: int) -> AbstractContextManager[int]:
        """A port of this computer that leads to ``port`` in the guest while the context is open."""
        return forwarded(["-F", str(self.ssh_config), self.name], port, self._itself)

    def lent(self, port: int) -> AbstractContextManager[tuple[str, subprocess.Popen]]:
        """The address in the guest of what this computer serves at ``port``, and the tunnel."""
        return lent(["-F", str(self.ssh_config), self.name], port)
