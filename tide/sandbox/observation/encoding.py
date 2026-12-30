"""A captured screenshot: its size, and the observation it makes."""

import hashlib
import io

from PIL import Image

from tide.entity.actions import DESKTOP_SIZE, FrameGeometry, Observation, _positive_pair


def image_size(data: bytes, fallback: tuple[int, int] = DESKTOP_SIZE) -> tuple[int, int]:
    try:
        with Image.open(io.BytesIO(data)) as image:
            return _positive_pair(image.size, fallback)
    except (OSError, ValueError):
        return fallback


def screenshot_observation(
    observation_id: str,
    screenshot: bytes,
    captured_at: float,
    tick_number: float,
    desktop_size: tuple[int, int],
) -> Observation:
    """The observation of one screenshot: the picture, its identity and its geometry."""
    geometry = FrameGeometry(image_size(screenshot, desktop_size), desktop_size)
    return Observation(
        screenshot=screenshot,
        timestamp=captured_at,
        tick_number=tick_number,
        metadata={
            "observation_id": observation_id,
            "screenshot_sha256": hashlib.sha256(screenshot).hexdigest(),
            "frame_geometry": geometry.to_dict(),
        },
    )
