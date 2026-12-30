"""The frames between two turn-based looks (frames_per_look), for the shell (evaluation/shell.py).

A look gives the current frame and up to ``frames_per_look`` - 1 frames before it: the latest of the
environment's (``fps``) that passed since the previous look. The kernel says which to take
(kernel/turns.py ``_sample``, ``_take_frame``); here they are taken and kept until the look.

On the token clock, paused too, the world stands still between the steps of a move, and the shell
takes them there itself. On the wall clock, a world tempo's too, a thread of its own takes them
while the model thinks and actions run. The shell never waits for it: a look takes the frames that
are back when it opens, and one still under way then is dropped. The thread asks the guest for a
screenshot and nothing else, so it holds up no page barrier, state read or probe. A frame that
passes while the one before it is still being taken is left out.
"""

from __future__ import annotations

import math
import threading
import traceback
from collections import deque
from collections.abc import Callable

from tide.clock import Clocks
from tide.entity.actions import EarlierFrame
from tide.evaluation.kernel.turns import TurnConfig


class EarlierFrames:
    def __init__(
        self,
        glance: Callable[[], EarlierFrame],
        config: TurnConfig,
        clocks: Clocks,
        origin: float,
        log: Callable[[str], object],
    ) -> None:
        """``glance`` takes one frame (sandbox/actions.py GuestEnvironment.glance); ``origin`` is
        the episode's, on the wall clock's semantic clock."""
        self._glance, self._clocks, self._origin, self._log = glance, clocks, origin, log
        self._fps = config.env_fps
        self._frames: deque[EarlierFrame] = deque(maxlen=config.frames_per_look - 1)
        self._lock = threading.Lock()  # guards what follows, and _frames
        self._window: tuple[float, float | None] | None = None  # the ticks to take a frame at
        self._taken = -1.0  # the last one's
        self._look = 0  # how many looks have opened
        self._closed = False
        self._thread = None
        self._changed = clocks.operational.event()  # set when the window or _closed changes

    # ---- the shell's side ---------------------------------------------------------------------

    def sample(self, first: float, before: float | None) -> None:
        """Wall clock: take the frames of the ticks from ``first`` on, those before ``before``."""
        with self._lock:
            self._window = (first, before)
        self._changed.set()
        if self._thread is None:
            self._thread = self._clocks.operational.start_thread(self._run, name="earlier-frames")

    def take(self) -> None:
        """Token clock: take the frame the world stands at."""
        self._take(self._look)

    def hand_over(self) -> tuple[EarlierFrame, ...]:
        """The look opens: its earlier frames, oldest first. None is taken until the next
        ``sample``."""
        with self._lock:
            frames = tuple(self._frames)
            self._frames.clear()
            self._window = None
            self._look += 1
        self._changed.set()
        return frames

    def close(self) -> None:
        with self._lock:
            self._closed = True
        self._changed.set()

    # ---- the thread ---------------------------------------------------------------------------

    def _run(self) -> None:
        clock = self._clocks.semantic
        while True:
            self._changed.clear()
            with self._lock:
                if self._closed:
                    return
                tick, look = self._next(), self._look
            wait = None
            if tick is not None:
                wait = max(0.0, self._origin + tick / self._fps - clock.time())
            if clock.wait(self._changed, wait):
                continue
            self._taken = tick
            self._take(look)

    def _next(self) -> float | None:
        """The window's next tick still to come."""
        if self._window is None:
            return None
        first, before = self._window
        position = (self._clocks.semantic.time() - self._origin) * self._fps
        tick = max(first, self._taken + 1, math.ceil(position - 1e-9))
        return None if before is not None and tick >= before else tick

    def _take(self, look: int) -> None:
        """Take one frame, kept unless a look has opened since ``look`` was the count."""
        try:
            frame = self._glance()
        except Exception:  # noqa: BLE001 - the look goes without it, as the agent and the records see
            if not self._closed:
                self._log("[default] an earlier frame was not taken:\n" + traceback.format_exc())
            return
        with self._lock:
            if self._look == look:
                self._frames.append(frame)
