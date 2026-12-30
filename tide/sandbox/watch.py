"""How a machine fares while somebody plays on it: whether its processors and its memory last, and whether it
stands still. A slow computer changes a score in real time, and nobody sees it in the score.

Run as a program on the machine it prints a line of JSON a second. It needs nothing but Python there. It looks
at the clock every 10 ms: a machine that is only busy still wakes it within some milliseconds, and one that
stands still wakes it as much later as it stood. A virtual machine whose own clock stood as well does not
notice; that shows here, where the lines are read (``longest_stop_s``).
"""

from __future__ import annotations

import ctypes
import json
import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from contextlib import suppress
from itertools import pairwise
from threading import Thread

LOOK_S = 0.01
FULL = 0.95  # of all its processors together, over a second
# An episode in which the machine stood still for longer says nothing about who played it.
LONGEST_STOP_S = 5.0
# What an evaluation calls that of the computer, and that of a virtual machine on it.
LOADS = ("computer_load", "machine_load")
# What one sandbox takes: a game in it took 0.9 processors at most in nineteen seconds of twenty, and 1.4 GB.
SANDBOX_TAKES = (2, 3)
# So long a computer is looked at before a job.
_FIRST_S = 3


class Watch:
    """What the program says that ``process`` runs, or another that prints such lines, from now until ``end``."""

    def __init__(self, process: subprocess.Popen[bytes]):
        self._process = process
        self._lines: list[tuple[float, dict]] = []  # when each came, by the clock here
        self._reads = Thread(target=self._read, daemon=True)
        self._reads.start()

    def _read(self) -> None:
        for line in self._process.stdout:
            with suppress(ValueError):  # the last one may be cut off
                self._lines.append((time.monotonic(), json.loads(line)))

    def first(self, count: int, *, within_s: float = 20) -> list[dict]:
        """The first ``count`` lines, or those there are after ``within_s`` seconds."""
        until = time.monotonic() + within_s
        while len(self._lines) < count and self._reads.is_alive() and time.monotonic() < until:
            time.sleep(0.1)
        return [line for _, line in self._lines[:count]]

    def end(self) -> dict:
        """See ``summary``; {} when nothing was said."""
        with suppress(ProcessLookupError):
            if os.getpgid(self._process.pid) == self._process.pid:
                os.killpg(self._process.pid, signal.SIGTERM)  # and all that it started
            else:
                self._process.terminate()
        self._reads.join(timeout=5)
        return summary(list(self._lines))


class Load:
    """How whatever an episode runs on fares, from now until ``end``: the ``computer``, and the ``machine`` where
    that is a virtual one on it."""

    def __init__(self, computer: Watch, machine: Watch | None = None):
        self._watches = dict(zip(LOADS, (computer, machine), strict=True))

    def end(self) -> dict[str, dict]:
        return {name: watch.end() for name, watch in self._watches.items() if watch is not None}


def here() -> Watch:
    command = [sys.executable, "-I", __file__]
    return Watch(subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE))


# No computer is ever quite idle: of the processors that are wanted, how much has to be free. Else one that has just
# as many as it needs would never do.
_IDLE = 0.85


def check_room(name: str, watch: Watch, takes: tuple[float, float], at_once: int) -> None:
    """ValueError unless the computer that ``watch`` looks at has room now for as many machines ``at_once``,
    each of which ``takes`` so many processors and GB of memory. ``name`` is what a sentence calls it."""
    seen = watch.first(_FIRST_S)
    watch.end()
    if not seen:
        raise ValueError(f"{name} does not say how busy it is")
    processors = seen[0]["processors"] * (1 - sum(line["busy"] for line in seen) / len(seen))
    memory = min(line["memory_gb"] for line in seen)
    wanted = [at_once * one for one in takes]
    if processors < _IDLE * wanted[0] or memory < wanted[1]:
        episodes = "one episode needs" if at_once == 1 else f"{at_once} episodes at a time need"
        fewer = "" if at_once == 1 else ", or play fewer at a time (-n)"
        raise ValueError(
            f"{name} is too busy for a true result. Free now: {processors:.1f} of its "
            f"{seen[0]['processors']} processors and {memory:.1f} GB of memory; {episodes} "
            f"{wanted[0]:g} and {wanted[1]:g} GB. End other programs there{fewer}"
        )


def stood_still(loads: Mapping[str, dict]) -> str | None:
    """Why an episode with these ``loads`` (Load) does not count; None when it does."""
    longest = max((load.get("longest_stop_s", 0) for load in loads.values()), default=0)
    return f"The machine stood still for {longest:.1f} s" if longest > LONGEST_STOP_S else None


