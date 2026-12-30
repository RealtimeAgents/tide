"""The world of a desktop application that runs on a clock of its own (sandbox/machine.py): where
it stands in the episode, who lets it run, and whether the application keeps its time.

World seconds count from the episode's second 0, which ``begin`` fixes. Under a world tempo the
machine runs the application at the tempo and freezes it at the time limit by itself (``run``); on
the token clock and the pause clock it runs at rate 1 from one step to the next (``run_to``).

That the application has a clock does not say that it follows it: a program that takes its time from
elsewhere, such as a sound server that is not on the clock, plays on at real speed without any
error. So the task reads from the application's own state how far it has got
(tasks/desktop_app.py app_time_s), and ``check`` compares that with the world's time.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from contextlib import contextmanager

from tide.clock import Clock
from tide.entity.records import percentile
from tide.sandbox.budget import bounded
from tide.sandbox.machine import AppClock, Machine

# How far the application's own time may be from the world's: this many real seconds, a stall of the
# machine or an application that says how far it has got only now and then, and this share of the
# world time since the origin. OBS Studio and a player with sound stayed within 0.08 s and 0.1 % on
# a busy machine; a player whose sound server is not on the clock gains 0.07 s at every pause.
APP_SLACK_S = 0.25
APP_TOLERANCE = 0.01
# On the token clock the application's time is read after a step once this much world time has
# passed since the last reading.
CHECK_WORLD_S = 1.0
# How long a step may take beyond its world time, real seconds: far longer than freezing takes.
STEP_MARGIN_S = 30.0


class WorldNotKeptError(RuntimeError):
    """The application does not keep the time of its clock: the run is invalid, for ``reason``."""

    reason = "tempo_not_sustained"


class AppWorld:
    """One episode's; ``app_time_s`` is the task's."""

    def __init__(self, machine: Machine, app_time_s: Callable[[], float]):
        self._machine = machine
        self._app_time_s = app_time_s
        self._zero_s = 0.0  # what the application's clock showed at the episode's second 0
        self._app_zero_s: float | None = None  # the application's own time where the world began
        self._began_s = 0.0  # and the world second that was
        self._stands_at_s = 0.0  # where run_to brought it
        self._checked_s = 0.0  # the world second of the last check, and what it found
        self._app_s = 0.0
        self._apart: list[float] = []
        self._real_timers: tuple[str, ...] = ()
        # The state reads and the pacer are on threads of their own. The lock is not held while the
        # application answers: at the time limit the pacer lets a read finish (freeze).
        self._lock = threading.RLock()
        self._standing = False
        self._asking = 0
        self._tempo = 1.0
        machine.new_app_clock()

    # ---- who lets it run ---------------------------------------------------------------------
    def freeze(self) -> float:
        """The world stands from now on; the world second it stands at. An application that is
        being asked something (``answers``) still runs until it has answered, at rate 0."""
        machine = self._machine
        with self._lock:
            self._standing = True
            return self._second(machine.run_app(0) if self._asking else machine.freeze_app())

    @contextmanager
    def answers(self):
        """The application can answer a question asked inside, also in a world that stands: it then
        runs while its time stands."""
        with self._lock:
            self._asking += 1
            if self._standing and self._asking == 1:
                self._machine.run_app(0)
        try:
            yield
        finally:
            with self._lock:
                self._asking -= 1
                if self._standing and not self._asking:
                    self._machine.freeze_app()

    @contextmanager
    def running(self):
        """The application runs at rate 1 inside and stands afterwards: before the episode's
        second 0, and after its end."""
        with self._lock:
            self._standing = False
            self._machine.run_app(1)
        try:
            yield
        finally:
            self.freeze()

    # ---- the episode -------------------------------------------------------------------------
    def begin(self, origin_unix_s: float | None = None) -> float:
        """Fix the episode's second 0, in a world that stands: when the application's clock showed
        ``origin_unix_s``, here without one. Returns the world second it stands at."""
        clock = self._machine.app_clock()
        past_s = 0.0 if origin_unix_s is None else clock.unix_s - origin_unix_s
        self._zero_s = clock.world_s - past_s
        self._began_s = self._checked_s = past_s
        self._app_zero_s = self._app_time_s()
        return past_s

    def run(self, tempo: float, until_s: float, clock: Clock) -> float:
        """Let the world run at ``tempo`` until world second ``until_s``, where it freezes by
        itself; the time on ``clock``, Unix seconds, at which its second 0 falls."""
        self._tempo = tempo
        with self._lock:
            self._standing = False
            started = self._machine.run_app(tempo, self._zero_s + until_s)
        since_s = clock.monotonic() - started.read_at
        return clock.time() - since_s - self._second(started) / tempo

    def run_to(self, since_began_s: float) -> None:
        """Let the standing world run at rate 1 until so many seconds from where it began, and
        stand there."""
        at_s = self._began_s + since_began_s
        started = self._machine.run_app(1, self._zero_s + at_s)
        left_s = max(0.0, at_s - self._second(started))
        self._stands_at_s = self._second(self._machine.wait_app(bounded(left_s + STEP_MARGIN_S)))

    def check_step(self) -> None:
        """``check``, after a ``run_to``, once CHECK_WORLD_S of world time have passed since the
        last one."""
        if self._stands_at_s - self._checked_s >= CHECK_WORLD_S:
            self.check()

    def reach(self) -> float:
        """Wait until the world that ``run`` set going has frozen at its end; where it stands."""
        self._machine.wait_app(STEP_MARGIN_S)
        return self.freeze()

    # ---- whether the application keeps its time ----------------------------------------------
    def check(self) -> None:
        """Compare how far the application has got with the world; WorldNotKeptError when it is
        too far off."""
        before = self._machine.app_clock()
        app_s = self._app_time_s() - self._app_zero_s
        after = self._machine.app_clock()
        world_s = (self._second(before) + self._second(after)) / 2
        ran_s = world_s - self._began_s
        self._checked_s, self._app_s = world_s, app_s
        self._apart.append(abs(ran_s - app_s))
        self._real_timers = after.real_timers
        if after.unclocked:
            raise WorldNotKeptError(
                "processes of the application do not follow its clock: "
                + ", ".join(after.unclocked)
            )
        slack_s = APP_SLACK_S * max(1.0, self._tempo)  # as many real seconds at any tempo
        if abs(ran_s - app_s) > slack_s + APP_TOLERANCE * ran_s:
            raise WorldNotKeptError(
                f"the application went {app_s:.2f} s forward by its own count (app_time_s) while "
                f"its clock went {ran_s:.2f} s, up to world second {world_s:.2f}"
            )

    def stats(self) -> dict:
        """How the application kept its clock's time, for the run's records: the world seconds from
        the origin to the last check, how far the application got in them by its own count, how far
        apart the two were at the checks, and which processes had set a timer in real time, which
        the application's own count may not show."""
        ran_s = self._checked_s - self._began_s
        return {
            "world_s": round(ran_s, 3),
            "app_s": round(self._app_s, 3),
            "app_s_per_world_s": round(self._app_s / ran_s, 4) if ran_s > 0 else None,
            "apart_s": spread(self._apart),
            "checks": len(self._apart),
            "real_timers": list(self._real_timers),
        }

    def _second(self, clock: AppClock) -> float:
        return clock.world_s - self._zero_s


def spread(values: list[float]) -> dict | None:
    if not values:
        return None
    return {
        "p50": round(percentile(values, 50), 6),
        "p95": round(percentile(values, 95), 6),
        "max": round(max(values), 6),
    }
