"""World tempo: the thread that keeps a task's world at so many world seconds per real second.

Under a tempo the task's world is frozen as on the token clock (task_lifecycle.py provision) and
the pacer alone moves it on, by the task's pace_clock: at every moment towards min(T, tempo × the
real seconds since the origin). A world of animation frames goes one frame of 1/animation_fps world
seconds after another, any other world by whatever is due. The model thinks and acts meanwhile, as
on the wall clock; the referee reads world time off a ScaledClock (tide/clock.py) and asks the
pacer only to stop.

A world can be slower than its tempo asks: every advance takes real time. How far behind the world
was goes into the run's records (stats), and one that stays behind makes the run invalid, charged to
the environment, since the model then played a slower world than the run says.

What the pacer's thread shares with the threads that capture, act and read the task's state. Of the
task it calls pace_clock alone, and that hook touches three things. The page's DevTools connection
is one client with a lock (browser/cdp.py): an advance holds it from its first command to its last,
so a state read or a probe comes between two advances and never inside one, and the pacer leaves the
lock free for a moment after each advance (YIELD_S). A web task's server takes one request at a
time (its own lock). The task's clock record (tasks/contract.py advance_clock) is written by the
pacer's thread alone while it runs: under a tempo the environment never advances or renders
(actions.py), and the runner reads the record before the start and after the stop. The scorer's
fields, such as a game's peak score, belong to the state reads.

A desktop application on a clock of its own is not stepped (AppPacer): its machine runs it at the
tempo and freezes it at the time limit, and what is watched is whether it keeps that time.
"""

from __future__ import annotations

import math
import threading
from collections.abc import Callable

from tide.clock import Clock
from tide.sandbox.actions import ENVIRONMENT_BUDGET
from tide.sandbox.app_world import WorldNotKeptError, spread
from tide.sandbox.budget import operation_budget
from tide.sandbox.task_lifecycle import TaskLifecycle

# How often the pacer moves the world on, real seconds: a world of animation frames as often as a
# 60 Hz screen shows one, though never by less than a frame; any other world every 50 ms.
FRAME_STEP_S = 1.0 / 60.0
STEP_S = 0.05
# A world that is behind catches up by at most this many animation frames in one advance, which
# keeps the page's connection from everything else while it lasts.
MAX_STEP_FRAMES = 6
# The pause after an advance, real seconds, in which a thread that waits for the page's connection
# gets it: Python's locks go to whoever asks first, which would be the pacer again.
YIELD_S = 0.001
# A world more than LAG_LIMIT_S world seconds behind for LAG_PATIENCE_S real seconds does not keep
# its tempo.
LAG_LIMIT_S = 0.25
LAG_PATIENCE_S = 2.0
# How often an application's own time is compared with its clock's, real seconds.
CHECK_S = 5.0
# World seconds; far below a frame, above what rounding adds to a time.
_ROUNDING_S = 1e-6


