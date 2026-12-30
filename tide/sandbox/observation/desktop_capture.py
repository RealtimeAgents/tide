"""The scene capture of a task that opens no browser, such as a desktop application's: each frame
is the desktop's screenshot, identified as BrowserSceneCapture identifies its frames."""

from __future__ import annotations

from tide.clock import Clock
from tide.entity.actions import Observation
from tide.sandbox.observation.encoding import screenshot_observation


class DesktopSceneCapture:
    """Frames of a desktop task: the screenshot alone, no page probes, no render fence."""

    def __init__(self, guest, task, *, desktop_size: tuple[int, int], clock: Clock):
        self.guest = guest
        self.task_id = getattr(task, "task_id", None)
        self.desktop_size = desktop_size
        # The operational clock: under the token clock GuestEnvironment restamps the observation
        # with world time.
        self.clock = clock
        self._sequence = 0

    def capture(self, tick_number: float) -> Observation:
        # One capture at a time: the episode's one capture lane, or set-up's first frame.
        self._sequence += 1
        observation_id = f"{self.task_id or 'desktop'}:{self._sequence:06d}"
        return screenshot_observation(
            observation_id, *self.guest.screenshot(), tick_number, self.desktop_size
        )

    def ensure_page_focus(self) -> bool:
        return False

    def close(self) -> None:
        pass
