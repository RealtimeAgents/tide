import io
import os
import subprocess
import time

import pyautogui
from flask import Flask, Response, jsonify, request

# A copy beside this file in the image (images/sandbox.def): the same check as tide's own.
from tide.entity.actions import Action, ActionType, validate_action

app = Flask(__name__)
pyautogui.FAILSAFE = False
pyautogui.PAUSE = 0.05
# A tapped key stays down this long: two 60 Hz frames, so at least one frame boundary falls
# inside the press even with frame jitter. The token clock holds a tap for one rendered frame.
TAP_HOLD_S = 1.0 / 30.0
# From one typed character to the next, half of it with the key up. Blender takes a key that comes down
# again within 2 ms for one that is held, and drops it: at 2 ms here "1.44" became "1.4".
_TYPE_DELAY_MS = 4
# How long programs have to read the characters typed before their keys are given to others.
_READ_S = 0.3
# The keys that the layout leaves empty, the one used longest ago first (_give_keys).
_spare_keys = []

# What no desktop can carry out is refused before anything of it is done, as the agent's own mistake.
# X11 has 16 bits for each number of a place.
PLACES = range(-(2**15), 2**15)
# A turn of the wheel takes 0.8 ms, and a scroll has 10 s (tide's entity/config.py GUEST_REQUEST_S).
MAX_TURNS = 5_000
# A text has 120 s (tide's sandbox/guest.py). A character takes this long, and so does giving the empty
# keys to others (_give_keys).
MAX_TYPING_S, CHARACTER_S, HAND_OVER_S = 110, 0.00275, 0.35
# xdotool gets a text as one argument, of which Linux takes 128 KiB with the zero byte at its end.
MAX_BYTES = 128 * 1024 - 1

# What this server runs: tide itself holds keys between two actions and ends an episode.
_ACTIONS = {kind.value for kind in ActionType} - {"key_down", "key_up", "done", "fail"}

_KEY_ALIASES = {
    "arrowleft": "left",
    "arrowright": "right",
    "arrowup": "up",
    "arrowdown": "down",
    "space": "space",
    "enter": "enter",
    "return": "enter",
    "backspace": "backspace",
    "delete": "delete",
    "escape": "escape",
    "tab": "tab",
    "shift": "shift",
    "control": "ctrl",
    "ctrl": "ctrl",
    "alt": "alt",
    "pageup": "pageup",
    "pagedown": "pagedown",
    "meta": "win",
    "super": "win",
    "cmd": "win",
    "command": "win",
}


def _is_supported_key(key):
    mapping = getattr(getattr(pyautogui, "platformModule", None), "keyboardMapping", None)
    if isinstance(mapping, dict):
        return bool(mapping.get(key))  # 0 is a key that the keyboard of this display does not have
    return key in getattr(pyautogui, "KEYBOARD_KEYS", ())


def _normalize_key_name(key):
    value = _KEY_ALIASES.get(key.lower(), key)
    if len(value) == 1 and value.isalpha():
        value = value.lower()
    if len(value) > 1:
        value = value.lower()
    if not _is_supported_key(value):
        raise ValueError(f"unsupported key for pyautogui: {key!r} (normalized: {value!r})")
    return value


def _key_names(items):
    """pyautogui's names of the keys in ``items``, each one key or several joined by '+'."""
    return [_normalize_key_name(part.strip()) for item in items for part in item.split("+")]


def _impossible(params):
    """Why no desktop can carry out an action with these ``params``, which validate_action has passed;
    None when one can."""
    for name in ("x", "y", "x1", "y1", "x2", "y2"):
        if name in params and int(params[name]) not in PLACES:
            return f"{name} must be between {PLACES[0]} and {PLACES[-1]}"
    if sum(abs(int(params.get(name, 0))) for name in ("dx", "dy")) > MAX_TURNS:
        return f"scroll dx and dy must be {MAX_TURNS} turns of the wheel or fewer together"
    text = params.get("text", "")
    if "\0" in text:
        return "text must not contain the character NUL"
    if any("\ud800" <= character <= "\udfff" for character in text):
        return "text must not contain half of a surrogate pair"
    if len(text.encode()) > MAX_BYTES:
        return f"text must have at most {MAX_BYTES} bytes in UTF-8"
    hand_overs = sum(bool(others) for _, others in _parts(text))
    if (takes_s := len(text) * CHARACTER_S + hand_overs * HAND_OVER_S) > MAX_TYPING_S:
        return (
            f"text must be typed within {MAX_TYPING_S} s, and this one takes about {takes_s:.0f} s"
        )
    return None


