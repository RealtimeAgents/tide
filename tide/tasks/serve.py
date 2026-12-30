"""A task's own page in Chrome, and its server, which runs for one episode, on tide's computer or in a
Linux image: the ``serve`` of a desktop.yaml.

    serve:
      command: [uv, run, server.py]
      begin: /begin

``command`` starts in the folder of the desktop.yaml that names it, with

    TIDE_PORT   the port of 127.0.0.1 to listen at
    TIDE_KEY    what tide shows to be told more than the page is
    TIDE_TASK   the task's folder, for a server that several tasks share

With ``image``, a definition file of Apptainer's, the command runs in the image that is built from it,
beside the machine with the browser: what a page asks for sixty times a second must be near it.

    serve:
      image: ../game.def
      command: [python3, /opt/game/serve.py]
      begin: /begin

The %files of the definition start from the folder it lies in. In the image the command finds copies of
the two folders and only the variables above and the image's own. It listens at 127.0.0.1 there, too. A
Mac builds the image for its own processor, and gives the page an address that is not localhost, so
that Chrome does not take it for a secure one.

The agent's machine reaches the whole server, with whatever runs there and not with Chrome alone. What
only tide may ask, such as how it stands with the task or what is still to come, the server gives only
for the header ``Authorization: Bearer TIDE_KEY``, and denies otherwise.

Before anything is shown tide posts ``{"seed": 42}`` to ``begin``, with the key. The same seed makes the
same world. The server answers with a JSON object: ``path``, the page's; ``seed``, when it uses it;
and whatever its grade wants to know. In place of ``path`` it can give ``page``, a whole address, where another
program of this computer serves it, such as an application in a container: one that knows its own address and
works only there. Every page of that site is the task's then. The machine has to share this computer's network,
as tide's Linux sandbox does for whoever plays through tide. From then on the world stands at its first moment, and takes nothing
from the page, until the grade starts it, in heard(). The server holds the state, not the page, which may
be loaded anew at any time.
"""

from __future__ import annotations

import os
import secrets
import shlex
import signal
import socket
import subprocess
import tempfile
import time
from collections.abc import Iterator, Sequence
from contextlib import AbstractContextManager, ExitStack, contextmanager, suppress
from pathlib import Path
from typing import TYPE_CHECKING, Protocol
from urllib.parse import urlsplit

import requests
from pydantic import BaseModel, ConfigDict, Field

from tide.sandbox.apptainer import Container, ImageSpec, build_image, recipe, state_folder

if TYPE_CHECKING:
    from tide.direct.mac_guest import MacGuest

START_S = 120  # to listen, the first time after fetching its packages
BEGIN_S = 480  # to begin: an application that is put back as it was can take minutes