def worst(loads: Iterable[dict]) -> dict:
    """The ``loads`` (summary) of several machines, or of one in several episodes, as one: of each number the one that
    says the most against the result. {} when there is none."""
    against = {"full_s": max, "least_memory_gb": min, "longest_stop_s": max}
    said = list(loads)
    return {
        name: take(load[name] for load in said if name in load)
        for name, take in against.items()
        if any(name in load for load in said)
    }


def summary(lines: Sequence[tuple[float, dict]]) -> dict:
    """What the ``lines`` say, each with the time it came: the ``processors``, for how many seconds they were
    all taken (``full_s``) and the least memory there was left, in GB; and the longest time the machine stood
    still, where the lines tell how late it woke."""
    said = [line for _, line in lines]
    if not said:
        return {}
    told = {
        "processors": said[0]["processors"],
        "full_s": sum(line["busy"] >= FULL for line in said),
        "least_memory_gb": round(min(line["memory_gb"] for line in said), 1),
    }
    if "late_s" in said[0]:
        noticed = max(line["late_s"] for line in said)
        told["longest_stop_s"] = round(max(noticed, _unnoticed_s(lines)), 2)
    return told


def _unnoticed_s(lines: Sequence[tuple[float, dict]]) -> float:
    """The longest stop in which the machine's clock stood, too. From then on it is behind for good, while a
    connection that only stalled brings its lines all at once, and the clocks agree again."""
    behind = [here - line["at_s"] for here, line in lines]
    for i in range(len(behind) - 2, -1, -1):
        behind[i] = min(behind[i], behind[i + 1])
    return max((later - now for now, later in pairwise(behind)), default=0.0)


# ---- on the machine ------------------------------------------------------------------------------
def _linux() -> tuple[int, int, float]:
    with open("/proc/stat") as stat:
        spent = [int(number) for number in stat.readline().split()[1:9]]
    with open("/proc/meminfo") as memory:
        left = next(int(line.split()[1]) for line in memory if line.startswith("MemAvailable"))
    # Whatever waits for the disk leaves its processor free.
    return sum(spent), spent[3] + spent[4], left / 1e6


def _macos() -> Callable[[], tuple[int, int, float]]:
    system = ctypes.CDLL(None)
    system.mach_host_self.restype = ctypes.c_uint
    host = system.mach_host_self()

    def number(name: bytes, kind: type) -> int:
        value, size = kind(), ctypes.c_size_t(ctypes.sizeof(kind))
        if system.sysctlbyname(name, ctypes.byref(value), ctypes.byref(size), None, 0):
            raise OSError(f"macOS does not say its {name.decode()}")
        return value.value

    whole = number(b"hw.memsize", ctypes.c_uint64)

    def look() -> tuple[int, int, float]:
        ticks, count = (ctypes.c_uint * 4)(), ctypes.c_uint(4)
        if system.host_statistics(host, 3, ticks, ctypes.byref(count)):  # HOST_CPU_LOAD_INFO
            raise OSError("macOS does not say how busy it is")
        left = whole * number(b"kern.memorystatus_level", ctypes.c_uint) / 100  # in percent
        return sum(ticks), ticks[2], left / 1e9

    return look


def _windows() -> tuple[int, int, float]:
    kernel = ctypes.windll.kernel32
    idle, system, user = (ctypes.c_ulonglong() for _ in range(3))
    kernel.GetSystemTimes(ctypes.byref(idle), ctypes.byref(system), ctypes.byref(user))
    # MEMORYSTATUSEX: its length, all the memory, what is free of it, and more.
    memory = (ctypes.c_ulonglong * 8)()
    memory[0] = ctypes.sizeof(memory)
    kernel.GlobalMemoryStatusEx(ctypes.byref(memory))
    # The system's time has the idle one in it.
    return system.value + user.value, idle.value, memory[2] / 1e9


def main() -> None:
    look = _macos() if sys.platform == "darwin" else _windows if os.name == "nt" else _linux
    total, idle, _ = look()
    while True:
        late, second = 0.0, time.monotonic() + 1
        while (before := time.monotonic()) < second:
            time.sleep(LOOK_S)
            late = max(late, time.monotonic() - before - LOOK_S)
        (total_before, idle_before), (total, idle, memory) = (total, idle), look()
        taken = 1 - (idle - idle_before) / max(1, total - total_before)
        line = {
            "at_s": time.monotonic(),
            "processors": os.cpu_count(),
            "busy": round(taken, 3),
            "memory_gb": round(memory, 2),
            "late_s": round(late, 3),
        }
        print(json.dumps(line), flush=True)


if __name__ == "__main__":
    main()
