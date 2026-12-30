"""The interface's transport: one episode's local HTTP and WebSocket server, which speaks the
environment protocol (tide/protocol) to an external agent.

    GET  /sheet                   -> TaskSheet
    POST /look    LookRequest     -> LookResult
    POST /act     Submission      -> ActReceipt
    POST /cancel  CancelRequest   -> CancelResult
    WS   /notices                 -> Notice, one JSON text message each
    *    /mcp                     the same as MCP tools, for an agent that speaks MCP (mcp.py)

It binds 127.0.0.1 only. Every request, the WebSocket upgrade included, carries the episode's
token (``Authorization: Bearer <token>``) and the protocol version the agent was built against
(``Realtime-Protocol-Version``; tide/protocol/base.py has the rule which ones play together), which
/mcp alone does without, an MCP client knowing none of ours; without them nothing reaches the
backend. A body is parsed with the protocol's parsers (schema.WIRE)
and a malformed one is answered as request_invalid. Every answer, but for /mcp's, is a protocol
message: the backend's, or a ProtocolError the server writes itself.

The server only carries messages. What a look or an act means under the episode's rules, and when
it is answered, is the backend's: the access layer (interface/turns.py, interface/streaming.py).

Given the episode's directory, it writes tide's side of the request log there,
``access_log.jsonl``: one line for every request that reached the backend, with
when it came and was answered on the episode's operational clock, its content's fingerprint
(WireModel.fingerprint, which the agent's own log carries too) and the answer. A frame packet is
logged without its image bytes and page structure, which the episode's records keep with the
observation.
"""

from __future__ import annotations

import asyncio
import hmac
import json
import re
import secrets
import socket
from collections.abc import Callable
from http import HTTPStatus
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

# uvicorn and starlette come in with harbor (through fastapi). websockets, the direct dependency,
# answers plain HTTP only to GET, and act and cancel carry a body.
import uvicorn
from pydantic import ValidationError
from starlette.applications import Starlette
from starlette.datastructures import Headers
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route, WebSocketRoute
from starlette.websockets import WebSocket, WebSocketDisconnect

from tide.clock import Clock
from tide.protocol.act import ActReceipt, CancelRequest, CancelResult, Submission
from tide.protocol.base import (
    COMPATIBLE_VERSIONS,
    PROTOCOL_VERSION,
    ErrorKind,
    ProtocolError,
    WireModel,
)
from tide.protocol.look import LookRequest, LookResult
from tide.protocol.schema import WIRE, Notice
from tide.protocol.sheet import TaskSheet

if TYPE_CHECKING:  # imported once an agent speaks MCP (_mcp)
    from tide.interface.mcp import McpEntrance

HOST = "127.0.0.1"
MCP_PATH = "/mcp"
VERSION_HEADER = "Realtime-Protocol-Version"
JSON = "application/json"
# How long close() lets a request still waiting on the backend finish before it is cut off.
CLOSE_S = 5.0


class Backend(Protocol):
    """What the server asks of the access layer.

    Each request runs on a worker thread of its own, several at once. A look, and a turn-based
    act, may block until its answer exists; the server waits ``answer_s`` for it and then answers
    environment_fault, leaving the call to finish on its thread. So every wait must end when the
    episode does: from then on a look and a new submission answer EpisodeEnded at once.
    """

    def sheet(self) -> TaskSheet: ...

    def look(self, request: LookRequest) -> LookResult: ...

    def act(self, submission: Submission) -> ActReceipt: ...

    def cancel(self, request: CancelRequest) -> CancelResult: ...

    def bind_notify(self, notify: Callable[[Notice], bool]) -> None:
        """Keep ``notify``, which pushes a notice to every open notice channel and returns whether
        there is one. Call it from any thread between the server's start and close; it never
        blocks."""


