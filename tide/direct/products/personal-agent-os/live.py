"""Personal Agent OS's live mode, which takes sentences from say.py besides those it hears.

Its app hears, sees and presses, and starts live_mac.py for the rest. start.sh has it start this file instead
(setup.json in the app). This runs live_mac.py as it is and listens on a socket. A sentence that comes there goes the
way live_mac.py has for typed words, and until it is done whoever sent it is told, in lines of JSON,

    {"shows": "..."}            what live mode puts on the screen
    {"asks": "...", "ago": 0}   what it will not do without a yes, and how many seconds ago it asked. The answer
                                comes back as {"answer": "yes"} or "no"
    {"done": true}              that it has nothing left to do
"""

import functools
import json
import socketserver
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path.home() / "pa-framework/projects/voice-inbox/mac"))
import live_mac  # noqa: E402

SOCKET = Path.home() / ".pa/tide.sock"  # say.py knows it, too
# It holds back a press until the user says yes, and what it would hand to the assistant behind it. Its other
# questions want no answer: whether to wait on for a slow model, which it does anyway, and whether to show what the
# assistant did.
HELD_BACK = ("press", "hand")


class Live(live_mac.Live):
    def __init__(self, *given):
        super().__init__(*given)
        self.lines = []  # what it has shown and no sentence has been told yet
        self.threads = set()  # those at work on something
        self.handed = False  # whether the assistant has something that it has not come back with
        # A question nobody has taken to the user yet: its words, what it is about, when it came.
        self.asked = None
        self.between = threading.RLock()  # held while one thing leads to the next

    def take(self, message):
        goes_on = super().take(message)
        if message.get("ev") == "start":
            SOCKET.unlink(missing_ok=True)
            # Its threads are no daemons: at live mode's end the last sentence still hears of it.
            server = socketserver.ThreadingUnixStreamServer(str(SOCKET), Sentence)
            server.live = self
            threading.Thread(target=server.serve_forever, daemon=True).start()
        return goes_on

    def tick(self):
        with self.between:
            super().tick()

    def spawn(self, what, *given):
        if what == self.send_all:  # runs as long as live mode is on
            super().spawn(what, *given)
            return
        thread = object()

        @functools.wraps(what)
        def counted(*given):
            try:
                what(*given)
            finally:
                self.threads.remove(thread)

        self.threads.add(thread)
        super().spawn(counted, *given)

    def show(self, line):
        super().show(line)
        if line:
            self.lines.append(line)

    def question(self, line):
        super().question(line)
        self.lines.append(line)
        if self.holds_back():
            self.asked = line, self.pending, time.monotonic()

    def answer(self, reply):
        super().answer(reply)
        if reply.get("route") == "assistant":
            self.handed = True
        # It is done, or asks something in the inbox.
        elif (reply.get("pending") or {}).get("kind") == "open":
            self.handed = False

    def holds_back(self):
        return (self.pending or {}).get("kind") in HELD_BACK

    def at_work(self):
        with self.between:
            return bool(
                self.threads
                or self.waiting
                or self.turn.open()
                or self.later
                or self.news
                or self.holds_back()
                or (self.handed and self.away)
            )

    def say(self, words):
        with self.between:
            self.take({"ev": "say", "text": words})


class Sentence(socketserver.StreamRequestHandler):
    def handle(self):
        live = self.server.live
        words = json.loads(self.rfile.readline())["say"]
        if not live.on:
            return
        if words:
            live.say(words)
        while live.on and live.at_work():
            self.tell_shown(live)
            with live.between:  # one of the sentences takes it to the user
                asked, live.asked = live.asked, None
            if asked:
                self.have_confirmed(live, *asked)
            time.sleep(0.05)
        self.tell_shown(live)
        self.tell(done=True)

    def tell(self, **what):
        self.wfile.write(json.dumps(what).encode() + b"\n")

    def tell_shown(self, live):
        """Each line once, also when several sentences wait: together they are one record (run.log)."""
        with live.between:
            while live.lines:
                self.tell(shows=live.lines.pop(0))

    def have_confirmed(self, live, question, about, when):
        self.tell(asks=question, ago=time.monotonic() - when)
        answer = json.loads(self.rfile.readline())["answer"]
        # Another sentence may have settled it, or a minute without an answer.
        if live.pending is about:
            live.say(answer)


live_mac.Live = Live
live_mac.main()
