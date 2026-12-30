"""What a model gets of an episode it plays through MCP (mcp.py): the gui_action tool, gui_actions for
several at once, and the numbered frame, at the screenshot observation level.

The tool's text and schema, what it refuses and why, and the desktop's pixels are part of what a model is tested
with: after a change, results through MCP cannot be set beside older ones.
"""

from __future__ import annotations

import io

from PIL import Image, ImageDraw, ImageFont

from tide.entity.actions import (
    BUTTONS,
    MAX_ACTION_DURATION,
    Action,
    ActionType,
    FrameGeometry,
    validate_action,
)
from tide.protocol.act import DesktopAction

TOOL_NAME = "gui_action"
LIST_NAME = "gui_actions"
MAX_SIDE = 1280  # a frame's longer side, scaled down: 1280 by 720 from the 1920 by 1080 desktop

# Each action's fields beside the frame, ``?`` marking an optional one, and a note on it.
_ACTIONS: dict[str, tuple[str, str]] = {
    "click": ("x? y? button? modifier?", "Omit x and y only to click at the current cursor."),
    "right_click": ("x? y? modifier?", "Right-click; omit x and y only for the current cursor."),
    "double_click": ("x? y? modifier?", "Double-click; omit x and y only for the current cursor."),
    "triple_click": ("x? y? modifier?", "Triple-click; omit x and y only for the current cursor."),
    "mouse_down": (
        "x? y? button? duration?",
        "Press and keep the mouse button down until mouse_up; prefer drag for a complete drag.",
    ),
    "mouse_up": ("x? y? button? duration?", "Release the matching held mouse button."),
    "move": ("x? y? duration?", "Requires both x and y; an omitted destination is invalid."),
    "type": ("text", ""),
    "key": ("key repeat?", "Short key tap; use hold_key for continuous control."),
    "hold_key": (
        "key duration?",
        "Hold for the declared duration; auto-repeat begins after 0.5s, every 0.05s.",
    ),
    "key_down": (
        "key",
        "Press and keep the keys down until key_up; they auto-repeat like hold_key's.",
    ),
    "key_up": ("key", "Release the named keys that are down, also those a hold_key holds."),
    "scroll": (
        "x? y? dx dy modifier?",
        "dx and dy are required and must not both be zero. Omit the point for the current cursor.",
    ),
    "drag": (
        "x1? y1? x2? y2? duration? button? modifier?",
        "Requires x2/y2. x1/y1 may be omitted for the current cursor.",
    ),
    "wait": ("duration?", ""),
}
_COORDINATE = {
    "type": "number",
    "description": (
        "Screenshot coordinate, not desktop coordinates. Supply both coordinates for this point."
    ),
}


def declaration(*, paused: bool, key_down_up: bool) -> dict:
    """The tool's name, description and JSON Schema. ``paused``: the world stops while the model
    thinks, so durations are the world's; ``key_down_up``: the task sheet offers key_down and
    key_up. One flat schema, as Anthropic refuses anyOf at a tool schema's root: ``checked`` checks
    each action's own fields."""
    actions = {
        name: (fields.split(), note)
        for name, (fields, note) in _ACTIONS.items()
        if key_down_up or name not in ("key_down", "key_up")
    }
    seconds = (
        "Under the token clock this is simulated world time."
        if paused
        else "This is physical elapsed time."
    )
    durations = {
        "hold_key": (
            "Optional hold duration in seconds, defaults to 1. Holds the entire chord; later "
            f"actions do not cancel it. {seconds}"
        ),
        "wait": (
            f"Optional wait duration in seconds. Omit to wait for the next observation. {seconds}"
        ),
    }
    pointer = (
        "Optional executor-side pointer interpolation duration in seconds; not a key hold."
        + (" GUI execution latency is excluded from simulated time." if paused else "")
    )
    lines = [
        f"- {name}({', '.join(fields)})" + (f": {note}" if note else "")
        for name, (fields, note) in actions.items()
    ]
    return {
        "name": TOOL_NAME,
        "description": (
            "Submit this GUI action in the coordinates of the screenshot its frame argument names. "
            "It is queued for execution according to the active clock setting. Set action to the "
            "action's name and pass only that action's fields (? marks an optional one), and the "
            "frame:\n" + "\n".join(lines)
        ),
        "parameters_json_schema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": list(actions)},
                "x": _COORDINATE,
                "y": _COORDINATE,
                "button": {"type": "string", "enum": list(BUTTONS)},
                "modifier": {
                    "type": "string",
                    "pattern": r"^(shift|ctrl|alt|super)(\+(shift|ctrl|alt|super))*$",
                    "description": (
                        "Optional: one modifier or a '+'-joined combination of shift, ctrl, alt, "
                        "and super (for example ctrl+shift). Omit this field when no modifier is "
                        "needed. Never send 'none', an empty string, or null."
                    ),
                },
                "frame": {
                    "type": "integer",
                    "minimum": 1,
                    "description": (
                        "Number in the FRAME label of the screenshot this action is based on. Its "
                        "coordinates are read from that screenshot."
                    ),
                },
                "duration": {
                    "type": "number",
                    "minimum": 0,
                    "maximum": MAX_ACTION_DURATION,
                    "description": " ".join(
                        f"{name}: {durations.get(name, pointer)}"
                        for name, (fields, _) in actions.items()
                        if "duration?" in fields
                    ),
                },
                "text": {"type": "string"},
                "key": {
                    "type": "string",
                    "pattern": r"^\s*[^+\s][^+]*(\+\s*[^+\s][^+]*)*$",
                    "description": "Non-empty key or '+'-joined chord, such as enter or ctrl+s.",
                },
                "repeat": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 100,
                    "description": "Optional short-tap repetition count; defaults to 1.",
                },
                "dx": {"type": "integer", "description": "Horizontal delta; positive is right."},
                "dy": {"type": "integer", "description": "Vertical delta; positive is up."},
                "x1": _COORDINATE,
                "y1": _COORDINATE,
                "x2": _COORDINATE,
                "y2": _COORDINATE,
            },
            "required": ["action", "frame"],
            "additionalProperties": False,
        },
    }


