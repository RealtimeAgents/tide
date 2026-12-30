"""The server of a page that begins by itself as soon as it is loaded, as other benchmarks' pages do. An
adapter puts it beside desktop.yaml, with the page's files in a folder:

    serve: {command: [python3, held_page.py, site, game/index.html?level=2], begin: /begin}

Until the grade says that the user has spoken, with ``self.server.ask("/heard", {})`` in heard(), the page's
address shows a cover. Then the page is loaded in its place, and the answer comes once the screen shows it, so
that nobody's first picture is the cover. ``Math.random`` is seeded, so that one seed makes one world, and a
prelude.js beside this file runs before the page's own scripts. It finds the seed in ``tideSeed``. Where the
folder has an index.html, that is also what an address without a file shows, as an application of a single page
needs that makes its addresses itself.
"""

import json
import os
import re
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Event
from urllib.parse import unquote, urlsplit

COVER = b"""<!doctype html><meta charset="utf-8"><title>Waiting</title>
<body style="margin:0;height:100vh;display:grid;place-items:center;font:24px sans-serif;color:#666">
Waiting for the task to begin<script>
setInterval(async () => { if (await (await fetch("/begun")).json()) location.reload() }, 50)
</script>"""
# mulberry32
RANDOM = """(() => { let a = window.tideSeed = %d; Math.random = () => { a = a + 0x6D2B79F5 | 0; let t = Math.imul(a ^ a >>> 15, 1 | a);
t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296 } })();"""


# Two frames after it has loaded, with the browser's own function, which the page may replace.
DRAWN = """(() => { const frame = requestAnimationFrame.bind(window);
addEventListener("load", () => frame(() => frame(() => fetch("/drawn")))) })();"""
DRAW_S = 7  # tide waits 8 seconds for an answer


class Server(SimpleHTTPRequestHandler):
    page, seed, begun, drawn = "", 0, False, Event()

    def do_GET(self):
        path = unquote(urlsplit(self.path).path).lstrip("/")
        if path == "begun":
            self.answer(json.dumps(Server.begun).encode(), "application/json")
        elif path == "drawn":
            Server.drawn.set()
            self.answer(b"null")
        elif path != urlsplit(Server.page).path:
            super().do_GET()
        elif not Server.begun:
            self.answer(COVER, "text/html; charset=utf-8")
        else:
            prelude = Path(__file__).with_name("prelude.js")
            first = RANDOM % Server.seed + DRAWN + (prelude.read_text() if prelude.exists() else "")
            page = Path(self.translate_path(self.path)).read_text(encoding="utf-8")
            # In its head; where it writes none, behind its doctype, without which it would be laid out as
            # pages were before there was one.
            at = re.search(r"(?is)\A.*?<head(?=[\s>])[^>]*>|\A\s*<!doctype[^>]*>|\A", page).end()
            page = f"{page[:at]}<script>{first}</script>{page[at:]}"
            self.answer(page.encode(), "text/html; charset=utf-8")

    def translate_path(self, path):
        file, single = Path(super().translate_path(path)), Path(self.directory, "index.html")
        return str(single if not (file.exists() or file.suffix) and single.exists() else file)

    def do_POST(self):
        asked = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.headers["Authorization"] != f"Bearer {os.environ['TIDE_KEY']}":
            self.send_error(404)
        elif self.path == "/begin":
            Server.seed = asked["seed"]
            self.answer(json.dumps({"path": f"/{Server.page}", "seed": Server.seed}).encode())
        elif self.path == "/heard":
            Server.begun = True
            Server.drawn.wait(DRAW_S)
            self.answer(b"null")
        else:
            self.send_error(404)

    def answer(self, body, kind="application/json"):
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *what):
        pass


if __name__ == "__main__":
    folder, Server.page = sys.argv[1:]
    where = ("127.0.0.1", int(os.environ["TIDE_PORT"]))
    ThreadingHTTPServer(where, lambda *a: Server(*a, directory=folder)).serve_forever()
