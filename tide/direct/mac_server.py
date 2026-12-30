"""Runs in a macOS guest, for mac_machine.py: shows the screen and carries out an agent's actions, as
guest_server/server.py does in the Linux sandbox, and for the same client (sandbox/guest.py). A copy of
tide/entity/actions.py lies beside it, with which it checks the actions.

The mouse and the keyboard are pynput's: it writes any text, counts clicks, and drags while a button is
down. What it lacks is done here: a key that a program holds down does not repeat, as one of a real keyboard
does; digits would be those of the number pad; and an emoji would end the text.
"""

from __future__ import annotations

import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO

PORT = 8765
# A tapped key stays down this long, as in the sandbox: two frames of a page.
TAP_HOLD_S = 1 / 30
# One notch of the wheel moves a page this far, as it does in the sandbox's Chrome.
NOTCH_PX = 120
MOVE_STEP_S = 1 / 60
# Between two letters, so that no application loses one.
LETTER_S = 0.002

# The keys that have a name (sandbox/machine.py), and pynput's names of them.
KEYS = {
    **{name: name for name in ("tab", "space", "backspace", "delete", "home", "end")},
    **{name: name for name in ("ctrl", "shift", "alt")},
    **{f"arrow{way}": way for way in ("left", "right", "up", "down")},
    **{f"f{number}": f"f{number}" for number in range(1, 13)},
    "enter": "enter",
    "escape": "esc",
    "pageup": "page_up",
    "pagedown": "page_down",
    "meta": "cmd",
}
MODIFIERS = ("ctrl", "shift", "alt", "meta")
# What agents call them, too.
OTHER_NAMES = {
    **{way: f"arrow{way}" for way in ("left", "right", "up", "down")},
    **dict.fromkeys(("cmd", "command", "super", "win"), "meta"),
    **dict.fromkeys(("option", "opt"), "alt"),
    "control": "ctrl",
    "return": "enter",
    "esc": "escape",
    "del": "delete",
    "pgup": "pageup",
    "pgdn": "pagedown",
}

# What no desktop can carry out is refused before anything of it is done, with the same limits as in the sandbox
# (guest_server/server.py), so that an action is as good on one system as on the other.
PLACES = range(-(2**15), 2**15)
MAX_TURNS = 5_000
MAX_LETTERS = 40_000  # tide waits 120 s for a text


def impossible(given: dict) -> str | None:
    """Why no desktop can carry out an action with these parameters, which tide has checked; None when one can."""
    for name in ("x", "y", "x1", "y1", "x2", "y2"):
        if name in given and int(given[name]) not in PLACES:
            return f"{name} must be between {PLACES[0]} and {PLACES[-1]}"
    if sum(abs(int(given.get(name, 0))) for name in ("dx", "dy")) > MAX_TURNS:
        return f"scroll dx and dy must be {MAX_TURNS} turns of the wheel or fewer together"
    text = given.get("text", "")
    if "\0" in text:
        return "text must not contain the character NUL"
    if any("\ud800" <= letter <= "\udfff" for letter in text):
        return "text must not contain half of a surrogate pair"
    if len(text) > MAX_LETTERS:
        return f"text must have at most {MAX_LETTERS} characters"
    return None


def named(key: str) -> str:
    """tide's name of ``key``. ValueError when a Mac's keyboard has none such."""
    name = key.strip().lower()
    name = OTHER_NAMES.get(name, name)
    if name not in KEYS and len(name) != 1:
        raise ValueError(f"a Mac has no key {key!r}")
    return name


