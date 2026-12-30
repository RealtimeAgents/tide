"""An address of the guest's own that stands for a model's: whatever a product sends there goes on to
the real one as it is, with the product's own key, and the answer comes back as it arrives. On the way the
usage in it is written down, a call at a time.

    python3 model_proxy.py --to https://openrouter.ai/api/v1 --calls FILE

It prints the port it listens on. It runs in the guest, so that a call goes no longer way than without
it, and needs Python alone, 3.10 or later: tide is not installed there. No key, question or answer is written
down. FILE has two lines for a call, one when it begins and one when it is over, with the same ``n``: one
that is not over when the episode is has the first alone.

After the launcher in Realtime-Bench (its examples/desktop_agents/launch.py), which does the same for an agent
tested on the site."""

from __future__ import annotations

import argparse
import http.client
import itertools
import json
import os
import re
import ssl
import threading
import time
from collections.abc import Callable
from contextlib import suppress
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

# The requests a model answers. Others, such as for a list of models, go on and are not written down.
ANSWERS = re.compile(
    r"/(chat/completions|completions|responses|messages|interactions|systemone)$|:(stream)?generateContent$",
    re.IGNORECASE,
)
# What concerns one connection alone. Without accept-encoding the answer comes as plain text.
HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailer",
       "transfer-encoding", "upgrade", "host", "content-length", "accept-encoding"}  # fmt: skip
LONGEST_S = 600
CERTIFICATES = (
    "/etc/ssl/cert.pem"  # macOS's, which a Python that was not built for it does not know
)


class Calls:
    """The file of them."""

    def __init__(self, file):
        self._file, self._lock, self._numbers = file, threading.Lock(), itertools.count(1)

    def begin(self, asked: dict) -> int:
        n = next(self._numbers)
        now = time.time()
        at = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(now)) + f".{int(now % 1 * 1000):03d}Z"
        self._write({"n": n, "at": at, **asked})
        return n

    def end(self, n: int, answer: Answer) -> None:
        if answer.over:
            return
        answer.end()
        self._write(
            {"n": n, "model_answered": answer.model, "usage": answer.usage, "status": answer.status}
        )

    def _write(self, row: dict) -> None:
        kept = {name: value for name, value in row.items() if value is not None}
        with self._lock:
            self._file.write(json.dumps(kept) + "\n")
            self._file.flush()


def asked_for(body: bytes) -> dict:
    """The model a request names, and how much it is to think."""
    try:
        body = json.loads(body)
    except ValueError:
        body = None
    if not isinstance(body, dict):
        return {}
    said = [
        body.get("reasoning"),
        body.get("output_config"),
        {"effort": body.get("reasoning_effort")},
    ]
    efforts = [one.get("effort") for one in said if isinstance(one, dict)]
    effort = next((one for one in efforts if isinstance(one, str)), None)
    model = body.get("model")
    return {"model": model if isinstance(model, str) else None, "effort": effort}


def usage_in(message: object) -> dict | None:
    """The provider's own usage object in an answer, or in one event of an answer that is streamed."""
    if not isinstance(message, dict):
        return None
    for place in (message, message.get("response"), message.get("message")):
        for name in ("usage", "usageMetadata", "usage_metadata"):
            if isinstance(place, dict) and isinstance(place.get(name), dict):
                return place[name]
    return None


class Answer:
    """Finds the usage in an answer that passes by. One that is streamed may tell it in several events,
    each with the count so far: the largest of each number is the call's."""

    def __init__(self, *, streamed: bool, status: int = 200):
        self.status = status if status >= 400 else None  # with which it was refused
        self.usage: dict = {}
        self.model: str | None = None
        self.over = False
        self._streamed, self._rest = streamed, bytearray()
        self._only_begun = False  # the last count was Anthropic's first, of an output just begun

    def feed(self, data: bytes) -> None:
        self._rest += data
        if self._streamed:
            *lines, self._rest = self._rest.split(b"\n")
            for line in lines:
                if line.startswith(b"data:") and (b'"usage' in line or self.model is None):
                    self._read(line[5:])

    def end(self) -> None:
        self.over = True
        if self._streamed:
            self.feed(b"\n")
        else:
            self._read(bytes(self._rest))
        if self._only_begun:
            self.usage.pop("output_tokens", None)

    def _read(self, text: bytes) -> None:
        try:
            message = json.loads(text)
        except ValueError:
            return
        for one in message if isinstance(message, list) else [message]:
            if not isinstance(one, dict):
                continue
            inner = next(
                (one[k] for k in ("response", "message") if isinstance(one.get(k), dict)), {}
            )
            named = one.get("model") or one.get("modelVersion") or inner.get("model")
            self.model = named if isinstance(named, str) else self.model
            used = usage_in(one) or {}
            if used:
                self._only_begun = one.get("type") == "message_start"
            for name, value in used.items():
                before = self.usage.get(name)
                if isinstance(value, (int, float)) and isinstance(before, (int, float)):
                    value = max(value, before)
                if value is not None:
                    self.usage[name] = value


