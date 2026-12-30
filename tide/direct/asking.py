"""How a product's scripts reach the simulated user (tasks/user.py). When a product stops for a
confirmation, its script asks, and presses what it is told:

    case $("$TIDE_USER" asks "Send “running late” in Slack?") in
      yes) ... ;;
      no)  ... ;;
    esac

The command waits for the answer. It fails when none will come, as the episode is over. A script that
needs time to read the question off the product says as a third word how many seconds ago the product asked:
these are the script's and not the product's.

It is a shell script in the guest that asks a server here, over the way that a task's server has, too.
"""

from __future__ import annotations

import shlex
from collections.abc import Iterator
from concurrent.futures import CancelledError
from contextlib import contextmanager, suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from typing import TYPE_CHECKING

from tide.tasks.user import Question, User

if TYPE_CHECKING:
    from tide.direct.guest import Guest

_COMMAND = """#!/bin/sh
# "$TIDE_USER" asks QUESTION [SECONDS AGO]: prints what the user answers, yes or no.
[ "$1" = asks ] && [ -n "$2" ] || {{ echo 'usage: "$TIDE_USER" asks QUESTION [SECONDS AGO]' >&2; exit 2; }}
printf %s "$2" | exec curl -sS --fail -H "Ago-Seconds: ${{3:-0}}" --data-binary @- {address}
"""


@contextmanager
def reachable(user: User, guest: Guest) -> Iterator[str]:
    """The path of the command in the ``guest`` that asks ``user``, while the context is open."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), _handler(user))
    server.daemon_threads = True
    Thread(target=server.serve_forever, daemon=True).start()
    try:
        with guest.lent(server.server_port) as (address, user.way):
            command = f"{guest.folder}/user"
            text = _COMMAND.format(address=shlex.quote(address)).encode()
            guest.run(
                f'mkdir -p "{guest.folder}"; cat >"{command}"; chmod 755 "{command}"', stdin=text
            )
            try:
                yield command
            finally:
                user.leave()  # which the product's script hears of while the way is still open
    finally:
        server.shutdown()
        server.server_close()


def _handler(user: User) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            text = self.rfile.read(int(self.headers["Content-Length"])).decode()
            question = Question(text, ago_s=float(self.headers["Ago-Seconds"]))
            with suppress(ConnectionError):  # the script may have been ended meanwhile
                try:
                    answer = user.asks(question).result().encode()
                except CancelledError:
                    self.send_error(503, "Nobody answers any more")
                    return
                self.send_response(200)
                self.send_header("Content-Length", str(len(answer) + 1))
                self.end_headers()
                self.wfile.write(answer + b"\n")

        def log_message(self, *_):
            pass

    return Handler
