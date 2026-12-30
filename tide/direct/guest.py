"""A machine on which somebody plays past tide, with eyes and hands of their own: what the course of an
episode (course.py), whoever plays (player.py) and a product's scripts (software.py) ask of it. The one
on a Mac is in mac_guest.py, tide's Linux sandbox in sandbox.py, one with Windows in windows/guest.py.

A machine says how a command gets to it, and what only it can do. Files, and that no secret leaves it,
are the same for all and done here. Whatever goes wrong with a machine or on the way to it is a
GuestError.
"""

from __future__ import annotations

import os
import subprocess
import time
from abc import ABC, abstractmethod
from collections.abc import Iterable, Iterator, Sequence
from contextlib import AbstractContextManager, contextmanager, nullcontext
from pathlib import Path
from threading import Event, Thread
from typing import IO, TYPE_CHECKING, Protocol

from harbor.environments.tar_transfer import extract_dir_from_bytes, pack_dir_to_bytes

from tide.sandbox.watch import Load
from tide.tasks.stage import System, quoted

if TYPE_CHECKING:
    from tide.direct.permissions import Asked
    from tide.tasks.folder import Task


# How long the rest of a command's output is waited for when it left a program running that has it.
_LAST_WORDS_S = 1


class GuestError(RuntimeError):
    """A command on the machine, or on the computer it runs on, failed; the message has what it
    printed."""


class Film(Protocol):
    started_at: float  # by time.time()

    def save(self, target: Path) -> None:
        """End it and keep it as ``target``, an MP4 that browsers play."""


class Presses(Protocol):
    """How often the buttons and keys go down from its making until ``end``, by a hand or a program."""

    seen: list[tuple[float, str]]  # when, by time.monotonic(), and what: a click, key or wheel

    def end(self) -> dict:
        """How many ``clicks`` and ``keys`` there were."""

    def close(self) -> None: ...