def proxy(to: str, calls: Calls) -> ThreadingHTTPServer:
    """The server, on a free port of this computer alone, for the address ``to``."""
    target = urlsplit(to)
    before = target.path.rstrip("/")
    trusted = ssl.create_default_context()
    if os.path.exists(CERTIFICATES):
        trusted.load_verify_locations(CERTIFICATES)

    def connection() -> http.client.HTTPConnection:
        if target.scheme == "https":
            return http.client.HTTPSConnection(
                target.hostname, target.port, timeout=LONGEST_S, context=trusted
            )
        return http.client.HTTPConnection(target.hostname, target.port, timeout=LONGEST_S)

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        disable_nagle_algorithm = True
        timeout = LONGEST_S
        onward: http.client.HTTPConnection | None = (
            None  # kept as long as the product keeps its own
        )

        def finish(self):
            self._hang_up()
            with suppress(OSError):
                super().finish()

        def log_message(self, *args):
            pass

        def _hang_up(self) -> None:
            if self.onward is not None:
                self.onward.close()
                self.onward = None

        def _handle(self) -> None:
            if self.headers.get("Upgrade"):
                self._refuse(501, "a WebSocket does not go through here")
                return
            body, path = self._body(), self.path.split("?")[0]
            counts = self.command == "POST" and ANSWERS.search(path) is not None
            n = calls.begin(asked_for(body)) if counts else None
            try:
                answer = self._ask(body)
            except (OSError, http.client.HTTPException) as error:
                self._hang_up()
                if n is not None:  # it is over, with what the product is answered
                    calls.end(n, Answer(streamed=False, status=502))
                self._refuse(502, f"the model cannot be reached: {error!r}")
                return
            streamed = "event-stream" in (answer.getheader("Content-Type") or "")
            read = Answer(streamed=streamed, status=answer.status) if counts else None
            self._give_back(answer, read, partial(calls.end, n, read) if counts else lambda: None)

        do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = do_OPTIONS = _handle

        def _refuse(self, status: int, why: str) -> None:
            data = json.dumps({"error": {"message": f"tide: {why}"}}).encode()
            self.close_connection = True
            self.send_response_only(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(data)

        def _body(self) -> bytes:
            if "chunked" not in self.headers.get("Transfer-Encoding", "").lower():
                return self.rfile.read(int(self.headers.get("Content-Length") or 0))
            parts = []
            while size := int(self.rfile.readline().split(b";")[0], 16):
                parts.append(self.rfile.read(size))
                self.rfile.readline()
            while self.rfile.readline().strip():
                pass
            return b"".join(parts)

        def _ask(self, body: bytes) -> http.client.HTTPResponse:
            headers = {k: v for k, v in self.headers.items() if k.lower() not in HOP}
            headers["Accept-Encoding"] = "identity"
            # Anthropic's and TypeSafe's clients are given an address without /v1 and bring it themselves.
            twice = before.endswith("/v1") and self.path.startswith("/v1/")
            path = before + (self.path.removeprefix("/v1") if twice else self.path)
            while True:
                kept, self.onward = self.onward is not None, self.onward or connection()
                try:
                    self.onward.request(self.command, path, body or None, headers)
                    return self.onward.getresponse()
                except (http.client.RemoteDisconnected, BrokenPipeError, ConnectionResetError):
                    self._hang_up()
                    if not kept:
                        raise
                    # The model had closed the idle connection: again on a new one.

        def _give_back(
            self, answer: http.client.HTTPResponse, read: Answer | None, over: Callable[[], None]
        ) -> None:
            """Pass the answer on. ``over`` is called as soon as it is all here, before the product has the
            end of it, since the episode may be over a moment later; again does nothing."""
            self.send_response_only(answer.status, answer.reason)
            for name, value in answer.getheaders():
                if name.lower() not in HOP:
                    self.send_header(name, value)
            bare = self.command == "HEAD" or answer.status in (204, 304)
            chunked = answer.length is None and not bare
            if chunked:
                self.send_header("Transfer-Encoding", "chunked")
            elif not bare:
                self.send_header("Content-Length", str(answer.length))
            try:
                self.end_headers()
                while data := answer.read1(65536):
                    if read is not None:
                        read.feed(data)
                    if answer.length == 0:
                        over()
                    self.wfile.write(b"%x\r\n%b\r\n" % (len(data), data) if chunked else data)
                over()
                # Python 3.10, which the Linux sandbox has, keeps an answer open that was read to its length, and
                # then refuses the next one on the same connection.
                answer.close()
                if chunked:
                    self.wfile.write(b"0\r\n\r\n")
                elif answer.length:  # it broke off: the product must not wait for the rest
                    self.close_connection = True
                    self._hang_up()
            except (OSError, http.client.HTTPException):
                # One of the two hung up, and so the other is hung up on: most providers stop then, and bill
                # no more.
                over()
                self.close_connection = True
                self._hang_up()

    class Server(ThreadingHTTPServer):
        daemon_threads = True
        request_queue_size = 128  # of calls that come at once; Python has 5

        def handle_error(self, request, client_address):
            pass  # a product that was stopped leaves its connections cut

    return Server(("127.0.0.1", 0), Handler)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--to", required=True)
    parser.add_argument("--calls", required=True)
    given = parser.parse_args()
    with open(given.calls, "a", encoding="utf-8") as file:
        server = proxy(given.to, Calls(file))
        print(server.server_port, flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