class RequestInvalid(Exception):
    """A request that breaks the protocol in a way only the backend can tell, such as an action on a
    frame no look gave. The backend raises it having done nothing; the agent gets request_invalid
    with this reason."""

    def __init__(self, reason: str, detail: str | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.detail = detail


class InterfaceServer:
    """One episode's interface. ``start`` binds and serves on a thread of its own; then ``url``
    and ``token`` are what the agent is given. ``close`` stops it."""

    def __init__(
        self,
        backend: Backend,
        clock: Clock,
        *,
        answer_s: float,
        port: int = 0,
        episode_dir: Path | None = None,
        agent: str = "This agent",
    ) -> None:
        """``episode_dir``: where access_log.jsonl goes; without it no log is written. ``agent``: its
        name, for whoever reads why it was refused."""
        # Hex: a URL-safe token may begin with a dash, which a command line (--token <token>)
        # reads as an option.
        self.token = secrets.token_hex(32)
        self.url = ""
        self._backend = backend
        self._clock = clock
        self._answer_s = answer_s
        self._port = port  # 0: any free port
        self._episode_dir = episode_dir
        self._agent = agent
        # What the last request of a protocol version this one does not play with was told.
        self.version_refusal: str | None = None
        # Over which of the two the agent plays: http or mcp. None before it asked for anything.
        self.connection: str | None = None
        self._log = None  # access_log.jsonl, written on the server's event loop only
        self._listeners: set[asyncio.Queue[str | None]] = set()  # one per open notice channel
        self._mcp: McpEntrance | None = None  # made for the first request at MCP_PATH
        self._stopped = clock.event()
        self._serving = False  # the serving thread started: close() stops it
        self._loop: asyncio.AbstractEventLoop | None = None  # the server's, made by start
        self._app = Starlette(
            routes=[
                Route("/sheet", self._sheet, methods=["GET"]),
                Route("/look", self._look, methods=["POST"]),
                Route("/act", self._act, methods=["POST"]),
                Route("/cancel", self._cancel, methods=["POST"]),
                WebSocketRoute("/notices", self._notices),
            ],
            exception_handlers={RequestInvalid: _request_invalid, HTTPException: _http_error},
        )

    def start(self) -> None:
        # Bound and listening before the agent hears of the url: it may connect at once.
        self._socket = socket.create_server((HOST, self._port))
        try:
            self._prepare()
        except BaseException:
            # Nothing serves yet: release what start took, so the port is free again.
            self._socket.close()
            if self._loop is not None:
                self._loop.close()
            if self._log is not None:
                self._log.close()
            raise
        self._clock.start_thread(self._serve, name="interface-server")
        self._serving = True

    def _prepare(self) -> None:
        host, port = self._socket.getsockname()
        self.url = f"http://{host}:{port}"
        self._loop = self._clock.new_event_loop()
        self._server = uvicorn.Server(
            uvicorn.Config(
                self._guard,
                interface="asgi3",  # uvicorn takes a bound method for ASGI 2
                ws="websockets-sansio",
                lifespan="off",
                proxy_headers=False,
                server_header=False,
                date_header=False,
                access_log=False,
                log_config=None,
                timeout_graceful_shutdown=CLOSE_S,
            )
        )
        if self._episode_dir is not None:
            self._log = (self._episode_dir / "access_log.jsonl").open("w", encoding="utf-8")
        self._backend.bind_notify(self._notify)

    def close(self) -> None:
        """Close the notice channels, stop taking connections, and return once the server is
        down; nothing to do when start failed or never ran."""
        if not self._serving:
            return
        self._loop.call_soon_threadsafe(self._stop)
        self._clock.wait(self._stopped, None)
        if self._log is not None:
            self._log.close()

    def _serve(self) -> None:
        try:
            self._loop.run_until_complete(self._run())
        finally:
            self._loop.close()
            self._stopped.set()

    async def _run(self) -> None:
        await self._server.serve(sockets=[self._socket])
        # What MCP leaves behind: a call its client gave up, and sse_starlette's watcher of the
        # server, which never ends by itself.
        rest = asyncio.all_tasks() - {asyncio.current_task()}
        for task in rest:
            task.cancel()
        await asyncio.gather(*rest, return_exceptions=True)

    def _stop(self) -> None:
        for queue in self._listeners:
            queue.put_nowait(None)
        if self._mcp is not None:
            self._mcp.close()
        self._server.should_exit = True

    async def _guard(self, scope: Any, receive: Any, send: Any) -> None:
        """Refuse a request without the episode's token, or of a protocol version this one does not
        play with, before it reaches a route. MCP requests go to their entrance from here."""
        headers = Headers(scope=scope)
        token = headers.get("authorization", "").encode("latin-1")
        if not hmac.compare_digest(token, f"Bearer {self.token}".encode()):
            refusal = _error(HTTPStatus.UNAUTHORIZED, "request_invalid", "unauthorized")
        elif scope["path"] == MCP_PATH:
            self.connection = "mcp"
            await self._speak_mcp(scope, receive, send)
            return
        elif not re.match(COMPATIBLE_VERSIONS, headers.get(VERSION_HEADER, "")):
            self.version_refusal = _version_refusal(self._agent, headers.get(VERSION_HEADER, ""))
            refusal = _error(
                HTTPStatus.BAD_REQUEST,
                "request_invalid",
                "protocol_version",
                self.version_refusal,
            )
        else:
            self.connection = self.connection or "http"
            await self._app(scope, receive, send)
            return
        # On a WebSocket upgrade Starlette sends it as the handshake's HTTP answer. uvicorn's
        # websockets-sansio protocol then logs "ASGI callable returned without completing
        # handshake", though the answer has gone out whole.
        await refusal(scope, receive, send)

    async def _speak_mcp(self, scope: Any, receive: Any, send: Any) -> None:
        if self._mcp is None:
            # Imported here: it takes 0.2 s, and an agent on plain HTTP needs none of it.
            from tide.interface.mcp import McpEntrance

            self._mcp = McpEntrance(self._backend, self.ask)
        await self._mcp(scope, receive, send)

    async def _sheet(self, request: Request) -> Response:
        return await self._answer("/sheet", "TaskSheet", self._backend.sheet, None)

    async def _look(self, request: Request) -> Response:
        return await self._answer(
            "/look", "LookResult", self._backend.look, await _parse(request, "LookRequest")
        )

    async def _act(self, request: Request) -> Response:
        return await self._answer(
            "/act", "ActReceipt", self._backend.act, await _parse(request, "Submission")
        )

    async def _cancel(self, request: Request) -> Response:
        return await self._answer(
            "/cancel", "CancelResult", self._backend.cancel, await _parse(request, "CancelRequest")
        )

    async def _answer(
        self, path: str, message: str, call: Callable[..., Any], request: WireModel | None
    ) -> Response:
        """What ``ask`` returns, as ``message`` or as an error."""
        value = await self.ask(path, call, request)
        if isinstance(value, ProtocolError):
            late = value.kind == "environment_fault"
            status = HTTPStatus.GATEWAY_TIMEOUT if late else HTTPStatus.BAD_REQUEST
            return _error(status, value.kind, value.reason, value.detail)
        return Response(WIRE[message].dump_json(value, exclude_none=True), media_type=JSON)

    async def ask(
        self, path: str, call: Callable[..., Any], request: WireModel | None
    ) -> WireModel:
        """Run a backend call on a worker thread and log it under ``path``: the backend's answer, or
        the error the agent gets in its place."""
        received_at = self._clock.time()
        args = () if request is None else (request,)
        work = asyncio.get_running_loop().run_in_executor(None, call, *args)
        try:
            value = await self._clock.wait_for(work, self._answer_s)
        except TimeoutError:
            value = ProtocolError(
                kind="environment_fault",
                reason="no_answer",
                detail=f"the environment gave no answer within {self._answer_s:g} s",
            )
        except RequestInvalid as invalid:
            value = ProtocolError(
                kind="request_invalid", reason=invalid.reason, detail=invalid.detail
            )
        self._write(path, received_at, request, value)
        return value

    def _write(
        self, path: str, received_at: float, request: WireModel | None, answer: WireModel
    ) -> None:
        """One line of access_log.jsonl, when there is one."""
        if self._log is None:
            return
        logged = answer.to_wire()
        if logged.get("kind") == "frame":
            for frame in (logged, *logged.get("earlier", ())):
                frame["screenshot"] = {"sha256": frame["screenshot"]["sha256"]}
            logged.pop("page", None)
            logged.get("sound", {}).pop("data", None)
        line = {
            "path": path,
            "received_at": received_at,
            "answered_at": self._clock.time(),
            "fingerprint": None if request is None else request.fingerprint(),
            "answer": logged,
        }
        self._log.write(json.dumps(line, separators=(",", ":")) + "\n")
        self._log.flush()

    async def _notices(self, websocket: WebSocket) -> None:
        queue: asyncio.Queue[str | None] = asyncio.Queue()
        # Listening before the handshake ends, so no notice falls between it and the first send.
        self._listeners.add(queue)
        try:
            await websocket.accept()
            while (text := await queue.get()) is not None:
                await websocket.send_text(text)
            await websocket.close(1001)  # going away: the server is closing
        except WebSocketDisconnect:
            pass  # the agent closed the channel; its next look answers the same
        finally:
            self._listeners.discard(queue)

    def _notify(self, notice: Notice) -> bool:
        text = WIRE["Notice"].dump_json(notice, exclude_none=True).decode()
        heard = bool(self._listeners)
        if self._mcp is not None and self._mcp.episode.playing:
            # The model hears the user from its next look, whoever else listens here: the launcher
            # of a command-line agent does, for the end.
            heard = False
            self._loop.call_soon_threadsafe(self._mcp.episode.hear, notice)
        self._loop.call_soon_threadsafe(self._broadcast, text)
        return heard

    def _broadcast(self, text: str) -> None:
        for queue in self._listeners:
            queue.put_nowait(text)


def _version_refusal(agent: str, version: str) -> str:
    """Why ``agent``, whose requests carry ``version``, cannot play, and which side has to update."""
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        return (
            f"{agent} does not say which protocol it speaks: the header {VERSION_HEADER} is missing "
            f"or is no version such as {PROTOCOL_VERSION}, which this tide speaks."
        )
    theirs, ours = (tuple(map(int, v.split("."))) for v in (version, PROTOCOL_VERSION))
    to_do = "Update the agent: docs/connect_an_agent.md" if theirs < ours else "Update tide."
    return f"{agent} speaks protocol {version}, and this tide speaks {PROTOCOL_VERSION}. {to_do}"


async def _parse(request: Request, message: str) -> Any:
    try:
        return WIRE[message].validate_json(await request.body())
    except ValidationError as e:
        detail = "; ".join(
            f"{'.'.join(map(str, x['loc'])) or message}: {x['msg']}" for x in e.errors()
        )
        raise RequestInvalid("malformed", detail) from None


def _error(status: int, kind: ErrorKind, reason: str, detail: str | None = None) -> Response:
    error = ProtocolError(kind=kind, reason=reason, detail=detail)
    return Response(
        WIRE["ProtocolError"].dump_json(error, exclude_none=True), status, media_type=JSON
    )


async def _request_invalid(request: Request, exc: RequestInvalid) -> Response:
    return _error(HTTPStatus.BAD_REQUEST, "request_invalid", exc.reason, exc.detail)


async def _http_error(request: Request, exc: HTTPException) -> Response:
    """An unknown path or method, as a ProtocolError rather than Starlette's plain text."""
    reason = HTTPStatus(exc.status_code).name.lower()
    return _error(exc.status_code, "request_invalid", reason)
