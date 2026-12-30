"""The stage of an episode, set up the same way on every machine: the documents and windows that a task's
desktop.yaml names, the task's server and its page. What a grade asks of the desktop is answered here,
too (Stage in grade.py says what it can ask).

What only an operating system can do is behind ``System``: the Mac's is in direct/desktop.py, the Linux
sandbox's in sandbox/linux_desktop.py, that of Windows in direct/windows/desktop.py.
"""

from __future__ import annotations

import hashlib
import shlex
from abc import ABC, abstractmethod
from collections.abc import Collection, Iterable, Iterator, Sequence
from contextlib import ExitStack, closing, contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Any

from tide.entity.config import DEFAULT_TASK_SEED
from tide.tasks.chrome import Chrome
from tide.tasks.conversation import EpisodeBroken
from tide.tasks.desktop import Desktop, Running, VisibleWindow, Window
from tide.tasks.grade import Stage
from tide.tasks.serve import Server

if TYPE_CHECKING:
    from tide.tasks.folder import Task


class System(ABC):
    """How one operating system starts applications, opens windows and says which there are.

    A window is a dict: ``id``; ``pid`` and ``program``, the process it belongs to and the path of what
    runs there; ``app``, the application's name; ``title``; ``visible``, on the screen, also behind
    others; and ``at``: left, top, width and height."""

    machine: Any  # run, read and put, as Stage has them, and forward, lent and beside for tide
    chrome_port: int  # at which Chrome can be read on it
    page: Window  # the window of a task's own page where no other is written, but for the address

    @abstractmethod
    def prepare(self, script: Path) -> None:
        """Run the ``prepare`` of a desktop.yaml."""

    @abstractmethod
    def start(self, application: Running) -> None:
        """Start one that shows no window."""

    @abstractmethod
    def open(self, windows: Sequence[Window]) -> tuple[list[int], list[dict]]:
        """Open ``windows``, the first of them in front, each as it is written. Their ids, in that
        order, and then all windows there are, the front one first."""

    @abstractmethod
    def windows(self) -> list[dict]:
        """All windows there are, the front one first."""

    @abstractmethod
    def still_open(self, ids: list[int]) -> Collection[int]:
        """Those of ``ids`` that were not closed, wherever they are now."""


@contextmanager
def set_stage(
    task: Task, system: System, product: Iterable[str] = (), *, seed: int = DEFAULT_TASK_SEED
) -> Iterator[Stage]:
    """Make the task's desktop on the machine, with its server, which gets ``seed``, for one episode.
    The windows of ``product``, applications by their paths, are no part of it, then and later."""
    desktop, server, windows = task.desktop, None, task.desktop.windows
    with ExitStack() as used:
        if desktop.serve is not None:
            server = used.enter_context(
                closing(Server(*desktop.serve, task.folder, seed, system.machine))
            )
            windows = desktop.windows_with(system.page.model_copy(update={"open": server.opens}))
        standing = _stand(desktop, windows, system, product)
        # Now, so that the first look does not wait for the way to it.
        chrome = used.enter_context(closing(Chrome(system.machine, system.chrome_port)))
        if server is not None:
            chrome.wait_for(server.page)
            front = next((one for one in windows if not one.minimised), None)
            if front is not None and front.open == server.opens:
                chrome.give_keyboard(server.page)
        yield Stage(system.machine, standing, chrome, server)


def _stand(
    desktop: Desktop, windows: Sequence[Window], system: System, product: Iterable[str]
) -> StandingDesktop:
    """``windows``: those of the ``desktop`` and the one of its page."""
    for target, source in desktop.files.items():
        system.machine.put(source, target)
    for script in desktop.prepare:
        system.prepare(script)
    for one in desktop.running:
        system.start(one)
    opened, there = system.open(windows)
    # In their order; the product may have a window of its own between them.
    shown = [w["id"] for w in there if w["visible"] and w["id"] in opened]
    meant = [i for i, w in zip(opened, windows, strict=True) if not w.minimised]
    if shown != meant:
        seen = ", ".join(f"{w['app']} {w['title']!r}" for w in there if w["visible"])
        raise EpisodeBroken(f"The desktop does not stand as desktop.yaml says; it shows {seen}")
    others = {w["pid"] for w in there if w["id"] not in opened}
    ours = {w["pid"] for w in there if w["id"] in opened}
    return StandingDesktop(
        desktop,
        system,
        dict(zip(opened, windows, strict=True)),
        others - ours,
        product,
    )


class StandingDesktop:
    """The desktop of an episode, for the task's grade."""

    def __init__(
        self,
        desktop: Desktop,
        system: System,
        windows: dict[int, Window],
        others: Collection[int] = (),
        product: Iterable[str] = (),
    ):
        self._desktop, self._system, self._windows = desktop, system, windows
        self._others = others  # processes that had a window beside these at the start
        self._product = tuple(product)

    def visible_windows(self) -> list[VisibleWindow]:
        """The windows on the screen now, the front one first, without the product's own."""
        return [
            VisibleWindow(
                self._windows[w["id"]].name if w["id"] in self._windows else None,
                w["app"],
                w["title"],
                tuple(w["at"]),
            )
            for w in self._system.windows()
            if w["visible"]
            and (w["id"] in self._windows or not self.of_product(w["pid"], w["program"]))
        ]

    def of_product(self, pid: int, program: str) -> bool:
        """Whether this process, which runs the file ``program``, is the product's. One that had a
        window beside the desktop's when that stood counts as such."""
        return pid in self._others or any(
            program == one or program.startswith(f"{one}/") for one in self._product
        )

    def closed_windows(self) -> list[str]:
        """The windows it began with that are gone, by application. One that is minimised, hidden, in
        full screen or behind another tab is not. The one of the task's page is not among them: what
        counts there is the page, which can be in another window by now."""
        ours = {n: w for n, w in self._windows.items() if w in self._desktop.windows}
        if not ours:
            return []
        there = self._system.still_open(list(ours))
        return [window.app for number, window in ours.items() if number not in there]

    def changed_files(self) -> list[str]:
        """The files it began with that are gone or have another content."""
        changed = []
        for target, source in self._desktop.files.items():
            done = self._system.machine.run(f"shasum -a 256 {quoted(target)}", check=False)
            if done.stdout.split()[:1] != [
                hashlib.sha256(source.read_bytes()).hexdigest().encode()
            ]:
                changed.append(target)
        return changed


def quoted(path: str) -> str:
    """For a shell line on the machine; ``~/`` is the home of its user."""
    return f"~/{shlex.quote(path[2:])}" if path.startswith("~/") else shlex.quote(path)
