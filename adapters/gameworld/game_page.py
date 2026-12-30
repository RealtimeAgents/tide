"""Serves a GameWorld game, in a page that loads it and holds it still until the task begins (play.html).

python3 game_page.py game index.html?level=1      the game's folder, and its page

GameWorld gives every document of the browser some scripts before those of the game: its clock, which it
can stop, and a Math.random with a seed (before_the_game.js). Here the server writes them into the pages.
"""

import json
import os
import sys
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from held_page import Server

HERE = Path(__file__).parent
# The game has what is in its folder and nothing else, so that it is the same with and without internet.
ALONE = "default-src 'self' 'unsafe-inline' 'unsafe-eval' data: blob:"


class Game(Server):
    game = ""  # the address of its page, below ours

    def do_GET(self):
        path = unquote(urlsplit(self.path).path).lstrip("/")
        if path == Server.page:
            page = (HERE / path).read_text().replace("{game}", self.game)
            hooks = (HERE / "hooks.json").read_text()
            self.answer(page.replace("HOOKS = {}", f"HOOKS = {hooks}").encode(), "text/html")
        elif path.endswith(".html"):
            self.answer(self.with_scripts(Path(self.directory, path)), "text/html; charset=utf-8")
        else:
            super().do_GET()

    def with_scripts(self, file):
        scripts = (HERE / "before_the_game.js").read_text()
        scripts = scripts.replace("__RANDOM_SEED__", json.dumps(Server.seed))
        page = file.read_text(encoding="utf-8")
        return page.replace("<head>", f"<head><script>{scripts}</script>", 1).encode()

    def end_headers(self):
        self.send_header("Content-Security-Policy", ALONE)
        super().end_headers()


if __name__ == "__main__":
    folder, Game.game = sys.argv[1:]
    Server.page = "play.html"
    where = ("127.0.0.1", int(os.environ["TIDE_PORT"]))
    ThreadingHTTPServer(where, lambda *a: Game(*a, directory=folder)).serve_forever()
