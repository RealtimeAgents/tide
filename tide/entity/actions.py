from __future__ import annotations

# Actions
"""The environment's observation and action types: what the interface hands the referee and the
sandbox runs. The sandbox image has a copy of this file, with which its guest server checks actions
(sandbox/guest_server/server.py): it imports the standard library only, and runs on Python 3.10. An
agent does not import it, and checks its actions with code of its own."""
import math
from dataclasses import dataclass, field
from enum import Enum

# A single action is deliberately bounded: long holds make the synchronous guest
# endpoint unresponsive and can leave a game key stuck if the caller times out.
MAX_ACTION_DURATION = 10.0
# The mouse buttons, and the modifier names a '+'-joined modifier combines (validate_action); the
# protocol's JSON Schema states them too (protocol/act.py).
BUTTONS = ("left", "middle", "right")
MODIFIERS = ("shift", "ctrl", "control", "alt", "super", "meta", "cmd", "command", "win")


class ActionType(str, Enum):
    CLICK = "click"
    RIGHT_CLICK = "right_click"
    DOUBLE_CLICK = "double_click"
    TRIPLE_CLICK = "triple_click"
    MOUSE_DOWN = "mouse_down"
    MOUSE_UP = "mouse_up"
    TYPE = "type"
    KEY = "key"
    HOLD_KEY = "hold_key"
    KEY_DOWN = "key_down"
    KEY_UP = "key_up"
    SCROLL = "scroll"
    DRAG = "drag"
    MOVE = "move"
    WAIT = "wait"
    DONE = "done"
    FAIL = "fail"


@dataclass
class Action:
    action_type: ActionType
    parameters: dict = field(default_factory=dict)
    # Harness metadata. Adapters state the coordinates they emitted; only the guest execution
    # boundary converts them to desktop pixels. Non-pointer actions safely keep the defaults.
    coordinate_space: str = "desktop_px"
    coordinate_transform: dict | None = None

    @classmethod
    def wait(cls, duration: float | None = None) -> Action:
        parameters = {} if duration is None else {"duration": duration}
        return cls(action_type=ActionType.WAIT, parameters=parameters)

    @classmethod
    def click(cls, x: int, y: int, button: str = "left") -> Action:
        return cls(action_type=ActionType.CLICK, parameters={"x": x, "y": y, "button": button})

    @classmethod
    def hold_key(cls, key: str, duration: float = 1.0) -> Action:
        return cls(
            action_type=ActionType.HOLD_KEY,
            parameters={"key": key, "duration": duration},
        )


