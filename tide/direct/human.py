"""What a person sees who plays in a product's place (``tide human --env mac:HOST``): the
guest's window, and beside it one page of tide's, with a Start button and then the sentence to do now.

They sit at the Mac. Their hands work in the guest's window, past tide, as a product does; the page is
served here, led to the Mac and opened in its browser, and from Start on it floats above the guest's
window. It shows what the Conversation has said and seen, and takes nothing back but Start, Skip and Done.
"""

from __future__ import annotations

import json
import math
import time
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Event, Thread

from tide.direct.mac import mac_at
from tide.direct.mac_guest import MacGuest, shown_on_mac
from tide.tasks.conversation import Conversation, Line

PAGE = Path(__file__).with_name("human.html")
COUNTDOWN_S = 3  # from Start: the time to go back to the guest's window
RESULT_S = 5  # how long the result waits for the page to have shown it
NEWS_S = 0.05  # how soon the page has what the conversation says


class Page:
    def __init__(self, guest: MacGuest):
        self._guest = guest
        self._conversation: Conversation | None = None
        self._started, self._seen = Event(), Event()
        self._starts_at: float | None = None  # by time.monotonic(), once Start was pressed
        self._skipped: str | None = None
        self._over = False

    def gives_up(self, line: Line) -> bool:
        return self._skipped == line.id

    @contextmanager
    def open(self, conversation: Conversation) -> Iterator[None]:
        """Show it on the Mac and wait for Start; it goes with the context, once it has shown how the
        ``conversation`` came out."""
        self._conversation = conversation
        server = ThreadingHTTPServer(("127.0.0.1", 0), _handler(self))
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            with shown_on_mac(self._guest.host, server.server_port) as address:
                print(f"Play on {mac_at(self._guest.host).called}: {address}", flush=True)
                # The guest is gone once its window was closed or the run stopped.
                while not self._started.wait(1):
                    self._guest.run("true")
                time.sleep(max(0.0, self._starts_at - time.monotonic()))
                try:
                    yield
                finally:
                    self._over = True
                    self._seen.wait(RESULT_S)
        finally:
            server.shutdown()
            server.server_close()

    # ---- the page's side ---------------------------------------------------------------------------
    def state(self) -> dict:
        evaluation = self._conversation.evaluation
        steps = [step for step in self._conversation.steps if step.counts]
        points = [point["reached_at_s"] is not None for s in steps for point in s.checkpoints()]
        return {
            "phase": (
                "over" if evaluation
                else "broken" if self._over
                else "playing" if self._started.is_set()
                else "ready"
            ),
            "starts_in_s": self._starts_at
            and max(0, math.ceil(self._starts_at - time.monotonic())),
            "sentences": len(steps),
            "said": [step.shown() for step in steps if step.said_at_s is not None],
            # The steps of the score: a sentence is one, or as many as it has goals.
            "reached": sum(points),
            "points": len(points),
            "faults": evaluation["faults"] if evaluation else [],
        }  # fmt: skip

    def news(self) -> Iterator[dict]:
        """The state now and after each change, up to the end."""
        shown = None
        while shown is None or shown["phase"] not in ("over", "broken"):
            if (state := self.state()) != shown:
                yield state
                shown = state
            time.sleep(NEWS_S)

    def press(self, button: str, sentence: str) -> None:
        if button == "/start":
            self._starts_at = time.monotonic() + COUNTDOWN_S
            self._started.set()
        elif button == "/skip":
            self._skipped = sentence
        elif button == "/done":
            self._conversation.finished("done", sentence=sentence or None)
        else:
            self._seen.set()


def _handler(page: Page) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        """GET / the page, GET /news what it shows, sent at each change; POST /start, /done, /skip with a
        sentence's id, and /seen once the page shows how it came out."""

        def do_GET(self):
            if self.path != "/news":
                return self._answer(PAGE.read_bytes(), "text/html; charset=utf-8")
            # Sent and not asked for: a browser slows the timers of a page that another window covers,
            # and the clock of a sentence runs from when it is said.
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            with suppress(ConnectionError):  # the page was closed or loaded anew
                for state in page.news():
                    self.wfile.write(f"data: {json.dumps(state)}\n\n".encode())

        def do_POST(self):
            sentence = self.rfile.read(int(self.headers["Content-Length"])).decode()
            page.press(self.path, sentence)
            self._answer(b"", "text/plain")

        def _answer(self, body: bytes, kind: str):
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    return Handler
