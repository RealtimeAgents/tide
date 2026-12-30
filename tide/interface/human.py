"""A person in the agent's place (``tide human``): one page in their browser, with the task's
instruction and a Start button, and then the sandbox's screen.

``HumanPlayer`` is the agent the streaming shell drives, as ExternalAgent (agent_process.py) is for
an agent outside, in front of the same access layer (streaming.py). Start makes its one look, which
starts the scored episode as an agent's first look does; what the user says later comes as a notice.
It submits no action: the person's mouse and keyboard go straight to the sandbox's VNC server, from
the image's noVNC in their browser, as the referee's one action at a time is too slow for a hand.

On its way there the input passes ``InputFilter``. It asks of every press what execute() asks of an
agent's action (GuestEnvironment.refusal) and leaves out one an agent would be refused, says so on
the page in words for a person, and writes every press, release and wheel step into
``human_input.jsonl``, a refused one with the words an agent gets. The pointer's moves pass unasked
and unwritten: the screen recording shows them.

The page has all its words itself, in English and in Chinese, and gets from here only which to show.

The page is on the lane's interface port, 127.0.0.1 only. noVNC's own port in the sandbox still opens
the desktop past all this, as it does in every run.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import struct
import threading
from collections import Counter
from collections.abc import Callable
from pathlib import Path

import requests
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, Response
from starlette.routing import Route, WebSocketRoute
from starlette.websockets import WebSocket, WebSocketDisconnect

from tide.clock import Clock
from tide.entity.actions import Action, ActionType
from tide.interface.server import HOST, InterfaceServer
from tide.interface.streaming import StreamingAccess
from tide.protocol.look import LookRequest, UserMessage
from tide.protocol.schema import Notice
from tide.sandbox.actions import MODIFIER_KEYS, GuestEnvironment
from tide.sandbox.machine import Machine, Screen
from tide.tasks.contract import Task

PAGE = Path(__file__).with_name("human.html")
INPUT_LOG = "human_input.jsonl"
NEWS_S = 0.05  # how soon the page has the task's next sentence
# In order: Start was pressed; the episode runs and the input goes through; it ended.
PHASES = ("ready", "starting", "playing", "ended")
# How the terminal says the result.
OUTCOMES = {
    "pass": "Passed",
    "fail": "Not passed",
    "timeout": "Not passed: the time ran out",
    "error": "The run failed, so there is no result",
}
DETAILS = {
    "reason": "reason: {}",
    "score": "score {} of {}",
    "checks": "{} of {} checks met",
    "fault": "{}",
    "progress": "progress {}",
    "ended": "ended after {} s",
}


class HumanPlayer:
    """One episode's person, who plays on ``machine``'s screen. ``environment`` gives the episode's
    GuestEnvironment, which the runner makes once the person has started. ``port`` is the lane's
    interface port. Where the ``task`` has sentences, the page shows one after another, as they are
    said, and the person can skip one, and say that they have finished one that is judged once."""

    def __init__(
        self,
        access: StreamingAccess,
        clock: Clock,
        *,
        port: int,
        episode_dir: Path,
        machine: Machine,
        environment: Callable[[], GuestEnvironment],
        task: Task,
    ) -> None:
        self._access = access
        self._clock = clock
        self._environment = environment
        self._task = task
        self._sheet = access.sheet()
        self._server = _PageServer(self, clock, port, machine.screen())
        self._started = clock.event()
        self._phase = "ready"
        self._phase_lock = threading.Lock()  # it moves on several threads
        self._messages: list[str] = []  # what the user said while the person played
        self._result: dict | None = None
        self._log = (episode_dir / INPUT_LOG).open("w")
        self._counts: Counter[str] = Counter()
        self._first_at_s: float | None = None

    # ---- the runner's side ----------------------------------------------------------------------

    def start(self) -> None:
        """Serve the page and return once the person has pressed Start, however long they read."""
        self._server.start()
        print(f"Play: {self._server.url.replace(HOST, 'localhost')}", flush=True)
        self._clock.wait(self._started, None)
        self._clock.start_thread(self._look, name="human-player")

    def close(self) -> None:
        """After the episode's snapshot, and once more in the runner's cleanup. The page stays up for
        the result."""
        self._enter("ended")
        self._log.close()

    def recorded(self) -> dict:
        """The run summary's section on what the person did, without what was refused."""
        presses = {kind: self._counts[kind] for kind in ("key_down", "mouse_down", "scroll")}
        return {
            "artifact": INPUT_LOG,
            "actions": sum(presses.values()),
            **presses,
            "refused": self._counts["refused"],
            "first_action_at_s": self._first_at_s,
        }

    def finish(self, summary: dict) -> None:
        """Show how the run came out, on the page and on standard output, and close the server."""
        details = result_details(summary)
        self._result = {"outcome": summary["outcome"], "details": details}
        self._server.tell_state()
        said = [DETAILS[name].format(*values) for name, *values in details]
        print("Result: " + "; ".join([OUTCOMES[summary["outcome"]], *said]), flush=True)
        self._server.close()

    # ---- the page's side --------------------------------------------------------------------------

    def bind_notify(self, notify: Callable[[Notice], bool]) -> None:
        """The access layer's notices come here, not to a channel of the server's."""
        self._access.bind_notify(self._heard)

    def begin(self) -> None:
        """The person pressed Start."""
        self._enter("starting")
        self._started.set()

    @property
    def playing(self) -> bool:
        return self._phase == "playing"

    def state(self) -> dict:
        """All the page shows. ``time_left_s`` and ``time_limit_s`` are real seconds."""
        tempo, limit_s = self._sheet.rules.tempo or 1.0, self._sheet.limits.time_s
        state = {
            "phase": self._phase,
            "goal": self._sheet.task.goal,
            "time_limit_s": limit_s / tempo,
            "tempo": tempo,
            "user_messages": self._messages,
            "result": self._result,
            "said": self._task.sentences(),
        }
        if self.playing:
            state["time_left_s"] = (limit_s - self._at_s()) / tempo
        return state

    def skip(self, sentence: str) -> None:
        """The person pressed Skip."""
        self._task.skip(sentence)

    def done(self, sentence: str) -> None:
        """The person says that they have finished with this sentence."""
        self._task.agent_finished("done", sentence=sentence or None)

    def allows(self, action: Action, kind: str, parameters: dict) -> bool:
        """Whether a press goes to the sandbox: ``action`` is what an agent would do in its place.
        It is written down as ``kind`` with ``parameters`` either way."""
        env = self._environment()
        at_s = self._at_s()
        refusal = env.refusal(action)
        self.write(kind, parameters, at_s, refusal)
        if refusal is not None:
            self._server.tell_refused(refusal.case)
        elif action.action_type == ActionType.KEY:
            env.action_policy.ensure_focus()
        return refusal is None

    @property
    def clicks_only(self) -> bool:
        """Whether the task takes clicks and no drags, so that a press of the person's can only be a
        click."""
        return "mouse_down" in self._environment().action_policy.blocked_pointer_actions

    def let_go_at(self, x: int, y: int) -> tuple[int, int]:
        """Where a button goes up that the person lets go at (x, y): there, or at the nearest point
        of the page or the application's main window, outside which an agent cannot let go. A link
        dropped on Chrome's tabs would open."""
        env = self._environment()
        if env.refusal(Action(ActionType.MOUSE_UP, {"x": x, "y": y})) is None:
            return x, y
        left, top, width, height = env.action_policy.pointer_region()[0]
        return min(max(x, left), left + width - 1), min(max(y, top), top + height - 1)

    def write(self, kind: str, parameters: dict, at_s: float | None = None, refusal=None) -> None:
        """One line of human_input.jsonl: an action type and its parameters, as an agent's are named,
        and when, in seconds of the world since the episode started."""
        at_s = self._at_s() if at_s is None else at_s
        line = {"at_s": round(at_s, 3), "type": kind, "parameters": parameters}
        if refusal is not None:
            line["refused"] = str(refusal)
        elif self._first_at_s is None:
            self._first_at_s = line["at_s"]
        self._counts["refused" if refusal is not None else kind] += 1
        self._log.write(json.dumps(line) + "\n")

    def _at_s(self) -> float:
        env = self._environment()
        return env.clocks.world(self._clock.time()) - env.t0

    def _look(self) -> None:
        """The player's one look, answered once the episode runs."""
        self._access.look(LookRequest())
        self._environment().pin_key_repeat()
        self._enter("playing")
        shown = self._task.sentences()
        while shown is not None and self.playing:
            if (said := self._task.sentences()) != shown:
                shown = said
                self._server.tell_state()
            self._clock.sleep(NEWS_S)

    def _heard(self, notice: Notice) -> bool:
        if isinstance(notice, UserMessage):
            self._messages.append(notice.text)
            self._server.tell_state()
        else:
            self._enter("ended")
        return True

    def _enter(self, phase: str) -> None:
        """Move on to ``phase``, never back."""
        with self._phase_lock:
            if PHASES.index(phase) <= PHASES.index(self._phase):
                return
            self._phase = phase
        self._server.tell_state()

    def __getattr__(self, name: str):
        return getattr(self._access, name)