def list_declaration(one: dict, most: int) -> dict:
    """The tool that takes up to ``most`` actions at once, each with the fields of ``one``, what
    ``declaration`` returned."""
    fields = dict(one["parameters_json_schema"]["properties"])
    frame = fields.pop("frame")
    return {
        "name": LIST_NAME,
        "description": (
            f"Submit up to {most} actions at once, all planned on the screenshot that frame names. They "
            "run in order, one right after another, with no screenshot and no thinking between them; the "
            f"answer has the result of each, and the next frame. Each has the fields of {TOOL_NAME}. "
            "hold_key does not wait until its keys are up: put a wait of the same duration behind it when "
            "what follows is to come after, and none when it is to come meanwhile. One that is refused "
            "stops those behind it."
        ),
        "parameters_json_schema": {
            "type": "object",
            "properties": {
                "frame": frame,
                "actions": {
                    "type": "array",
                    "minItems": 1,
                    "maxItems": most,
                    "items": {
                        "type": "object",
                        "properties": fields,
                        "required": ["action"],
                        "additionalProperties": False,
                    },
                },
            },
            "required": ["frame", "actions"],
            "additionalProperties": False,
        },
    }


def checked_list(arguments: dict, most: int) -> list[Action]:
    """The actions of a gui_actions call, up to ``most``; ValueError with the reason, and which one, for
    one that the tool does not take. Then none of them runs."""
    given = arguments.get("actions")
    if not isinstance(given, list) or not 1 <= len(given) <= most:
        raise ValueError(f"actions must be a list of 1 to {most} actions")
    actions = []
    for number, each in enumerate(given, 1):
        try:
            actions.append(checked({**each, "frame": arguments.get("frame")}))
        except (TypeError, ValueError) as refused:
            raise ValueError(f"action {number} of {len(given)}: {refused}") from None
    return actions


def checked(arguments: dict) -> Action:
    """A call's action, in its frame's pixels; ValueError with the reason for one the tool does not
    take."""
    name = arguments.get("action")
    if not isinstance(name, str):
        raise ValueError("the action tool needs an object with an action name")  # noqa: TRY004
    if name not in _ACTIONS:
        raise ValueError("unknown GUI function or invalid arguments")
    fields = [*_ACTIONS[name][0].split(), "frame"]
    parameters = {key: value for key, value in arguments.items() if key != "action"}
    if parameters.keys() - {field.removesuffix("?") for field in fields}:
        raise ValueError("unexpected GUI function arguments")
    if {field for field in fields if not field.endswith("?")} - parameters.keys():
        raise ValueError("missing GUI function arguments")
    del parameters["frame"]
    action = Action(ActionType(name), parameters)
    try:
        valid, reason = validate_action(action)
    except OverflowError:
        raise ValueError("a number is too large") from None
    if not valid:
        raise ValueError(reason)
    return action


def desktop_action(action: Action, geometry: FrameGeometry) -> DesktopAction:
    """A checked action, its points mapped from the image of ``geometry`` to desktop pixels."""
    parameters = dict(action.parameters)
    for x, y in (("x", "y"), ("x1", "y1"), ("x2", "y2")):
        if x in parameters:  # and then y too, which the check saw to
            parameters[x], parameters[y] = geometry.image_to_screen_point(
                parameters[x], parameters[y]
            )
    return DesktopAction(type=action.action_type.value, parameters=parameters)


def numbered_frame(
    screenshot: bytes, number: int, screen_size: tuple[int, int]
) -> tuple[bytes, FrameGeometry]:
    """A screenshot as the model gets it: scaled down, with ``FRAME <number>`` in its top-left
    corner, a JPEG as the screenshot is; and its pixels against the screen's."""
    with Image.open(io.BytesIO(screenshot)) as source:
        image = source.convert("RGB")
    if max(image.size) > MAX_SIDE:
        scale = MAX_SIDE / max(image.size)
        size = (max(1, round(image.width * scale)), max(1, round(image.height * scale)))
        image = image.resize(size, Image.Resampling.BILINEAR)
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    font = ImageFont.load_default(size=max(14, min(24, round(min(image.size) / 27))))
    label = f"FRAME {number}"
    left, top, right, bottom = draw.textbbox((0, 0), label, font=font, stroke_width=1)
    draw.rounded_rectangle(
        (2, 2, 2 + right - left + 8, 2 + bottom - top + 6),
        radius=3,
        fill=(20, 20, 20, 235),
        outline=(255, 255, 255, 245),
        width=1,
    )
    draw.text(
        (6, 5),
        label,
        font=font,
        fill=(255, 255, 255, 255),
        stroke_width=1,
        stroke_fill=(0, 0, 0, 230),
    )
    output = io.BytesIO()
    marked = Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB")
    marked.save(output, format="JPEG", quality=95, subsampling=0)
    return output.getvalue(), FrameGeometry(image.size, screen_size=screen_size)