def _with_modifier(keys, callback):
    pressed = []
    try:
        for key in keys:
            pyautogui.keyDown(key)
            pressed.append(key)
        return callback()
    finally:
        for key in reversed(pressed):
            pyautogui.keyUp(key)


def _type(text):
    """Types ``text`` with one call of xdotool, or with several when it has more characters beyond ASCII than
    there are keys to give them."""
    # A call for each character would cost pyautogui's PAUSE each time, so that a script of several KB outlasts
    # the client's timeout. xdotool keeps newlines, tabs and shell metacharacters as they are.
    for part, others in _parts(text):
        if others:
            _give_keys(others)
        subprocess.run(
            ["xdotool", "type", "--clearmodifiers", "--delay", str(_TYPE_DELAY_MS), "--", part],
            check=True,
        )


def _parts(text):
    """``text`` in parts, each with those of its characters beyond ASCII: no more than there are keys to give
    them."""
    part, others = "", set()
    for char in text:
        if not char.isascii() and char not in others:
            if len(others) == max(1, len(_empty_keys())):
                yield part, others
                part, others = "", set()
            others.add(char)
        part += char
    yield part, others


def _layout():
    """What each key types: the numbers X has for the characters (keysyms), by the key's own."""
    x = pyautogui.platformModule._display
    first, last = x.display.info.min_keycode, x.display.info.max_keycode
    return dict(enumerate(x.get_keyboard_mapping(first, last - first + 1), first))


def _empty_keys():
    if not _spare_keys:
        _spare_keys.extend(key for key, symbols in _layout().items() if not any(symbols))
    return _spare_keys


def _give_keys(chars):
    """Put each of ``chars`` that no key types on an empty key, and leave it there.

    xdotool would do so for the moment of the stroke alone. A program asks what a key types only when it comes to
    the stroke, and by then the key was empty again, or had the next character: "Let’s" became "Lets".
    """
    layout, spare = _layout(), _empty_keys()
    wanted = {ord(char) if ord(char) < 0x100 else 0x01000000 | ord(char) for char in chars}
    missing = wanted.difference(*layout.values())
    kept = [key for key in spare if wanted.intersection(layout[key])]
    given = [key for key in spare if key not in kept][: len(missing)]
    if any(any(layout[key]) for key in given):
        time.sleep(_READ_S)
    x = pyautogui.platformModule._display
    for key, symbol in zip(given, missing):
        x.change_keyboard_mapping(key, [[symbol, symbol]])
    x.sync()
    spare[:] = [key for key in spare if key not in kept + given] + kept + given


def _refused(message):
    return jsonify({"status": "error", "message": message}), 400


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "healthy", "timestamp": time.time()})


@app.route("/screenshot", methods=["GET"])
def screenshot():
    # Before the grab, so that the picture is never older than it says.
    taken_at = time.time()
    img = pyautogui.screenshot()
    buffer = io.BytesIO()
    # The only encoding on the picture's way to the agent. Full colour resolution (4:4:4) keeps
    # small coloured text clean.
    img.save(buffer, format="JPEG", quality=95, subsampling=0)
    return Response(buffer.getvalue(), mimetype="image/jpeg", headers={"Taken-At": repr(taken_at)})