def validate_action(action: Action | None) -> tuple[bool, str]:
    """Validate the action schema and return ``(ok, reason)``.

    Invalid verbs or parameters are reported to the caller as parse errors,
    so the model receives feedback instead of silently performing a wait."""
    if action is None:
        return False, "no action"
    t = action.action_type
    if action.parameters is None:
        p = {}
    elif not isinstance(action.parameters, dict):
        return False, "action parameters must be an object"
    else:
        p = action.parameters
    allowed_parameters = {
        ActionType.CLICK: {"x", "y", "button", "modifier"},
        ActionType.RIGHT_CLICK: {"x", "y", "modifier"},
        ActionType.DOUBLE_CLICK: {"x", "y", "modifier"},
        ActionType.TRIPLE_CLICK: {"x", "y", "modifier"},
        ActionType.MOUSE_DOWN: {"x", "y", "button", "duration"},
        ActionType.MOUSE_UP: {"x", "y", "button", "duration"},
        ActionType.MOVE: {"x", "y", "duration"},
        ActionType.TYPE: {"text"},
        ActionType.KEY: {"key", "keys", "repeat"},
        ActionType.HOLD_KEY: {"key", "keys", "duration"},
        ActionType.KEY_DOWN: {"key", "keys"},
        ActionType.KEY_UP: {"key", "keys"},
        ActionType.SCROLL: {"x", "y", "dx", "dy", "modifier"},
        ActionType.DRAG: {"x1", "y1", "x2", "y2", "duration", "button", "modifier"},
        ActionType.WAIT: {"duration"},
        ActionType.DONE: set(),
        ActionType.FAIL: set(),
    }
    if t not in allowed_parameters:
        return False, f"unsupported action type: {t!r}"
    unexpected = set(p) - allowed_parameters[t]
    if unexpected:
        return False, f"{t.value} received unexpected parameters: {', '.join(sorted(unexpected))}"

    def _num(k) -> bool:
        v = p.get(k)
        return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)

    def _valid_duration() -> tuple[bool, str]:
        if "duration" not in p:
            return True, ""
        if not _num("duration"):
            return False, "duration must be a finite number"
        if not 0 <= p["duration"] <= MAX_ACTION_DURATION:
            return False, f"duration must be between 0 and {MAX_ACTION_DURATION:g} seconds"
        return True, ""

    def _valid_key() -> bool:
        key = p.get("key")
        keys = p.get("keys")
        if key is not None and keys is not None:
            return False
        raw_items = [key] if key is not None else keys
        if not isinstance(raw_items, list) or not raw_items:
            return False
        for item in raw_items:
            if not isinstance(item, str) or not item.strip():
                return False
            if any(not part.strip() for part in item.split("+")):
                return False
        return True

    if t in (
        ActionType.CLICK,
        ActionType.RIGHT_CLICK,
        ActionType.DOUBLE_CLICK,
        ActionType.TRIPLE_CLICK,
    ):
        has_pointer = "x" in p or "y" in p
        if has_pointer and not (_num("x") and _num("y")):
            return False, f"{t.value} x and y must both be numeric when provided"
    elif t in (ActionType.MOUSE_DOWN, ActionType.MOUSE_UP):
        has_pointer = "x" in p or "y" in p
        if has_pointer and not (_num("x") and _num("y")):
            return False, f"{t.value} x and y must both be numeric when provided"
        ok, reason = _valid_duration()
        if not ok:
            return False, reason
    elif t == ActionType.MOVE:
        if not (_num("x") and _num("y")):
            return False, "move requires numeric x and y"
        ok, reason = _valid_duration()
        if not ok:
            return False, reason
    elif t == ActionType.DRAG:
        if not (_num("x2") and _num("y2")):
            return False, "drag requires numeric x2 and y2"
        has_start = "x1" in p or "y1" in p
        if has_start and not (_num("x1") and _num("y1")):
            return False, "drag x1 and y1 must both be numeric when provided"
        ok, reason = _valid_duration()
        if not ok:
            return False, reason
    elif t == ActionType.TYPE:
        if not isinstance(p.get("text"), str):
            return False, "type requires string text"
    elif t in (ActionType.KEY, ActionType.HOLD_KEY, ActionType.KEY_DOWN, ActionType.KEY_UP):
        if not _valid_key():
            return False, f"{t.value} requires a non-empty key or keys list"
        ok, reason = _valid_duration()
        if not ok:
            return False, reason
        if "repeat" in p and (
            t != ActionType.KEY
            or not isinstance(p["repeat"], int)
            or isinstance(p["repeat"], bool)
            or not 1 <= p["repeat"] <= 100
        ):
            return False, "key repeat must be an integer between 1 and 100"
    elif t == ActionType.SCROLL:
        has_pointer = "x" in p or "y" in p
        if has_pointer and not (_num("x") and _num("y")):
            return False, "scroll x and y must both be numeric when provided"
        if not (_num("dx") and _num("dy")):
            return False, "scroll requires numeric dx and dy"
        if p["dx"] == 0 and p["dy"] == 0:
            return False, "scroll dx and dy cannot both be zero"
    elif t == ActionType.WAIT:
        ok, reason = _valid_duration()
        if not ok:
            return False, reason
    if "button" in p and (not isinstance(p["button"], str) or p["button"] not in BUTTONS):
        return False, "button must be left, middle, or right"
    if "modifier" in p:
        modifier = p["modifier"]
        parts = (
            [part.strip().lower() for part in modifier.split("+")]
            if isinstance(modifier, str)
            else []
        )
        if not parts or any(not part or part not in MODIFIERS for part in parts):
            return False, "modifier must be a '+'-joined combination of shift, ctrl, alt, or super"
    return True, ""


@dataclass(frozen=True)
class EarlierFrame:
    """A screenshot taken between two looks, with the clock's reading as an Observation has it."""

    screenshot: bytes
    timestamp: float
    tick_number: float