class Serve(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    image: str | None = None  # from the folder of the desktop.yaml
    command: tuple[str, ...] = Field(min_length=1)
    begin: str = Field(pattern="^/")


class Place(Protocol):
    """Where a server runs."""

    port: int  # of 127.0.0.1 there, for it to listen at
    address: str  # of that port, for this computer

    def bring(self, folder: Path) -> str:
        """The folder there that has what ``folder`` has here, by the same name."""

    def command(self, args: Sequence[str]) -> list[str]:
        """What to run here so that ``args`` run there, with the input and output of this."""

    def lent(self) -> AbstractContextManager[tuple[str, subprocess.Popen]]:
        """The address for the machine with the browser, and what keeps the way to it."""


class _Here:
    """This computer."""

    def __init__(self, machine: MacGuest):
        self.port, self._machine = free_port(), machine
        self.address = f"http://127.0.0.1:{self.port}"

    def bring(self, folder: Path) -> str:
        return str(folder)

    def command(self, args: Sequence[str]) -> list[str]:
        return list(args)

    def lent(self) -> AbstractContextManager[tuple[str, subprocess.Popen]]:
        return self._machine.lent(self.port)


class _InContainer(_Here):
    """A container on this computer, whose network it shares."""

    def __init__(self, machine: MacGuest):
        super().__init__(machine)
        self.container = Container(f"tide-serve-{self.port}", state_folder())

    def bring(self, folder: Path) -> str:
        there = f"/home/user/{folder.name}"
        self.container.run(["mkdir", there]).check_returncode()
        self.container.put(folder, there)
        return there

    def command(self, args: Sequence[str]) -> list[str]:
        return self.container.command(args)


@contextmanager
def in_container(
    image: ImageSpec, machine: MacGuest, *, lives_s: int | None = None
) -> Iterator[Place]:
    """The place for ``image`` beside a ``machine`` that is on this computer itself. With ``lives_s`` it is
    gone after so many seconds, also when tide is."""
    place = _InContainer(machine)
    place.container.start(build_image(image), lives_s=lives_s)
    try:
        yield place
    finally:
        place.container.stop()


class Server:
    """A task's server while an episode lasts. The grade asks it, and finds in ``begun`` what it answered
    to ``begin`` and in ``page`` the address of its page, as the machine with the screen reaches it: that of the
    whole site where another program serves it. ``opens`` is where its window begins."""

    def __init__(self, serve: Serve, folder: Path, task: Path, seed: int, machine: MacGuest):
        self._used, self._key = ExitStack(), secrets.token_hex(16)
        try:
            if serve.image is None:
                place = _Here(machine)
            else:
                place = self._used.enter_context(machine.beside(recipe(folder / serve.image)))
            self._address = place.address
            self._start(place, serve.command, folder, task)
            self.begun = self._ask(serve.begin, {"seed": seed}, BEGIN_S)
            there, self._way = self._used.enter_context(place.lent())
            if "page" not in self.begun:
                self.opens = self.page = there + self.begun["path"]
                return
            if there != f"http://localhost:{place.port}":  # its ports are others there
                raise RuntimeError(
                    f"{task.name} is played on an application of this computer's, at {self.begun['page']}, "
                    "which only a machine on this computer's own network reaches: play it with tide run, "
                    "serve, human or plays on Linux"
                )
            self.opens = self.begun["page"]
            site = urlsplit(self.opens)
            self.page = f"{site.scheme}://{site.netloc}/"
        except BaseException:
            self.close()
            raise

    def ask(self, path: str, body: dict | None = None) -> dict:
        """What the server answers to tide at ``path``, a GET or with ``body`` a POST."""
        return self._ask(path, body, 8)

    def _ask(self, path: str, body: dict | None, seconds: float) -> dict:
        answer = requests.request(
            "GET" if body is None else "POST",
            self._address + path,
            json=body,
            headers={"Authorization": f"Bearer {self._key}"},
            timeout=seconds,
        )
        answer.raise_for_status()
        return answer.json()

    # ---- for tide --------------------------------------------------------------------------------
    def reachable(self) -> bool:
        """Whether the machine's way to it still stands."""
        return self._way.poll() is None

    def close(self) -> None:
        self._used.close()

    def _start(self, place: Place, command: Sequence[str], folder: Path, task: Path) -> None:
        its_task = place.bring(task)
        if folder.is_relative_to(task):
            there = f"{its_task}/{folder.relative_to(task)}"
        else:
            there = place.bring(folder)
        given = {"TIDE_PORT": str(place.port), "TIDE_TASK": its_task, "TIDE_KEY": self._key}
        said = self._used.enter_context(tempfile.TemporaryFile())  # noqa: SIM115
        server = subprocess.Popen(
            place.command(
                ["sh", "-c", f". /dev/stdin; cd {shlex.quote(there)} && exec {shlex.join(command)}"]
            ),
            stdin=subprocess.PIPE,
            stdout=said,
            stderr=subprocess.STDOUT,
            start_new_session=True,  # with what it starts: uv runs the server as a child
        )
        self._used.callback(_stop, server)
        # Through its input: a command line can be read by anyone on its computer.
        with suppress(BrokenPipeError), server.stdin as variables:
            variables.write(
                "".join(f"export {k}={shlex.quote(v)}\n" for k, v in given.items()).encode()
            )
        deadline = time.monotonic() + START_S
        while True:
            with suppress(requests.ConnectionError):
                requests.get(self._address, timeout=8, allow_redirects=False)
                return
            if server.poll() is not None or time.monotonic() > deadline:
                said.seek(0)
                printed = said.read().decode(errors="replace").strip()
                raise RuntimeError(f"The task's server did not start: {printed[-2000:]}")
            time.sleep(0.1)


def free_port() -> int:
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        return free.getsockname()[1]


def _stop(server: subprocess.Popen) -> None:
    # macOS refuses a signal to a group in which all have ended.
    with suppress(ProcessLookupError, PermissionError):
        os.killpg(server.pid, signal.SIGTERM)
    server.wait(10)
