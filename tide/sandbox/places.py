"""Where a task folder is played: ``linux``, on this computer, in tide's sandbox or in the virtual machine
that the task names (``computer`` in its desktop.yaml); ``windows``, in a virtual machine with Windows on this
computer; ``mac:HOST``, in one with macOS on that Mac; or, where tide itself runs on a Mac, ``mac``, in one on this
computer.

The word goes as it is through launch files, Harbor's options and results, and is read here alone. For a
machine of another kind write its class (machine.py) and give it a name in PLACES; what makes and runs an
episode asks the machine.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Callable, Iterable
from typing import TYPE_CHECKING, NamedTuple

from tide.sandbox import watch

if TYPE_CHECKING:
    from tide.sandbox.machine import Machine
    from tide.sandbox.watch import Watch
    from tide.tasks.folder import Task

HERE = "linux"  # and what a launch file or a result means that names no place
# This computer with its own system, where a job runs that names no other.
OWN = "mac" if sys.platform == "darwin" else HERE


class Room(NamedTuple):
    """What check_room asks of the computer on which episodes are played."""

    called: str  # in a sentence
    watch: Watch
    takes: tuple[float, float]  # by one machine: processors, and GB of memory


class Place(NamedTuple):
    called: str  # in a sentence, after "on"
    system: str  # of its desktops: linux, macos or windows (tasks/desktop.py load_desktop)
    # Makes the machine for an episode of a task, not started, from what stands after the colon. None where only a
    # product is played, which needs none of this kind (direct/guest.py).
    machine: Callable[[str, Task], Machine] | None
    # From the same, the tasks and the image that a product's machines are made from.
    room: Callable[[str, Iterable[Task], str | None], Room]
    image: str  # what `tide setup` makes for it, and its size, as what_to_set_up says them
    size: str
    # What stands after the colon; "" where nothing does, for a place on this computer.
    takes: str = ""


def _here(_: str, task: Task) -> Machine:
    if task.desktop.computer is not None:
        from tide.sandbox.linux_vm import LinuxVm

        return LinuxVm(task.desktop.computer, memory_mb=task.memory_mb, cpus=task.cpus)
    from tide.sandbox.linux_machine import LinuxMachine

    return LinuxMachine()


def _mac(host: str, task: Task) -> Machine:
    from tide.direct.mac_machine import MacMachine

    return MacMachine(host, task)


def _room_here(_: str, tasks: Iterable[Task], image: str | None) -> Room:
    brought = [task for task in tasks if task.desktop.computer is not None]
    takes = [(int(task.cpus), task.memory_mb / 1024) for task in brought]
    return Room("This computer", watch.here(), max(takes, default=watch.SANDBOX_TAKES))


def _room_on_mac(host: str, _: Iterable[Task], image: str | None) -> Room:
    from tide.direct.image import IMAGE, size
    from tide.direct.mac import mac_at
    from tide.direct.mac_guest import watched

    return Room(mac_at(host).called, watched(host), size(host, image or IMAGE))


def _room_for_windows(_: str, tasks: Iterable[Task], image: str | None) -> Room:
    from tide.direct.windows.guest import MEMORY_GB, PROCESSORS

    return Room("This computer", watch.here(), (PROCESSORS, MEMORY_GB))


PLACES = {
    HERE: Place(
        "Linux", "linux", _here, _room_here, "a Linux desktop", "0.7 GB to download, 1 GB of disk"
    ),
    "windows": Place(
        "Windows",
        "windows",
        None,
        _room_for_windows,
        "a virtual machine with Windows",
        "7 GB to download, 30 GB of disk, an x86-64 processor and KVM",
    ),
    "mac": Place(
        "a Mac",
        "macos",
        _mac,
        _room_on_mac,
        "a virtual machine with macOS",
        "24 GB to download, 60 GB of disk",
        takes="HOST",
    ),
}
# The systems beside macOS, and what is said of a product there.
ELSEWHERE = {
    place.system: f"on {place.called}" for place in PLACES.values() if place.system != "macos"
}


def has_sandbox() -> bool:
    """Whether this computer can have tide's Linux sandbox, and Apptainer, in which it runs."""
    return OWN == HERE


def place_named(word: str) -> Place:
    """The place that ``word`` names. ValueError when it names none."""
    kind, colon, which = word.partition(":")
    place = PLACES.get(kind)
    if (
        place is None
        or bool(colon) != bool(which)
        or not (place.takes if which else not place.takes or kind == OWN)
    ):
        here = (
            [kind for kind, place in PLACES.items() if not place.takes] if has_sandbox() else [OWN]
        )
        known = [*here, *(f"{kind}:{place.takes}" for kind, place in PLACES.items() if place.takes)]
        raise ValueError(f"No machine {word!r}: a task folder is played on {' or '.join(known)}")
    return place


def what_to_set_up() -> str:
    """What ``--env`` can name on this computer, each with what `tide setup` makes there and how large that is:
    nobody is to start a download of 24 GB, or of the wrong system, by a command that does not say so."""
    offers = []
    for kind, place in PLACES.items():
        if kind == OWN or (has_sandbox() and not place.takes):
            offers.append((kind, "this computer", place))
        if place.takes:
            offers.append(
                (f"{kind}:{place.takes}", f"the Mac that SSH knows as {place.takes}", place)
            )
    wide = max(len(word) for word, _, _ in offers)
    lines = [
        f"  tide setup --env {word:<{wide}}  {place.image} on {where}: {place.size}"
        for word, where, place in offers
    ]
    return "\n".join(
        [
            "Which desktop? Nothing is downloaded until you say:",
            "",
            *lines,
            "",
            "To test an application, add --agent with its name (`tide list` has them), such as --agent lighten.",
        ]
    )


def place_of(env: str | None) -> str:
    """The word for the place that ``--env`` names: this computer without it, and on a Mac also for ``mac``.
    Elsewhere a Mac that is always the same can be named once, in TIDE_MAC, and is ``mac`` from then on."""
    if env is None:
        return OWN
    if env in ELSEWHERE and not has_sandbox():
        what = "Linux desktop" if env == HERE else "virtual machine with Windows"
        raise ValueError(
            f"tide's {what} runs on a computer with Linux, and this is a Mac, where a task is played on "
            "macOS: --env mac"
        )
    if env == "mac" and has_sandbox():
        if not (host := os.environ.get("TIDE_MAC")):
            raise ValueError(
                "Which Mac? --env mac:HOST, as SSH knows it, or set TIDE_MAC to HOST once"
            )
        env = f"mac:{host}"
    place_named(env)
    return env


def check_room(
    word: str, at_once: int, tasks: Iterable[Task] = (), *, image: str | None = None
) -> None:
    """ValueError when the computer on which ``tasks`` are played at the place ``word`` names, so many episodes
    ``at_once``, has too little free now for true results. On a Mac each is a machine made from ``image``."""
    watch.check_room(*place_named(word).room(word.partition(":")[2], tasks, image), at_once)


def check_connects(word: str) -> None:
    """ValueError when no agent that connects to tide, and no person, can play at the place ``word`` names."""
    if (place := place_named(word)).machine is None:
        raise ValueError(
            f"On {place.called} only an agent that lives in the machine plays so far (tide list says which): tide "
            "cannot show the screen there yet to one that connects, or to a person"
        )


def machine_at(word: str, task: Task) -> Machine:
    """The machine for an episode of ``task`` at the place ``word`` names, not started. ValueError where there is
    none for whoever plays through tide."""
    check_connects(word)
    return place_named(word).machine(word.partition(":")[2], task)
