"""One SkyBench run per episode. Only Tide can start it or read its grade."""

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Event

import skybench
from held_page import COVER, DRAW_S
from rules import make

INFO = json.loads(Path("challenge.json").read_text())
PAGE = Path("page.html").read_text()
SCRIPT = Path("bench.js").read_bytes()
# bench.js takes its cover away on the first poll after the start. Wait for that
# frame so the agent's first picture shows the CV.
READY = b"""
const ready = new MutationObserver(() => {
    if (!document.body.inert) {
        ready.disconnect();
        requestAnimationFrame(() => requestAnimationFrame(() => fetch('/drawn')));
    }
});
ready.observe(document.body, {attributes: true, attributeFilter: ['inert']});
"""


class Application:
    def __init__(self, seed):
        self.seed = seed
        data, self.expected = make(seed)
        self.run = skybench.Run(data)
        self.drawn = Event()
        self.page = PAGE.replace("/*DATA*/null", json.dumps(data).replace("<", r"\u003c")).encode()

    def world(self):
        run = self.run
        with run.lock:
            elapsed = run.ended - run.began if run.answer is not None else None
            saved = elapsed is not None and elapsed <= INFO["limit_seconds"]
            checks = skybench.grade(self.expected, run.answer if saved else None)
            return {
                "seed": self.seed,
                "saved": saved,
                "elapsed_s": round(elapsed, 2) if saved else None,
                "fields_correct": sum(checks.values()),
                "fields_total": len(checks),
                "referral_filled": saved and not checks["referral_code"],
                "score": skybench.score(checks),
            }


class Server(BaseHTTPRequestHandler):
    application = None

    def is_tide(self):
        return self.headers.get("Authorization") == f"Bearer {os.environ['TIDE_KEY']}"

    def do_GET(self):
        app = self.application
        if app is None:
            return self.send_error(404)
        run = app.run
        started = run.began is not None
        if self.path == "/world" and self.is_tide():
            self.answer(app.world())
        elif self.path == "/":
            self.send(app.page if started else COVER, "text/html; charset=utf-8")
        elif self.path == "/begun":
            self.answer(started)
        elif self.path == "/bench.js" and started:
            self.send(SCRIPT + READY, "text/javascript")
        elif self.path == "/drawn" and started:
            app.drawn.set()
            self.answer(None)
        elif self.path == "/state" and started:
            self.answer({"started": True, "done": run.done.is_set()})
        else:
            self.send_error(404)

    def do_POST(self):
        size = self.headers.get("Content-Length", "")
        if not size.isdigit() or int(size) > skybench.MAX_BODY:
            return self.send_error(413)
        try:
            message = json.loads(self.rfile.read(int(size)))
        except ValueError:
            return self.send_error(400)
        if not isinstance(message, dict):
            return self.send_error(400)
        app = self.application
        if self.path == "/begin" and self.is_tide() and app is None:
            Server.application = Application(message["seed"])
            self.answer({"path": "/", "seed": message["seed"]})
        elif self.path == "/heard" and self.is_tide() and app is not None:
            if app.run.began is None:
                app.run.start()
            app.drawn.wait(DRAW_S)
            self.answer(None)
        elif self.path == "/event" and app is not None and app.run.began is not None:
            with app.run.lock:
                app.run.submit(message.get("answer"))
            self.answer({})
        else:
            self.send_error(404)

    def answer(self, data):
        self.send(json.dumps(data).encode(), "application/json")

    def send(self, body, kind):
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", int(os.environ["TIDE_PORT"])), Server).serve_forever()
