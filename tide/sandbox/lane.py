"""A lane: the place on this computer where one episode runs beside others.

The lanes share the computer's network, so each has ports of its own: lane N's lie N x LANE_STRIDE
above the base ports. ``Lane`` says what a lane has; ``take_lane`` finds one that nobody uses, and
gives the socket that keeps it taken. What a machine needs on the lane, such as the desktop's
container and display, the machine works out itself (linux_machine.py).
"""

from __future__ import annotations

import errno
import os
import socket
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass, field
from functools import cache
from itertools import groupby
from pathlib import Path

from tide.sandbox.apptainer import Container, state_folder

LANE_STRIDE = 1000
# The base ports of each lane's own services, by name.
LANE_PORTS = {
    "GUEST_AGENT_PORT": 6010,
    "VNC_PORT": 6011,
    "NOVNC_PORT": 6012,
    "LANE_LOCK": 6013,  # listened on for as long as the lane is taken
    "TIDE_TASK_PORT": 6014,
    # The interface an external agent connects to (tide/interface/server.py).
    "INTERFACE_PORT": 6015,
    # The debugging port of the Chrome a task folder's desktop has (sandbox/linux_desktop.py).
    "CHROME_PORT": 6016,
}
# The local ports the system hands outgoing connections (the kernel's ephemeral range): where Linux says them,
# and macOS by a command.
EPHEMERAL_PORTS = Path("/proc/sys/net/ipv4/ip_local_port_range")
_ON_MACOS = ("sysctl", "-n", "net.inet.ip.portrange.first", "net.inet.ip.portrange.last")


@dataclass(frozen=True)
class Lane:
    number: int
    # Where its containers keep their files while they run.
    folder: Path = field(default_factory=state_folder)

    def port(self, base: int) -> int:
        return base + self.number * LANE_STRIDE

    @property
    def interface_port(self) -> int:
        return self.port(LANE_PORTS["INTERFACE_PORT"])

    @property
    def task_container(self) -> Container:
        """For a service of the task's own. tide stops it after the episode."""
        return Container(f"tide-task-L{self.number}", self.folder)

    def set_task_variables(self) -> None:
        """Tell the task packages their lane, in the variables they read when a task is loaded and
        provisioned. For the process that runs the episode, before it loads the task."""
        os.environ["TASK_PORT_OFFSET"] = str(self.port(0))
        os.environ["TIDE_TASK_CONTAINER"] = self.task_container.name
        os.environ["TIDE_TASK_PORT"] = str(self.port(LANE_PORTS["TIDE_TASK_PORT"]))


def isolated_task_port(base_port: int) -> int:
    """The port on this process's lane of a base port that a task package declares."""
    return base_port + int(os.environ.get("TASK_PORT_OFFSET", "0"))


def take_lane(
    number: int | None = None, task_ports: Mapping[int, str] | None = None
) -> tuple[Lane, socket.socket]:
    """Take lane ``number``, or without one the first from 1 up that is free. The lane stays taken
    until every process that has the returned socket has closed it or ended: hand it to the
    episode's process, so that the lane is taken for as long as the episode runs.

    A lane is free when nothing on this computer, of whichever user, listens on one of its ports.
    ``task_ports`` are the base ports that the installed task packages use besides (catalog.py
    task_ports). ValueError for a lane that can never be used here, RuntimeError when it, or every
    lane, is busy."""
    task_ports = task_ports or {}
    if number is not None:
        check_lane(number, task_ports)
        try:
            return _take(number, task_ports)
        except _Busy as busy:
            raise RuntimeError(
                f"Lane {number} is busy: something listens on port {busy.port}; "
                "leave out --ek lane to take a free one"
            ) from None
    lanes = [free for free in usable_lanes(task_ports) if free >= 1]
    if not lanes:
        raise RuntimeError(f"This computer has no lane to run in: {_conflict(1, task_ports)}")
    for free in lanes:
        try:
            return _take(free, task_ports)
        except _Busy:
            continue
    raise RuntimeError("No free lane; stop another run or lower -n")


class _Busy(Exception):
    def __init__(self, port: int):
        self.port = port


def _take(number: int, task_ports: Mapping[int, str]) -> tuple[Lane, socket.socket]:
    lane = Lane(number)
    # First, so that of two that try one lane only one goes on.
    lock = _listen(lane.port(LANE_PORTS["LANE_LOCK"]))
    try:
        for base in (*LANE_PORTS.values(), *task_ports):
            if base != LANE_PORTS["LANE_LOCK"]:
                _listen(lane.port(base)).close()
    except _Busy:
        lock.close()
        raise
    return lane, lock


def _listen(port: int) -> socket.socket:
    try:
        return socket.create_server(("127.0.0.1", port))
    except OSError as exc:
        if exc.errno != errno.EADDRINUSE:
            raise
        raise _Busy(port) from None


def check_lane(number: int, task_ports: Mapping[int, str]) -> None:
    """Refuse lane ``number`` (ValueError), naming the port that rules it out and the usable lanes,
    unless each of its ports is at most 65535 and outside the host's ephemeral range. The lanes
    share the host's network, whose outgoing connections (screenshots, CDP, model requests) take
    their local ports from that range and may hold a lane's port when its service starts: tide's
    own services then fail to bind, and Chrome, its debugging port held on 127.0.0.1, listens on
    [::1] alone."""
    conflict = _conflict(number, task_ports)
    if conflict is None:
        return
    runs = groupby(enumerate(usable_lanes(task_ports)), key=lambda pair: pair[1] - pair[0])
    spans = [[usable for _, usable in run] for _, run in runs]
    usable = ", ".join(str(s[0]) if len(s) == 1 else f"{s[0]}-{s[-1]}" for s in spans)
    raise ValueError(
        f"Lane {number} cannot be used: {conflict}. Usable lanes on this host: {usable or 'none'}"
    )


def usable_lanes(task_ports: Mapping[int, str]) -> list[int]:
    """The lanes check_lane takes, in order."""
    return [n for n in range(65536 // LANE_STRIDE) if _conflict(n, task_ports) is None]


def _conflict(number: int, task_ports: Mapping[int, str]) -> str | None:
    """Why check_lane refuses lane ``number``, or None."""
    if number < 0:
        return "lanes count from 0"
    low, high, where = _ephemeral_ports()
    own = {port: f"tide's lane port {name}" for name, port in LANE_PORTS.items()}
    for base, whose in sorted({**own, **task_ports}.items()):
        port = base + number * LANE_STRIDE
        if port > 65535:
            return f"{whose} would be {port}, past 65535"
        if low <= port <= high:
            return (
                f"{whose} would be {port}, inside this host's ephemeral port range {low}-{high} "
                f"({where}), from which outgoing connections take their local ports"
            )
    return None


def _ephemeral_ports() -> tuple[int, int, str]:
    """The first and the last, and where the system says them."""
    if EPHEMERAL_PORTS.exists():
        said, where = EPHEMERAL_PORTS.read_text(), str(EPHEMERAL_PORTS)
    else:
        said, where = _said_by_macos(), " ".join(_ON_MACOS)
    low, high = map(int, said.split())
    return low, high, where


@cache
def _said_by_macos() -> str:
    return subprocess.run(_ON_MACOS, capture_output=True, text=True, check=True).stdout