class Hands:
    """The mouse and the keyboard."""

    def __init__(self):
        from pynput import keyboard, mouse

        self._keyboard, self._mouse = keyboard.Controller(), mouse.Controller()
        self._names, self._code, self._buttons = keyboard.Key, keyboard.KeyCode, mouse.Button
        self._keyboard._mapping = self._places()
        self._repeats = threading.Condition()
        self._held: str | None = None  # the key that repeats
        self._delay_s = self._every_s = 0.0
        threading.Thread(target=self._repeat, daemon=True).start()

    # ---- keys ----------------------------------------------------------------------------------
    @staticmethod
    def _places() -> dict[str, int]:
        """The place on the keyboard of each letter that has one. One that is on the number pad too, whose
        places have the higher numbers, has that of the main part."""
        from pynput._util import darwin

        with darwin.keycode_context() as layout:
            return {darwin.keycode_to_string(layout, place): place for place in range(127, -1, -1)}

    def _key(self, name: str):
        if name in KEYS:
            return getattr(self._names, KEYS[name])
        # By its place on the keyboard: a letter is written as text by pynput while shift is down, as if
        # by the key A.
        place = self._keyboard._mapping.get(name)
        return self._code.from_char(name) if place is None else self._code.from_vk(place)

    def press(self, names: list[str]) -> None:
        for name in names:
            self._keyboard.press(self._key(name))
            if name not in MODIFIERS:
                self._now_held(name)

    def release(self, names: list[str]) -> None:
        for name in names:
            if name == self._held:
                self._now_held(None)
            self._keyboard.release(self._key(name))

    def hold(self, names: list[str], seconds: float) -> None:
        try:
            self.press(names)
            time.sleep(seconds)
        finally:
            self.release(names[::-1])

    def write(self, text: str) -> None:
        for letter in text:
            if ord(letter) > 0xFFFF:
                self._write_long(letter)
            else:
                self._keyboard.type(letter)
            time.sleep(LETTER_S)

    @staticmethod
    def _write_long(letter: str) -> None:
        """One that macOS counts as two, such as an emoji."""
        import Quartz

        for down in (True, False):
            event = Quartz.CGEventCreateKeyboardEvent(None, 0, down)
            Quartz.CGEventKeyboardSetUnicodeString(event, 2, letter)
            Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)

    def set_repeat(self, delay_ms: int, rate_hz: int) -> None:
        with self._repeats:
            self._delay_s, self._every_s = delay_ms / 1000, 1 / rate_hz if rate_hz else 0.0
            self._repeats.notify()

    def _now_held(self, name: str | None) -> None:
        with self._repeats:
            self._held = name
            self._repeats.notify()

    def _repeat(self) -> None:
        """Press the key that is held down again and again, as the last one that went down on a real
        keyboard, until it or another changes."""
        with self._repeats:
            while True:
                if self._held is None or not self._every_s:
                    self._repeats.wait()
                    continue
                name = self._held
                if self._repeats.wait(self._delay_s):
                    continue
                # Asked anew after each wait: it may have come up in the moment the wait ran out.
                while self._held == name:
                    self._press_again(name)
                    if self._repeats.wait(self._every_s):
                        break

    def _press_again(self, name: str) -> None:
        import Quartz

        key = self._key(name)
        with self._keyboard.modifiers as modifiers:
            event = getattr(key, "value", key)._event(modifiers, self._keyboard._mapping, True)
        Quartz.CGEventSetIntegerValueField(event, Quartz.kCGKeyboardEventAutorepeat, 1)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)

    # ---- the mouse -----------------------------------------------------------------------------
    def move(self, x: float, y: float, seconds: float = 0) -> None:
        from_x, from_y = self._mouse.position
        steps = max(1, round(seconds / MOVE_STEP_S))
        for step in range(1, steps + 1):
            share = step / steps
            self._mouse.position = (from_x + (x - from_x) * share, from_y + (y - from_y) * share)
            if seconds:
                time.sleep(seconds / steps)
        # The next event takes its place from where the pointer is, which macOS sets a moment later.
        deadline = time.monotonic() + 0.2
        while self._mouse.position != (x, y) and time.monotonic() < deadline:
            time.sleep(0.001)

    def click(self, button: str, times: int = 1) -> None:
        self._mouse.click(self._buttons[button], times)

    def button_down(self, button: str) -> None:
        self._mouse.press(self._buttons[button])

    def button_up(self, button: str) -> None:
        self._mouse.release(self._buttons[button])

    def scroll(self, right: float, up: float) -> None:
        import Quartz

        event = Quartz.CGEventCreateScrollWheelEvent(
            None, Quartz.kCGScrollEventUnitPixel, 2, round(up * NOTCH_PX), -round(right * NOTCH_PX)
        )
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)

    # ---- an agent's action ---------------------------------------------------------------------
    def act(self, kind: str, given: dict) -> None:
        """Carry out the action ``kind``, whose parameters tide has checked. ValueError for a key a Mac
        does not have, before anything is done."""
        chord = [given["key"]] if given.get("key") else given.get("keys") or []
        keys = [named(part) for item in chord for part in item.split("+")]
        modifiers = [named(part) for part in given.get("modifier", "").split("+") if part]
        button, seconds = given.get("button", "left"), given.get("duration")
        if kind == "type":
            self.write(given["text"])
        elif kind == "key_down":
            self.press(keys)
        elif kind == "key_up":
            self.release(keys)
        elif kind == "hold_key" or (kind == "key" and seconds is not None):
            self.hold(keys, 1.0 if seconds is None else seconds)
        elif kind == "key":
            for number in range(given.get("repeat", 1)):
                if number:
                    time.sleep(TAP_HOLD_S)
                self.hold(keys, TAP_HOLD_S)
        elif kind == "wait":
            time.sleep(seconds or 0)
        elif kind == "drag":
            if "x1" in given:
                self.move(given["x1"], given["y1"])
            self.press(modifiers)
            try:
                self.button_down(button)
                self.move(given["x2"], given["y2"], 0.5 if seconds is None else seconds)
                self.button_up(button)
            finally:
                self.release(modifiers[::-1])
        else:
            if "x" in given:
                self.move(given["x"], given["y"], seconds or 0)
            self.press(modifiers)
            try:
                self._point(kind, button, given)
            finally:
                self.release(modifiers[::-1])

    def _point(self, kind: str, button: str, given: dict) -> None:
        if kind == "scroll":
            self.scroll(given.get("dx", 0), given.get("dy", 0))
        elif kind == "mouse_down":
            self.button_down(button)
        elif kind == "mouse_up":
            self.button_up(button)
        elif kind == "right_click":
            self.click("right")
        elif kind != "move":
            self.click(button, {"click": 1, "double_click": 2, "triple_click": 3}[kind])