class WorldPacer:
    """Moves one episode's world on; see the module. ``clock`` is the episode's operational clock,
    ``fps`` the task clock's, ``horizon_s`` the time limit T in world seconds. ``on_invalid`` takes
    the invalid-run record, as GuestEnvironment.on_invalid does, on the pacer's thread and at most
    once: an advance raised, or the world did not keep its tempo. The world stands still from then
    on."""

    def __init__(
        self,
        lifecycle: TaskLifecycle,
        *,
        clock: Clock,
        tempo: float,
        fps: float,
        horizon_s: float,
        on_invalid: Callable[[dict], object],
    ):
        self.tempo = tempo
        self._world_s = 0.0
        self._lifecycle = lifecycle
        self._clock = clock
        self._fps = fps
        self._horizon_s = horizon_s
        self._on_invalid = on_invalid
        # The world moves on by whole units of this many world seconds, but for the last advance,
        # which ends where the world does: at least so many a step, at most so many.
        self._animation_fps = lifecycle.animation_fps
        if self._animation_fps is None:
            self._unit_s, self._least, self._most = tempo * STEP_S, 1, math.inf
        else:
            self._unit_s = 1.0 / self._animation_fps
            self._least = max(1, round(tempo * FRAME_STEP_S * self._animation_fps))
            self._most = max(self._least, MAX_STEP_FRAMES)
        self._origin: float | None = None
        self._moved_at: float | None = None  # when the last advance returned, Unix seconds
        self._behind_since: float | None = None
        self._invalid = False
        self._lags: list[float] = []
        self._costs: list[float] = []
        self._stopping = clock.event()
        # Set once the pacer's thread makes no further advance.
        self._ended = clock.event()
        # What waits for the world's next advance (run_frame): each is set once it returned.
        self._waiting: list[threading.Event] = []
        self._waiting_lock = threading.Lock()

    @property
    def world_s(self) -> float:
        """Where the world has got to, world seconds since the origin."""
        return self._world_s

    def start(self, origin: float) -> None:
        """Pace the world from ``origin``, Unix seconds, which is its second 0."""
        self._origin = origin
        self._clock.start_thread(self._run, name="world-pacer")

    def stop(self, at_s: float | None = None) -> None:
        """Stop the world: no advance runs once this returns. With ``at_s`` the world is first
        brought to exactly that many world seconds, unless the run is invalid by now; an advance
        that raises then raises here. May be called again, and before start()."""
        if self._origin is None:
            return
        self._stopping.set()
        # An advance under way ends within its own budget.
        self._clock.wait(self._ended, None)
        while at_s is not None and not self._invalid and self.world_s < at_s:
            self._advance(min(at_s, self._after(self._most)))

    def run_frame(self, timeout: float | None) -> bool:
        """Block until an advance that begins after this call has run, at least one animation frame
        in a world of them, or the world stands still for good; False when that takes ``timeout``
        real seconds."""
        done = self._clock.event()
        with self._waiting_lock:
            if self._ended.is_set():
                return True
            self._waiting.append(done)
        return self._clock.wait(done, timeout)

    def stats(self) -> dict:
        """How the world kept its tempo, for the run's records: the world seconds it reached, the
        real seconds that took and their ratio; its lag behind the tempo right after each advance,
        world seconds; the advances and the real seconds each took."""
        real_s = 0.0 if self._moved_at is None else self._moved_at - self._origin
        return {
            "tempo": self.tempo,
            "world_s": round(self.world_s, 6),
            "real_s": round(real_s, 6),
            "measured_tempo": round(self.world_s / real_s, 4) if real_s > 0 else None,
            "lag_s": spread(self._lags),
            "steps": len(self._costs),
            "step_cost_s": spread(self._costs),
        }

    # ---- the pacer's thread ----------------------------------------------------------------
    def _run(self) -> None:
        try:
            self._pace()
        except Exception as exc:  # noqa: BLE001 - the run is invalid for it
            self._invalidate(getattr(exc, "reason", "clock_advance_failed"), str(exc))
        finally:
            with self._waiting_lock:
                self._ended.set()
                for done in self._waiting:
                    done.set()

    def _pace(self) -> None:
        clock, end = self._clock, self._horizon_s
        while self.world_s < end and not self._stopping.is_set():
            due = self._due(clock.time())
            units = math.floor((due + _ROUNDING_S) / self._unit_s) - self._units()
            if due < end and units < self._least:
                wait_s = (min(end, self._after(self._least)) - due) / self.tempo
                clock.wait(self._stopping, wait_s)
                continue
            before = self.world_s
            goal = self._after(min(units, self._most))
            self._advance(end if due >= end and units < self._most else goal)
            lag = self._fell_behind(before)
            if lag is not None:
                self._invalidate(
                    "tempo_not_sustained",
                    f"the world was more than {LAG_LIMIT_S:g} world s behind tempo "
                    f"{self.tempo:g} for {LAG_PATIENCE_S:g} s: {lag:.2f} world s behind at world "
                    f"second {self.world_s:.2f}",
                )
                return
            clock.wait(self._stopping, YIELD_S)

    def _due(self, now: float) -> float:
        """Where the world should be at ``now``, Unix seconds."""
        return min(self._horizon_s, self.tempo * (now - self._origin))

    def _units(self) -> int:
        return round(self.world_s / self._unit_s)

    def _after(self, units: float) -> float:
        """The world second ``units`` units on."""
        return (self._units() + units) * self._unit_s

    def _advance(self, goal: float) -> None:
        """Move the world to world second ``goal``."""
        with self._waiting_lock:
            waiting, self._waiting = self._waiting, []
        clock = self._clock
        started = clock.monotonic()
        try:
            with operation_budget("clock advance", ENVIRONMENT_BUDGET.clock_advance_s, clock=clock):
                self._lifecycle.pace_clock((goal - self.world_s) * self._fps)
            self._costs.append(clock.monotonic() - started)
            self._moved_at = clock.time()
            self._world_s = goal
        finally:
            for done in waiting:
                done.set()

    def _fell_behind(self, before: float) -> float | None:
        """The lag after an advance from world second ``before``, when the world has been behind
        for too long; else None. The world stood at ``before`` until the advance returned, so one
        long advance counts as well as many that cannot keep up."""
        now = self._moved_at
        lag = self._due(now) - self.world_s
        self._lags.append(lag)
        since = self._behind_since
        if since is None and self._due(now) - before > LAG_LIMIT_S:
            since = self._origin + (before + LAG_LIMIT_S) / self.tempo
        self._behind_since = since if lag > LAG_LIMIT_S else None
        return lag if since is not None and now - since > LAG_PATIENCE_S else None

    def _invalidate(self, reason: str, detail: str) -> None:
        self._invalid = True
        self._on_invalid({"category": "environment", "reason": reason, "detail": detail})


