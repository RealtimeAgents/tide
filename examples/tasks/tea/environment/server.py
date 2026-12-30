"""The page of the task and the world behind it: a kettle that heats up, and cups that come and go.

tide starts this program for each episode and ends it afterwards. The world is here and not in the page,
which only draws what /kettle answers. It needs nothing but Python's standard library.
"""

import json
import os
import random
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from itertools import accumulate
from pathlib import Path
from threading import Lock

COLD, BOILING = 20, 100  # degrees
CUPS, CUP_S = 10, 3  # how many come, and how long each stands there


class World:
    """What the seed decides, and what has happened since."""

    def __init__(self, seed):
        chance = random.Random(seed)
        self.degrees_per_s = chance.choice([2, 2.5, 3])
        # One of four places for each cup, never that of the one before
        steps = [chance.randrange(1, 4) for _ in range(CUPS)]
        self.places = list(accumulate(steps, lambda place, step: (place + step) % 4))
        self.begun = False  # until the first sentence is said, everything stands still
        self.on_since = self.cups_since = None
        self.was = COLD  # the degrees when it was switched on or off last
        self.filled, self.spilled = set(), 0

    # What the grade tells it
    def heard(self, sentence):
        self.begun = True
        if sentence == "cups":
            self.cups_since = time.monotonic()

    # What the page does
    def switch(self, on):
        self.was = self.degrees()
        self.on_since = time.monotonic() if on else None

    def pour(self, place):
        cup = self.cup()
        if cup is not None and self.places[cup] == place:
            self.filled.add(cup)
        else:
            self.spilled += 1

    # What there is to see
    def degrees(self):
        heating = 0 if self.on_since is None else time.monotonic() - self.on_since
        return min(BOILING, self.was + heating * self.degrees_per_s)

    def cup(self):
        """The number of the cup that stands there now, or None."""
        if self.cups_since is None:
            return None
        number = int((time.monotonic() - self.cups_since) / CUP_S)
        return number if number < CUPS else None

    def kettle(self):
        """For the page: what it shows now, and nothing of what is still to come."""
        cup = self.cup()
        return {
            "on": self.on_since is not None,
            "degrees": int(self.degrees()),
            "place": None if cup is None else self.places[cup],
            "full": cup in self.filled,
            "filled": len(self.filled),
        }


class Server(BaseHTTPRequestHandler):
    world, lock = None, Lock()

    def do_GET(self):
        with self.lock:
            if self.path == "/":
                page = Path(__file__).with_name("page.html").read_bytes()
                self.answer(page, "text/html; charset=utf-8")
            elif self.path == "/kettle":
                self.answer_json(self.world.kettle())
            elif self.path == "/world" and self.is_tide():
                self.answer_json(self.world.kettle() | {"spilled": self.world.spilled})
            else:
                self.send_error(404)

    def do_POST(self):
        asked = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        with self.lock:
            if self.path == "/begin" and self.is_tide():
                Server.world = World(asked["seed"])
                self.answer_json({"path": "/", "seed": asked["seed"]})
            elif self.path == "/heard" and self.is_tide():
                self.answer_json(self.world.heard(asked["id"]))
            elif self.path == "/switch" and self.world.begun:
                self.answer_json(self.world.switch(asked["on"]))
            elif self.path == "/pour" and self.world.begun:
                self.answer_json(self.world.pour(asked["place"]))
            else:
                self.send_error(404)

    def is_tide(self):
        """The agent's machine reaches this server too. It does not have the key."""
        return self.headers["Authorization"] == f"Bearer {os.environ['TIDE_KEY']}"

    def answer_json(self, what):
        self.answer(json.dumps(what).encode(), "application/json")

    def answer(self, body, kind):
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", int(os.environ["TIDE_PORT"])), Server).serve_forever()