def result_details(summary: dict) -> list[tuple[str, ...]]:
    """What the task's evaluation says beside the outcome, a line each: its name in DETAILS, and what
    goes into it."""
    evaluation = summary["verification"] or {}
    details = []
    if summary["error_reason"] is not None:
        details.append(("reason", summary["error_reason"]))
    if evaluation.get("score_best") is not None:
        details.append(("score", f"{evaluation['score_best']:g}", f"{evaluation['target']:g}"))
    if "checks" in evaluation:
        met = list(evaluation["checks"].values())
        details.append(("checks", f"{sum(met)}", f"{len(met)}"))
    if "steps" in evaluation:
        details += [("fault", fault) for fault in evaluation["faults"]]
    if summary["progress"] is not None:
        details.append(("progress", f"{summary['progress']:.0%}"))
    if summary["world_time_s"] is not None:
        details.append(("ended", f"{summary['world_time_s']:.0f}"))
    return details


# The client's messages of the VNC protocol (RFC 6143, 7.5) that noVNC sends, by their first byte.
SET_ENCODINGS, KEY, POINTER, CUT_TEXT = 2, 4, 5, 6
DISPLAY_LENGTHS = {0: 20, 3: 10}  # the pixel format, and a request for the screen's changes
# Before them: the protocol's version, the security type and whether to share the desktop.
GREETING = 12 + 1 + 1
BUTTONS = {1: "left", 2: "middle", 4: "right"}
# The wheel's buttons, as the dx and dy of a scroll action.
WHEEL = {8: (0, 1), 16: (0, -1), 32: (-1, 0), 64: (1, 0)}
# X key symbols beside the printable ones, by the names of an agent's keys.
KEYSYMS = {
    0xFF08: "backspace", 0xFF09: "tab", 0xFF0D: "enter", 0xFF1B: "escape", 0xFFFF: "delete",
    0xFF50: "home", 0xFF51: "left", 0xFF52: "up", 0xFF53: "right", 0xFF54: "down",
    0xFF55: "pageup", 0xFF56: "pagedown", 0xFF57: "end", 0xFF63: "insert",
    0xFFE1: "shift", 0xFFE2: "shift", 0xFFE3: "ctrl", 0xFFE4: "ctrl", 0xFFE9: "alt", 0xFFEA: "alt",
    0xFFE7: "meta", 0xFFE8: "meta", 0xFFEB: "meta", 0xFFEC: "meta",
    **{0xFFBE + n: f"f{n + 1}" for n in range(12)},
    # The number pad.
    0xFF8D: "enter", 0xFF95: "home", 0xFF96: "left", 0xFF97: "up", 0xFF98: "right", 0xFF99: "down",
    0xFF9A: "pageup", 0xFF9B: "pagedown", 0xFF9C: "end", 0xFF9E: "insert", 0xFF9F: "delete",
    0xFFAA: "*", 0xFFAB: "plus", 0xFFAD: "-", 0xFFAE: ".", 0xFFAF: "/",
    **{0xFFB0 + n: str(n) for n in range(10)},
}  # fmt: skip


