"""A way into MiniSkydive's floating bar on Windows, for bar.py: Tk draws it, and what Tk draws no other
program can read or fill.

start.sh puts this beside the application's libraries, where its Python runs it whenever it starts. In the
bar's own process it then takes sentences at a port that only this computer reaches, and does with each
what the bar does when somebody types it and presses Return (windows/miniskydive_win.py)."""

import gc
import sys
import time
from socketserver import StreamRequestHandler, TCPServer
from threading import Thread

ADDRESS = ("127.0.0.1", 8791)


def the_bar():
    """The object that is the bar, once it has turned to its server."""
    while True:
        time.sleep(0.2)
        for thing in gc.get_objects():
            if type(thing).__name__ == "MiniSkydiveWindowsClient" and getattr(
                thing, "net_loop", None
            ):
                return thing


def serve():
    bar = the_bar()

    class Sentence(StreamRequestHandler):
        def handle(self):
            if text := self.rfile.read().decode():
                bar.root.after(0, enter, text)

    def enter(text):
        bar.entry.insert("end", text)
        bar._on_submit_text()

    with TCPServer(ADDRESS, Sentence) as door:
        door.serve_forever()


if sys.orig_argv[1:2] and sys.orig_argv[1].endswith("miniskydive_win.py"):
    Thread(target=serve, daemon=True).start()