@app.route("/action", methods=["POST"])
def execute_action():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return _refused("request body must be a JSON object")
    action_type = data.get("action_type")
    if action_type not in _ACTIONS:
        return _refused(f"Unknown action: {action_type}")
    params = data.get("parameters")
    ok, reason = validate_action(Action(ActionType(action_type), params))
    if not ok:
        return _refused(reason)
    params = params or {}
    if reason := _impossible(params):
        return _refused(reason)
    try:
        keys = _key_names([params["key"]] if params.get("key") else params.get("keys") or [])
        modifiers = _key_names([params["modifier"]] if "modifier" in params else [])
    except ValueError as exc:
        return _refused(str(exc))

    try:
        if action_type == "click":
            _with_modifier(
                modifiers,
                lambda: pyautogui.click(
                    x=params.get("x"), y=params.get("y"), button=params.get("button", "left")
                ),
            )
        elif action_type == "right_click":
            _with_modifier(
                modifiers, lambda: pyautogui.rightClick(x=params.get("x"), y=params.get("y"))
            )
        elif action_type == "double_click":
            _with_modifier(
                modifiers, lambda: pyautogui.doubleClick(x=params.get("x"), y=params.get("y"))
            )
        elif action_type == "triple_click":
            _with_modifier(
                modifiers,
                lambda: pyautogui.click(
                    x=params.get("x"), y=params.get("y"), clicks=3, interval=0.1, button="left"
                ),
            )
        elif action_type == "mouse_down":
            if "x" in params:
                pyautogui.moveTo(params["x"], params["y"], duration=params.get("duration", 0.0))
            pyautogui.mouseDown(button=params.get("button", "left"))
        elif action_type == "mouse_up":
            if "x" in params:
                pyautogui.moveTo(params["x"], params["y"], duration=params.get("duration", 0.0))
            pyautogui.mouseUp(button=params.get("button", "left"))
        elif action_type == "type":
            _type(params["text"])
        elif action_type in ("key", "hold_key"):
            if action_type == "hold_key" or "duration" in params:
                pressed = []
                try:
                    for key in keys:
                        pyautogui.keyDown(key)
                        pressed.append(key)
                    time.sleep(params.get("duration", 1.0))
                finally:
                    for key in reversed(pressed):
                        pyautogui.keyUp(key)
            else:
                # pyautogui.press/hotkey release at once, so games that read key state once per
                # frame rarely see the tap. Keep each tap down, and up again, across a frame.
                for index in range(params.get("repeat", 1)):
                    if index:
                        time.sleep(TAP_HOLD_S)
                    pressed = []
                    try:
                        for key in keys:
                            pyautogui.keyDown(key, _pause=False)
                            pressed.append(key)
                        time.sleep(TAP_HOLD_S)
                    finally:
                        for key in reversed(pressed):
                            pyautogui.keyUp(key, _pause=False)
        elif action_type == "scroll":

            def scroll():
                pyautogui.scroll(params.get("dy", 0), x=params.get("x"), y=params.get("y"))
                if params.get("dx", 0):
                    pyautogui.hscroll(params["dx"], x=params.get("x"), y=params.get("y"))

            _with_modifier(modifiers, scroll)
        elif action_type == "move":
            pyautogui.moveTo(x=params["x"], y=params["y"], duration=params.get("duration", 0.0))
        elif action_type == "drag":
            if "x1" in params:
                pyautogui.moveTo(params["x1"], params["y1"])
            _with_modifier(
                modifiers,
                lambda: pyautogui.dragTo(
                    params["x2"],
                    params["y2"],
                    duration=params.get("duration", 0.5),
                    button=params.get("button", "left"),
                ),
            )
        elif action_type == "wait":
            time.sleep(params.get("duration", 0.0))

        return jsonify({"status": "ok", "timestamp": time.time()})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500


@app.route("/execute", methods=["POST"])
def execute_command():
    data = request.json
    cmd = data["command"]
    timeout = data.get("timeout", 30)

    try:
        result = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout)
        return jsonify(
            {
                "stdout": result.stdout,
                "stderr": result.stderr,
                "returncode": result.returncode,
                "timestamp": time.time(),
            }
        )
    except subprocess.TimeoutExpired:
        return jsonify(
            {
                "stdout": "",
                "stderr": "Command timed out",
                "returncode": -1,
                "timestamp": time.time(),
            }
        )
    except Exception as e:
        return jsonify(
            {
                "stdout": "",
                "stderr": str(e),
                "returncode": -1,
                "timestamp": time.time(),
            }
        ), 500


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.environ.get("GUEST_AGENT_PORT", "5000")))