class Guest(ABC):
    name: str
    folder: str  # on the machine, for what tide puts there
    product_folder: str  # on the machine, for the product's scripts
    python: str  # a Python 3 of the machine
    _tar_options = ""  # for a tar of the machine that packs what others cannot read
    _hidden: Sequence[bytes] = ()

    # ---- what each kind does its own way -----------------------------------------------------
    @abstractmethod
    def delete(self) -> None:
        """End it, with everything on it."""

    @abstractmethod
    def shut_down(self) -> None:
        """End it, and keep what is on it where a machine can be kept."""

    @abstractmethod
    def _command(self, line: str) -> list[str]:
        """What to run here so that the shell line runs there. Its exit code is 255 when the machine
        could not be reached."""

    @abstractmethod
    def system(self, task: Task) -> System:
        """What sets the desktop of ``task`` up on it."""

    @abstractmethod
    def lent(self, port: int) -> AbstractContextManager[tuple[str, object]]:
        """The address on it of what this computer serves at ``port``, and what keeps the way there."""

    @abstractmethod
    def film(self) -> Film:
        """Film the screen from now on."""

    @abstractmethod
    def presses(self) -> Presses: ...

    @abstractmethod
    def load(self) -> Load: ...

    @abstractmethod
    def computer(self) -> str:
        """The processor it runs on, such as Apple M1 Pro."""

    def allows(self, after_s: float | None) -> AbstractContextManager[Sequence[Asked]]:
        """While the context is open the user allows what the system itself asks, ``after_s`` seconds after it
        did; None: whoever sits there sees to it. In the list is what it asked. Linux asks nothing, nor does Windows, whose
        user is an administrator who is never asked."""
        return nullcontext(())

    # ---- what runs in it ---------------------------------------------------------------------
    def hide(self, secrets: Iterable[str]) -> None:
        """Let none of these out of the guest from now on: in all it prints, and in every file that
        is copied from it, asterisks stand in their place."""
        # In pieces, for a file that breaks a long one in two, and as long as they were, so that a
        # database or an archive around them stays whole.
        self._hidden = [
            secret[len(secret) * i // pieces : len(secret) * (i + 1) // pieces].encode()
            for secret in filter(None, secrets)
            for pieces in [max(1, len(secret) // 24)]
            for i in range(pieces)
        ]

    def _without_secrets(self, data: bytes) -> bytes:
        for secret in self._hidden:
            data = data.replace(secret, b"*" * len(secret))
        return data

    def run(
        self,
        command: str,
        *,
        stdin: bytes | None = None,
        timeout: float = 60,
        log: IO[bytes] | None = None,
        check: bool = True,
    ) -> subprocess.CompletedProcess[bytes]:
        """Run a shell command as the guest's user, who is signed in to its desktop.
        ``log`` takes what it prints, both streams, line by line as it comes. GuestError when it
        fails or takes longer than ``timeout``. Without ``check`` both are for the caller to judge,
        by the exit code and subprocess.TimeoutExpired, and only a broken connection is a GuestError.
        What a command that took too long has started in the guest may go on."""
        # A command's own 255 is not the one that says the guest could not be reached (_command).
        whole = f"(\n{command}\n); code=$?; exit $((code == 255 ? 254 : code))"
        with self._written_to(log) as output:
            try:
                done = subprocess.run(
                    self._command(whole),
                    input=stdin,
                    stdin=subprocess.DEVNULL if stdin is None else None,
                    stdout=output,
                    stderr=subprocess.STDOUT if log else subprocess.PIPE,
                    timeout=timeout,
                    check=False,
                )
            except subprocess.TimeoutExpired:
                if not check:
                    raise
                raise GuestError(
                    f"{self.name} did not finish within {timeout:g} s: {command}"
                ) from None
        done.stdout = self._without_secrets(done.stdout or b"")
        done.stderr = self._without_secrets(done.stderr or b"")
        said = (done.stderr or done.stdout).decode(errors="replace").strip()
        if done.returncode == 255:
            raise GuestError(f"{self.name}: {said or 'the connection broke'}")
        if check and done.returncode:
            raise GuestError(f"{self.name}: {said or f'exit code {done.returncode}'}")
        return done

    def follow(self, command: str) -> subprocess.Popen[bytes]:
        """A command that goes on in the guest, with what it prints as it comes."""
        return subprocess.Popen(
            self._command(command),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )

    def ahead_s(self) -> float:
        """How many seconds its clock is ahead of this computer's: less than 0 when it is behind."""
        asked = self.follow(f"exec {self.python} -c 'import time; print(time.time())'")
        with asked:
            said, now = asked.stdout.readline(), time.time()
        if not said.strip():
            raise GuestError("The machine did not say what time it is")
        return float(said) - now

    @contextmanager
    def _written_to(self, log: IO[bytes] | None) -> Iterator[int]:
        """Where a command's output goes: a pipe whose lines reach ``log`` without the secrets. What a
        program that it left running prints after the command's end is read, as that one would stop
        otherwise, and not kept."""
        if log is None:
            yield subprocess.PIPE
            return
        read, write = os.pipe()
        ended = Event()

        def copy() -> None:
            with open(read, "rb") as lines:
                for line in lines:
                    if not ended.is_set():
                        log.write(self._without_secrets(line))
                        log.flush()

        copying = Thread(target=copy, daemon=True)
        copying.start()
        try:
            yield write
        finally:
            os.close(write)
            copying.join(_LAST_WORDS_S)
            ended.set()

    def put(self, source: Path | str, target: str) -> None:
        """Copy a file to ``target``, or what a folder holds into the folder ``target``."""
        source, place = Path(source), quoted(target)
        if not source.is_dir():
            self.run(f'mkdir -p "$(dirname {place})" && cat > {place}', stdin=source.read_bytes())
            return
        packed = pack_dir_to_bytes(source).getvalue()
        self.run(f"mkdir -p {place} && tar -C {place} -xf -", stdin=packed, timeout=300)

    def read(self, path: str) -> bytes:
        """What the file at ``path`` holds."""
        return self.run(f"cat {quoted(path)}", timeout=300).stdout

    def get(self, source: str, target: Path | str) -> None:
        """Copy a file to ``target``, or what a folder holds into the folder ``target``, without its
        links to an absolute path or out of the folder."""
        target, place = Path(target), quoted(source)
        if self.run(f"test -d {place}", check=False).returncode:
            data = self.read(source)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            return
        packed = self.run(f"tar -C {place} {self._tar_options} -cf - .", timeout=300)
        extract_dir_from_bytes(packed.stdout, target)