def key_name(keysym: int) -> str | None:
    """An X key symbol as an agent names the key; None for one no agent has a name for: the lock
    keys, whose effect is in the symbols already, and the media and browser keys."""
    if keysym in KEYSYMS:
        return KEYSYMS[keysym]
    if 0x20 <= keysym <= 0xFF:
        character = chr(keysym)
    elif keysym >> 24 == 1:  # any other Unicode character
        character = chr(keysym & 0xFFFFFF)
    else:
        return None
    return {" ": "space", "+": "plus"}.get(character, character.lower())


class InputFilter:
    """One browser's messages to the VNC server, read as they pass. The ones about the screen go on as
    they are, the clipboard's never, and input only while the person plays and as the player
    allows it."""

    def __init__(self, player: HumanPlayer) -> None:
        self._player = player
        self._greeting = GREETING  # bytes of it still to come
        self._unread = b""  # the start of a message whose end is still to come
        self._keys: dict[int, str] = {}  # down in the sandbox, by key symbol
        self._refused_keys: set[int] = set()  # down on the person's keyboard alone
        self._buttons = 0  # down on the person's mouse, a bit each
        self._refused_buttons = 0  # those of them the sandbox does not have down
        self._at = (0, 0)
        self._click_at: tuple[int, int] | None = None  # where a click that is under way stays

    def feed(self, data: bytes) -> bytes:
        """What goes on to the VNC server of the browser's next bytes."""
        passed = bytearray(data[: self._greeting])
        self._unread += data[self._greeting :]
        self._greeting -= len(passed)
        while self._unread and len(self._unread) >= (length := self._length()):
            message, self._unread = self._unread[:length], self._unread[length:]
            passed += self._passed(message)
        return bytes(passed)

    def let_go(self) -> bytes:
        """The releases of what is still down, for a browser that has gone."""
        if not self._player.playing:
            return b""
        ups = [self._key(struct.pack("!BBHI", KEY, 0, 0, keysym)) for keysym in list(self._keys)]
        if self._buttons:
            ups.append(self._pointer(struct.pack("!BBHH", POINTER, 0, *self._at)))
        return b"".join(ups)

    def _length(self) -> int:
        """Of the message ``_unread`` starts with; where its own bytes give it, at least theirs."""
        kind = self._unread[0]
        if kind == SET_ENCODINGS:
            return 4 + 4 * int.from_bytes(self._unread[2:4])
        if kind == CUT_TEXT:
            return 8 + int.from_bytes(self._unread[4:8])
        return {KEY: 8, POINTER: 6, **DISPLAY_LENGTHS}[kind]

    def _passed(self, message: bytes) -> bytes:
        kind = message[0]
        if kind == SET_ENCODINGS or kind in DISPLAY_LENGTHS:
            return message
        if kind == CUT_TEXT or not self._player.playing:
            return b""
        return self._key(message) if kind == KEY else self._pointer(message)

    def _key(self, message: bytes) -> bytes:
        _, down, _, keysym = struct.unpack("!BBHI", message)
        name = key_name(keysym)
        if not down:
            self._refused_keys.discard(keysym)
            if self._keys.pop(keysym, None) is None:
                return b""
            self._player.write("key_up", {"key": name})
            return message
        # A key down already is the browser's key repeat: the desktop has its own, as for an agent.
        if name is None or keysym in self._keys or keysym in self._refused_keys:
            return b""
        # With every key held: the desktop repeats the last one, so Ctrl after w is Ctrl+w too.
        chord = Action(ActionType.KEY, {"keys": [*self._keys.values(), name]})
        if not self._player.allows(chord, "key_down", {"key": name}):
            self._refused_keys.add(keysym)
            return b""
        self._keys[keysym] = name
        return message

    def _pointer(self, message: bytes) -> bytes:
        _, buttons, x, y = struct.unpack("!BBHH", message)
        pressed, released = buttons & ~self._buttons, self._buttons & ~buttons
        if self._click_at is not None:
            x, y = self._click_at
        self._buttons, self._at = buttons, (x, y)
        for bit, button in BUTTONS.items():
            parameters = {"x": x, "y": y, "button": button}
            if pressed & bit:
                action = Action(ActionType.MOUSE_DOWN, parameters)
                if self._player.clicks_only:
                    action = Action(ActionType.CLICK, parameters)
                    self._click_at = (x, y)
                if not self._player.allows(action, "mouse_down", parameters):
                    self._refused_buttons |= bit
            elif released & bit & ~self._refused_buttons:
                x, y = self._player.let_go_at(x, y)
                self._player.write("mouse_up", {"x": x, "y": y, "button": button})
        for bit, (dx, dy) in WHEEL.items():
            if pressed & bit:
                parameters = {"x": x, "y": y, "dx": dx, "dy": dy}
                if modifiers := [name for name in self._keys.values() if name in MODIFIER_KEYS]:
                    parameters["modifier"] = "+".join(modifiers)
                if not self._player.allows(
                    Action(ActionType.SCROLL, parameters), "scroll", parameters
                ):
                    self._refused_buttons |= bit
        self._refused_buttons &= buttons
        if not buttons:
            self._click_at = None
        return struct.pack("!BBHH", POINTER, buttons & ~self._refused_buttons, x, y)