@dataclass
class Observation:
    screenshot: bytes
    timestamp: float
    tick_number: float
    metadata: dict = field(default_factory=dict)
    # With frames_per_look, the frames before this one since the previous look, oldest first
    # (evaluation/earlier_frames.py).
    earlier: tuple[EarlierFrame, ...] = ()

    def earlier_ids(self) -> list[str]:
        """The ids of the earlier frames, which go by the look that gave them."""
        numbers = range(1, len(self.earlier) + 1)
        return [f"{self.metadata['observation_id']}-earlier-{number}" for number in numbers]


# Geometry
"""Frame geometry and action-coordinate normalization contracts."""

import hashlib
import json
from dataclasses import dataclass
from typing import Any

DESKTOP_SIZE = (1920, 1080)


def _positive_pair(value: Any, fallback: tuple[int, int]) -> tuple[int, int]:
    if isinstance(value, (list, tuple)) and len(value) == 2:
        try:
            pair = (int(value[0]), int(value[1]))
            if pair[0] > 0 and pair[1] > 0:
                return pair
        except (TypeError, ValueError):
            pass
    return fallback


@dataclass(frozen=True)
class FrameGeometry:
    """Exact affine mapping between model image pixels and executor screen pixels."""

    image_size: tuple[int, int]
    screen_size: tuple[int, int] = DESKTOP_SIZE
    capture_bbox_screen: tuple[float, float, float, float] | None = None

    def __post_init__(self):
        iw, ih = _positive_pair(self.image_size, DESKTOP_SIZE)
        sw, sh = _positive_pair(self.screen_size, DESKTOP_SIZE)
        bbox = self.capture_bbox_screen or (0.0, 0.0, float(sw), float(sh))
        if len(bbox) != 4 or bbox[2] <= bbox[0] or bbox[3] <= bbox[1]:
            raise ValueError("capture_bbox_screen must be a non-empty x1,y1,x2,y2 box")
        object.__setattr__(self, "image_size", (iw, ih))
        object.__setattr__(self, "screen_size", (sw, sh))
        object.__setattr__(self, "capture_bbox_screen", tuple(float(v) for v in bbox))

    @property
    def scale(self) -> tuple[float, float]:
        x1, y1, x2, y2 = self.capture_bbox_screen
        return ((x2 - x1) / self.image_size[0], (y2 - y1) / self.image_size[1])

    @property
    def transform_id(self) -> str:
        payload = json.dumps(self.to_dict(include_id=False), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(payload.encode()).hexdigest()[:16]

    def image_to_screen_point(self, x: float, y: float) -> tuple[int, int]:
        sx, sy = self.scale
        left, top, _, _ = self.capture_bbox_screen
        sw, sh = self.screen_size
        return (
            max(0, min(sw - 1, round(left + float(x) * sx))),
            max(0, min(sh - 1, round(top + float(y) * sy))),
        )

    def to_dict(self, *, include_id: bool = True) -> dict:
        sx, sy = self.scale
        left, top, _, _ = self.capture_bbox_screen
        value = {
            "image_size": list(self.image_size),
            "screen_size": list(self.screen_size),
            "capture_bbox_screen": [round(v, 6) for v in self.capture_bbox_screen],
            "coordinate_transform": {
                "from": "model_image_px",
                "to": "desktop_px",
                "scale_x": sx,
                "scale_y": sy,
                "offset_x": left,
                "offset_y": top,
            },
        }
        if include_id:
            value["transform_id"] = self.transform_id
        return value

    @classmethod
    def from_dict(cls, value: dict | None) -> FrameGeometry:
        value = value if isinstance(value, dict) else {}
        return cls(
            image_size=_positive_pair(value.get("image_size"), DESKTOP_SIZE),
            screen_size=_positive_pair(value.get("screen_size"), DESKTOP_SIZE),
            capture_bbox_screen=tuple(value.get("capture_bbox_screen") or ()) or None,
        )


def normalize_action(action: Action) -> tuple[Action, dict]:
    """The action in desktop pixels, which every action the interface hands over is in, and its
    audit trace."""
    space = action.coordinate_space or "desktop_px"
    if space != "desktop_px":
        raise ValueError(f"unsupported action coordinate space: {space}")
    source = dict(action.parameters or {})
    return action, {
        "source_space": "desktop_px",
        "source_parameters": source,
        "desktop_parameters": dict(source),
        "transform_id": None,
    }