class AppPacer(WorldPacer):
    """The pacer of an application on a clock of its own, which AppWorld.run let go at the tempo:
    it moves nothing. It compares the application's time with the world's every CHECK_S and once
    the world stands."""

    _stood_at: float | None = None  # when the world came to a stand, Unix seconds

    @property
    def world_s(self) -> float:
        if self._stood_at is not None or self._origin is None:
            return self._world_s
        return self._due(self._clock.time())

    def stop(self, at_s: float | None = None) -> None:
        if self._origin is None or self._stopping.is_set():
            return
        self._stopping.set()
        self._clock.wait(self._ended, None)
        world = self._lifecycle.app_world
        if self._stood_at is None:
            self._stand(world.freeze if at_s is None or self._invalid else world.reach)
        if not self._invalid:
            try:
                world.check()
            except WorldNotKeptError as exc:
                self._invalidate(exc.reason, str(exc))

    def stats(self) -> dict:
        """How the application kept the tempo, for the run's records: as WorldPacer.stats, with the
        measured tempo by the application's own count of its seconds, and AppWorld.stats."""
        kept = self._lifecycle.app_world.stats()
        real_s = 0.0 if self._stood_at is None else self._stood_at - self._origin
        rate, share = self._world_s / real_s if real_s > 0 else None, kept["app_s_per_world_s"]
        return {
            "tempo": self.tempo,
            "world_s": round(self._world_s, 6),
            "real_s": round(real_s, 6),
            "measured_tempo": None if rate is None or share is None else round(rate * share, 4),
            "app": kept,
        }

    def _pace(self) -> None:
        clock, world = self._clock, self._lifecycle.app_world
        end = self._origin + self._horizon_s / self.tempo
        while (left := end - clock.time()) > 0:
            if clock.wait(self._stopping, min(CHECK_S, left)):
                return
            # Close to the end the world may stop under the question.
            if end - clock.time() > CHECK_S:
                world.check()
        self._stand(world.reach)

    def _stand(self, come_to_a_stand: Callable[[], float]) -> None:
        self._world_s, self._stood_at = come_to_a_stand(), self._clock.time()


def pacer_class(lifecycle: TaskLifecycle) -> type[WorldPacer]:
    """What paces the world of the task ``lifecycle`` holds, which is provisioned."""
    return WorldPacer if lifecycle.app_world is None else AppPacer