class _PageServer(InterfaceServer):
    """The interface's server with the person's page on it in place of the agent's tools.

    GET  /               the page (human.html)
    GET  /novnc/{path}   noVNC's files, from the web server of the sandbox's image
    POST /start          the Start button
    POST /skip           the Skip button, with the sentence's id
    POST /done           the button of a sentence that is judged once, with its id
    WS   /notices        HumanPlayer.state, when it opens and at each change, and which refusal it was
    WS   /screen         the VNC connection, its input filtered
    """

    def __init__(self, player: HumanPlayer, clock: Clock, port: int, screen: Screen):
        super().__init__(player, clock, answer_s=0, port=port)
        self._player = player
        self._screen_ports = screen
        self._app = Starlette(
            routes=[
                Route("/", lambda request: FileResponse(PAGE)),
                Route("/novnc/{path:path}", self._novnc),
                Route("/start", self._start, methods=["POST"]),
                Route("/skip", self._skip, methods=["POST"]),
                Route("/done", self._done, methods=["POST"]),
                WebSocketRoute("/notices", self._notices),
                WebSocketRoute("/screen", self._screen),
            ]
        )

    def tell_state(self) -> None:
        """Send every open page the player's state, from any thread; nothing to do when start
        failed. It is read on the server's, so that none comes after a newer one."""
        if not self._serving:
            return
        self._loop.call_soon_threadsafe(lambda: self._broadcast(json.dumps(self._player.state())))

    def tell_refused(self, case: str) -> None:
        self._loop.call_soon_threadsafe(self._broadcast, json.dumps({"refused": case}))

    async def _guard(self, scope, receive, send) -> None:
        # A person's browser has no token to show.
        await self._app(scope, receive, send)

    def _novnc(self, request: Request) -> Response:
        url = f"http://{HOST}:{self._screen_ports.novnc_port}/{request.path_params['path']}"
        answer = requests.get(url, timeout=10)
        return Response(
            answer.content, answer.status_code, media_type=answer.headers.get("Content-Type")
        )

    async def _start(self, request: Request) -> Response:
        self._player.begin()
        return Response(status_code=204)

    async def _skip(self, request: Request) -> Response:
        self._player.skip((await request.body()).decode())
        return Response(status_code=204)

    async def _done(self, request: Request) -> Response:
        self._player.done((await request.body()).decode())
        return Response(status_code=204)

    async def _notices(self, websocket: WebSocket) -> None:
        # Sent once this returns to the loop, which it first does with the page among the listeners.
        self.tell_state()
        await super()._notices(websocket)

    async def _screen(self, websocket: WebSocket) -> None:
        await websocket.accept(subprotocol="binary")
        reader, writer = await asyncio.open_connection(HOST, self._screen_ports.vnc_port)
        inputs = InputFilter(self._player)

        async def show():
            with contextlib.suppress(WebSocketDisconnect):
                while data := await reader.read(1 << 16):
                    await websocket.send_bytes(data)

        showing = asyncio.create_task(show())
        loop = asyncio.get_running_loop()
        try:
            while True:
                data = await websocket.receive_bytes()
                # On a worker thread: what the player asks of the page or the window takes a while.
                writer.write(await loop.run_in_executor(None, inputs.feed, data))
        except WebSocketDisconnect:
            writer.write(await loop.run_in_executor(None, inputs.let_go))
        finally:
            showing.cancel()
            writer.close()
