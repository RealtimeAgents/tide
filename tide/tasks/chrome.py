"""What the pages of the machine's Chrome show, read over its debugging port, which changes nothing on
the screen. On Linux every start of Chrome has the port (sandbox/linux_desktop.py). On a Mac the task's
desktop.yaml starts Chrome with it, and with a profile that is not its default one, for which Chrome
opens none:

    running:
      - app: Google Chrome
        arguments: [--remote-debugging-port=9230, "--user-data-dir=~/Library/Chrome", --no-first-run]
"""

from __future__ import annotations

import json
import time
import urllib.request
from http.client import HTTPException
from typing import Any

from websockets.exceptions import WebSocketException
from websockets.sync.client import ClientConnection, connect

from tide.tasks.conversation import EpisodeBroken

PORT = 9230
# How long Chrome may run without the port: while it starts, and while it quits.
WITHOUT_PORT_S = 5
# For a page's answer, which a dialog of the page holds back; shorter than the longest gap between
# two looks that an episode survives (conversation.py).
ANSWER_S = 3
LOAD_S = 30  # for the task's own page
DRAW_S = 10  # for it to be drawn after that
# Whether the page was drawn at the width it has: Chrome's window is made wider after it opened, and shows
# white and then the narrow page until a second or two later. One that nobody sees is not drawn. It is asked in a
# world of its own: a page that holds its clock still has a requestAnimationFrame that never calls back.
DRAWN = """document.hidden || window.tideDrawnAt === innerWidth || (requestAnimationFrame(
    () => requestAnimationFrame(() => { window.tideDrawnAt = innerWidth })), false)"""


class Chrome:
    def __init__(self, machine: Any, port: int = PORT):
        """``machine`` as System has it (stage.py)."""
        self._machine = machine
        self._forward = machine.forward(port)
        # Of its debugging port, for this computer: a task's server can sign its user in there.
        self.address = f"http://127.0.0.1:{self._forward.__enter__()}"
        self._open: dict[str, ClientConnection] = {}
        self._number = 0
        self._without_port: float | None = None  # since when it runs like that

    def pages(self) -> list[dict]:
        """The open tabs, the one used last first, each with its id, title and url; none while
        Chrome has no window or does not run. EpisodeBroken when it runs and cannot be read,
        such as after a start without the port."""
        try:
            with urllib.request.urlopen(f"{self.address}/json/list", timeout=5) as answer:
                pages = json.load(answer)
        except (OSError, HTTPException) as error:
            # What it is called on a Mac, and on Linux.
            if self._machine.run("pgrep -x 'Google Chrome|chrome'", check=False).returncode:
                self._without_port = None
                return []
            now = time.monotonic()
            self._without_port = self._without_port or now
            if now - self._without_port > WITHOUT_PORT_S:
                raise EpisodeBroken(f"Chrome runs, but its debugging port fails: {error}") from None
            return []
        self._without_port = None
        return [page for page in pages if page["type"] == "page"]

    def read(self, page: dict, script: str, *, apart: bool = False) -> Any:
        """The value of a JavaScript expression in the page; None while the page is changing. ``apart``:
        with the browser's own functions, whatever the page has put in their place."""
        where = {}
        if apart:
            tree = self._call(page, "Page.getFrameTree") or {}
            frame = tree.get("frameTree", {}).get("frame", {}).get("id", "")
            world = self._call(page, "Page.createIsolatedWorld", frameId=frame, worldName="tide")
            where = {"contextId": (world or {}).get("executionContextId", 0)}
        answer = self._call(
            page, "Runtime.evaluate", expression=script, returnByValue=True, **where
        )
        return (answer or {}).get("result", {}).get("value")

    def _call(self, page: dict, method: str, **params: Any) -> dict | None:
        """What Chrome answers to a call of its DevTools protocol; None while the page is changing."""
        self._number += 1
        call = {"id": self._number, "method": method, "params": params}
        try:
            if page["id"] not in self._open:
                self._open[page["id"]] = connect(
                    f"ws{self.address[4:]}/devtools/page/{page['id']}",
                    max_size=None,
                    open_timeout=ANSWER_S,
                )
            connection = self._open[page["id"]]
            connection.send(json.dumps(call))
            answer = {}
            while answer.get("id") != self._number:
                answer = json.loads(connection.recv(timeout=ANSWER_S))
        except (OSError, TimeoutError, WebSocketException):
            self._open.pop(page["id"], None)
            return None
        return answer.get("result", {})

    def page_at(self, address: str) -> dict | None:
        """The tab that has the page at ``address``, whatever stands after a ``?`` there."""
        place = address.partition("?")[0]
        return next((page for page in self.pages() if page["url"].startswith(place)), None)

    def wait_for(self, address: str) -> None:
        """Return once a tab has loaded the page at ``address`` and drawn it on the screen."""
        deadline, loaded = time.monotonic() + LOAD_S, None
        while time.monotonic() < deadline:
            page = self.page_at(address)
            if page and self.read(page, "document.readyState") == "complete":
                loaded = loaded or time.monotonic()
                if self.read(page, DRAWN, apart=True) or time.monotonic() - loaded > DRAW_S:
                    return
            time.sleep(0.1)
        raise EpisodeBroken(f"Chrome did not show {address} within {LOAD_S} s")

    def put_on_screen(self, address: str) -> None:
        """Return once the screen shows the page at ``address`` as it is now. A page that has drawn itself, by its
        own animation frames, may reach the screen a tenth of a second later, and on a busy computer much later;
        a picture that Chrome takes of it waits until then."""
        page = self.page_at(address)
        if page:
            self._call(page, "Page.captureScreenshot", format="jpeg", quality=1)

    def give_keyboard(self, address: str) -> None:
        """Let the page at ``address`` have the keyboard, which the address bar of a new window may have.
        For a page whose window is in front: it comes to the front by this."""
        page = self.page_at(address)
        if page and not self.read(page, "document.hasFocus()"):
            self._call(page, "Page.bringToFront")

    def close(self) -> None:
        for connection in self._open.values():
            connection.close()
        self._forward.__exit__(None, None, None)