class Eyes:
    def look(self) -> bytes:
        """The whole screen as a JPEG, as the sandbox makes it: without the pointer."""
        import Quartz
        from PIL import Image

        image = Quartz.CGDisplayCreateImage(Quartz.CGMainDisplayID())
        if image is None:
            raise RuntimeError("macOS gives no picture of the screen")
        size = Quartz.CGImageGetWidth(image), Quartz.CGImageGetHeight(image)
        pixels = Quartz.CGDataProviderCopyData(Quartz.CGImageGetDataProvider(image))
        row = Quartz.CGImageGetBytesPerRow(image)
        picture = Image.frombuffer("RGBX", size, pixels, "raw", "BGRX", row, 1).convert("RGB")
        file = BytesIO()
        picture.save(file, "JPEG", quality=95, subsampling=0)
        return file.getvalue()


class Server(BaseHTTPRequestHandler):
    hands: Hands
    eyes: Eyes
    # The way from tide is long: a connection serves all requests, and an answer goes off in one piece.
    protocol_version = "HTTP/1.1"
    wbufsize = -1
    disable_nagle_algorithm = True

    def do_GET(self):
        if self.path != "/screenshot":
            self._say(200, "ok")
            return
        taken_at = time.time()
        try:
            picture = self.eyes.look()
        except Exception as error:  # noqa: BLE001 - as below
            self._say(500, "error", message=f"{type(error).__name__}: {error}")
        else:
            self._answer(200, picture, "image/jpeg", {"Taken-At": repr(taken_at)})

    def do_POST(self):
        from actions import Action, ActionType, validate_action

        asked = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/repeat":
            self.hands.set_repeat(asked["delay_ms"], asked["rate_hz"])
            self._say(200, "ok")
            return
        kind, given = asked["action_type"], asked["parameters"] or {}
        fits, why = validate_action(Action(ActionType(kind), given))
        try:
            if refused := impossible(given) if fits else why:
                raise ValueError(refused)
            self.hands.act(kind, given)
        except ValueError as refusal:
            self._say(400, "error", message=str(refusal))
        except Exception as error:  # noqa: BLE001 - whatever it is: tide says that the machine failed
            self._say(500, "error", message=f"{type(error).__name__}: {error}")
        else:
            self._say(200, "ok")

    def _say(self, code: int, status: str, **more) -> None:
        said = {"status": status, "timestamp": time.time(), **more}
        self._answer(code, json.dumps(said).encode(), "application/json", {})

    def _answer(self, code: int, body: bytes, kind: str, more: dict) -> None:
        self.send_response(code)
        headers = {"Content-Type": kind, "Content-Length": str(len(body)), **more}
        for name, value in headers.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def log_request(self, *what):
        pass


if __name__ == "__main__":
    sys.path.insert(0, sys.path[0] + "/packages")
    Server.hands, Server.eyes = Hands(), Eyes()
    ThreadingHTTPServer(("127.0.0.1", PORT), Server).serve_forever()
