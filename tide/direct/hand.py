"""Clicks and keys of the machine's own mouse and keyboard, for a product that is used with these (``hand`` in its
product.yaml), as Skydive is. Its script has them made:

    "$TIDE_HAND" click 960 60 press enter

They come through the screen that a virtual machine has for the person who sits at it. The command returns once they
are made. They are tide's, and not counted as the product's.
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import time
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread
from typing import TYPE_CHECKING

from tide.direct.guest import GuestError
from tide.direct.image import VNC

if TYPE_CHECKING:
    from tide.direct.mac_guest import MacGuest

_COMMAND = """#!/bin/sh
# "$TIDE_HAND" [click X Y | press KEY]...: made with the machine's own mouse and keyboard.
printf %s "$*" | exec curl -sS --fail-with-body --data-binary @- {address} >&2
"""
_KEYS = Path(__file__).with_name("hand_keys.py")
# How late a click or a key may be seen that was made on the machine (mac_guest.py Presses).
SEEN_LATE_S = 0.2


@contextmanager
def hand(guest: MacGuest, made: list[tuple[float, float]]) -> Iterator[str]:
    """The path of the command in the ``guest``, which was started with a screen (vnc), while the context is open.
    ``made`` gets from when to when it made something, by time.monotonic()."""
    with (
        guest.screen() as (port, password),
        subprocess.Popen(
            [*VNC, "python", str(_KEYS), str(port)],
            env={**os.environ, "VNC_PASSWORD": password},
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        ) as keys,
        HTTPServer(("127.0.0.1", 0), _handler(keys, made)) as server,
    ):
        try:
            if keys.stdout.readline().strip() != "ready":
                raise GuestError(f"{guest.name}: its screen takes no keys")
            Thread(target=server.serve_forever, daemon=True).start()
            try:
                with guest.lent(server.server_port) as (address, _):
                    command = f"{guest.folder}/hand"
                    text = _COMMAND.format(address=shlex.quote(address)).encode()
                    guest.run(f'cat >"{command}"; chmod 755 "{command}"', stdin=text)
                    yield command
            finally:
                server.shutdown()
        finally:
            keys.kill()


def _handler(
    keys: subprocess.Popen[str], made: list[tuple[float, float]]
) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            words = self.rfile.read(int(self.headers["Content-Length"])).decode().split()
            began = time.monotonic()
            keys.stdin.write(json.dumps(words) + "\n")
            keys.stdin.flush()
            said = keys.stdout.readline().strip() or "the way to the screen broke"
            made.append((began, time.monotonic() + SEEN_LATE_S))
            self.send_response(200 if said == "done" else 500)
            self.send_header("Content-Length", str(len(said.encode())))
            self.end_headers()
            self.wfile.write(said.encode())

        def log_message(self, *_):
            pass

    return Handler
