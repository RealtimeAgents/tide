from __future__ import annotations

# Clock
"""The time of one episode. Framework code reads the time and waits only through a Clock, except
in the files pyproject.toml exempts from the clock rule (TID251) and on lines marked
``# noqa: TID251``; the timeouts it gives sockets, locks and HTTP requests are real seconds
(sandbox/budget.py).

An episode has two clocks. The semantic clock is world time: deadlines, the
frame grid and action timing read it. The operational clock times watchdogs, retry backoff,
request pacing and the timestamps in records. On the wall clock both are one real clock. Under the
token clock and in pause mode the semantic clock is the environment's frame counter
(FrameClock), which only the environment advances, and the operational clock is real time. Under a
world tempo the semantic clock is real time scaled by it (ScaledClock).

The interface follows .NET's TimeProvider: reads (wall time and monotonic time), a blocking sleep,
a wait with a timeout for another thread's Event, timers, and waits on an event loop the
clock made. A Clock also starts the threads that wait on it and makes their event loops, so that a
test clock can tell when every one of them is waiting and only then move time on.
"""

import asyncio
import threading
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Protocol, TypeVar

T = TypeVar("T")


class Clock(Protocol):
    def time(self) -> float:
        """Wall time, Unix seconds."""

    def time_ns(self) -> int: ...

    def monotonic(self) -> float:
        """Seconds on a clock that never goes back; only differences mean anything."""

    def monotonic_ns(self) -> int: ...

    def sleep(self, seconds: float) -> None: ...

    def event(self) -> threading.Event:
        """An Event that wait() can wait for."""

    def wait(self, waitable: threading.Event, timeout: float | None) -> bool:
        """Block until ``waitable``, an Event from event(), is set or ``timeout`` seconds pass; True
        when it is set."""

    def timer(self, delay: float, callback: Callable[[], object]):
        """Run ``callback`` on its own thread after ``delay`` seconds; the started timer has
        cancel()."""

    def start_thread(self, target: Callable[[], object], *, name: str | None = None):
        """Start a daemon thread that runs ``target`` and may wait on this clock."""

    def new_event_loop(self) -> asyncio.AbstractEventLoop:
        """An event loop whose loop.time() is this clock's monotonic time."""

    async def wait_for(self, awaitable: Awaitable[T], timeout: float | None) -> T:
        """asyncio.wait_for on the running loop, which this clock made."""


class SystemClock:
    """Real time: each method is the standard-library call it stands for."""

    def time(self) -> float:
        return time.time()

    def time_ns(self) -> int:
        return time.time_ns()

    def monotonic(self) -> float:
        return time.monotonic()

    def monotonic_ns(self) -> int:
        return time.monotonic_ns()

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)

    def event(self) -> threading.Event:
        return threading.Event()

    def wait(self, waitable: threading.Event, timeout: float | None) -> bool:
        return waitable.wait(timeout)

    def timer(self, delay: float, callback: Callable[[], object]) -> threading.Timer:
        timer = threading.Timer(delay, callback)
        timer.daemon = True
        timer.start()
        return timer

    def start_thread(
        self, target: Callable[[], object], *, name: str | None = None
    ) -> threading.Thread:
        thread = threading.Thread(target=target, name=name, daemon=True)
        thread.start()
        return thread

    def new_event_loop(self) -> asyncio.AbstractEventLoop:
        return asyncio.new_event_loop()

    async def wait_for(self, awaitable: Awaitable[T], timeout: float | None) -> T:
        return await asyncio.wait_for(awaitable, timeout)


class FrameClock:
    """World time under the token clock and in pause mode: the frames the environment has
    advanced. Only the environment moves it (GuestEnvironment._advance_clock, for the kernel's
    shell's step_clock and a key tap's frame), so the world stands still while a model generates.
    It can only be read; nothing waits on it."""

    def __init__(self, fps: float):
        self.frame_seconds = 1.0 / fps
        self.frame = 0  # in environment ticks, fractional between whole ticks

    def monotonic(self) -> float:
        return self.frame * self.frame_seconds


class ScaledClock:
    """World time under a world tempo: from the anchor on, ``rate`` seconds of it pass in each
    second of ``base``. It takes and gives world seconds and waits base seconds, so the wall
    clock's rules run on it unchanged. Until it is anchored it reads ``base``."""

    def __init__(self, base: Clock, rate: float):
        self.base = base
        self.rate = rate
        self._origin: float | None = None

    def anchor(self, origin: float) -> None:
        """World time is ``base``'s at ``origin``, Unix seconds, and runs at ``rate`` from there."""
        self._origin = origin

    def of(self, base_time: float) -> float:
        """The world time, Unix seconds, at ``base_time`` on ``base``."""
        if self._origin is None:
            return base_time
        return self._origin + self.rate * (base_time - self._origin)

    def time(self) -> float:
        return self.of(self.base.time())

    def sleep(self, seconds: float) -> None:
        self.base.sleep(seconds / self.rate)

    def event(self) -> threading.Event:
        return self.base.event()

    def wait(self, waitable: threading.Event, timeout: float | None) -> bool:
        return self.base.wait(waitable, None if timeout is None else timeout / self.rate)

    def timer(self, delay: float, callback: Callable[[], object]):
        return self.base.timer(delay / self.rate, callback)


@dataclass(frozen=True)
class Clocks:
    semantic: Clock | FrameClock | ScaledClock
    operational: Clock

    def world(self, at: float) -> float:
        """The world's Unix time when the operational clock reads ``at``: on the wall clock that
        reading itself, scaled under a world tempo. Not for the token clock, whose world does not
        follow real time."""
        return self.semantic.of(at) if isinstance(self.semantic, ScaledClock) else at


def episode_clocks(clock_mode: str, fps: float, tempo: float | None = None) -> Clocks:
    """Real clocks for an episode: one clock on the wall clock, real time scaled and real time
    under a world tempo, otherwise the environment's frames and real time."""
    if clock_mode == "token":
        return Clocks(FrameClock(fps), SystemClock())
    clock = SystemClock()
    if tempo is not None:
        return Clocks(ScaledClock(clock, tempo), clock)
    return Clocks(clock, clock)
