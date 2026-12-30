"""A Mac that runs tide's virtual machines: one that this computer reaches over SSH, or this computer itself.

It runs a line of shell, has ports and reaches those of this computer. Whatever tide does on a Mac
(mac_guest.py, image.py) goes through that, so it is the same on both, and so is what comes of it. A guest
is reached over SSH on both (ssh.py): from its own Mac straight away, and from elsewhere by way of that Mac.
"""

from __future__ import annotations

import subprocess
from abc import ABC, abstractmethod
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager, nullcontext

from tide.direct.guest import GuestError
from tide.direct.ssh import SSH, forwarded, lent


class Mac(ABC):
    called: str  # in a sentence
    option: str  # by which a command of tide's takes it, with the space before
    way: tuple[str, ...] = ()  # to its guests, as lines of SSH's configuration

    @abstractmethod
    def command(self, line: str) -> list[str]:
        """What to run here so that the shell line runs there."""

    @abstractmethod
    def forward(self, port: int) -> AbstractContextManager[int]:
        """A port of this computer that leads to ``port`` there while the context is open."""

    @abstractmethod
    def lent(self, port: int) -> AbstractContextManager[str]:
        """The address there of what this computer serves at ``port``, while the context is open."""

    def run(self, line: str, *, timeout: float = 60, stdin: bytes | None = None) -> str:
        """What the shell line prints there; GuestError when it fails."""
        try:
            done = subprocess.run(
                self.command(line),
                input=stdin,
                stdin=subprocess.DEVNULL if stdin is None else None,
                capture_output=True,
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired:
            raise GuestError(f"{self.called} did not finish within {timeout:g} s: {line}") from None
        if done.returncode:
            said = (done.stderr or done.stdout).decode(errors="replace").strip()
            raise GuestError(f"{self.called}: {said or f'exit code {done.returncode}'}")
        return done.stdout.decode(errors="replace").strip()


class _OverSsh(Mac):
    def __init__(self, host: str):
        self.called, self.option, self.way = host, f" --env mac:{host}", (f"ProxyJump {host}",)
        self._host = host

    def command(self, line: str) -> list[str]:
        given = ("ConnectTimeout=10", "ClearAllForwardings=yes")
        return [*SSH, *(part for one in given for part in ("-o", one)), self._host, line]

    def forward(self, port: int) -> AbstractContextManager[int]:
        return forwarded([self._host], port)

    @contextmanager
    def lent(self, port: int) -> Iterator[str]:
        with lent([self._host], port) as (address, _):
            yield address


class _Here(Mac):
    called, option = "this Mac", " --env mac"

    def command(self, line: str) -> list[str]:
        return ["/bin/sh", "-c", line]

    def forward(self, port: int) -> AbstractContextManager[int]:
        return nullcontext(port)

    def lent(self, port: int) -> AbstractContextManager[str]:
        return nullcontext(f"http://localhost:{port}")


def mac_at(host: str) -> Mac:
    """The Mac that SSH knows as ``host``; this computer for "", which is how all of tide names it."""
    return _OverSsh(host) if host else _Here()


def on_mac(host: str, line: str, *, timeout: float = 60, stdin: bytes | None = None) -> str:
    """What the shell line prints on the Mac at ``host`` (mac_at); GuestError when it fails."""
    return mac_at(host).run(line, timeout=timeout, stdin=stdin)
