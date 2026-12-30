"""The MCP entrance: one episode's interface as MCP tools, for an agent somebody else wrote, such as
Claude Code or Codex. The episode's server (server.py) has it at ``{address}/mcp``, MCP's Streamable
HTTP, behind the episode's token; nothing of ours is installed on the agent's side.

The model gets these tools:

- task: the goal and the rules, from the task sheet; reading it starts nothing.
- look: the current frame, with the time left; the first look starts the episode and its clock.
  Streaming, it can wait for something newer than a frame the model has.
- gui_action: one action (gui_action.py), naming the frame it is based on.
- gui_actions: several at once, where a turn may have them.
- cancel: streaming only: withdraw actions that have not started.

A frame is scaled down and numbered for the model, the number drawn in its top-left corner. Every
action names its frame: an agent may send several actions from one reply, one after another, and each
must be read against the frame it was decided on, not whichever is newest when it arrives. The
entrance keeps each frame's geometry and maps an action's coordinates to desktop pixels with it.

Turn-based, each frame is one decision. The action that settles it is answered with its result and
the next frame: the entrance looks again at once, since an outcome no look has confirmed invalidates
the run however long the model takes (turns.py _confirm_timed_out). An action on a frame whose
decision is settled does not run. Streaming, an action is answered once received, and its result
comes with a later look.

The entrance keeps the newest cursor (protocol/look.py): what an answer brought it goes to the model,
also when the call that asked for it was given up.

What an agent on MCP cannot do is refused before the clock starts (unsupported): the connection
works, and every tool answers with the reason.
"""

from __future__ import annotations

import asyncio
import base64
import json
from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import dataclass
from http import HTTPStatus
from typing import Any

import mcp_types as types
from mcp.server.lowlevel import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.shared.inbound import MCP_PROTOCOL_VERSION_HEADER
from mcp_types.version import HANDSHAKE_PROTOCOL_VERSIONS
from starlette.datastructures import Headers
from starlette.responses import Response

from tide.entity.actions import FrameGeometry
from tide.interface import gui_action
from tide.protocol.act import (
    ActionList,
    ActionSettled,
    AskParameters,
    AskUser,
    CancelActions,
    DesktopAction,
    ExecutionResult,
    Received,
    Submission,
)
from tide.protocol.base import PROTOCOL_VERSION, EpisodeEnded, ProtocolError, WireModel
from tide.protocol.look import FramePacket, LookRequest, UserMessage
from tide.protocol.schema import Notice
from tide.protocol.sheet import TaskSheet

INSTRUCTIONS = (
    "Tools for playing one tide episode. Call task first for the goal and the rules, "
    "then look at the screen and act with gui_action, naming the frame each action is based "
    "on, until a tool says the episode has ended. The server closes soon after that: once it cannot "
    "be reached any more, the episode is over too, so stop."
)
REFUSED = (
    "This episode cannot be played through MCP: {}. Its clock has not started, and no tool here will "
    "start it: stop, and tell the user."
)
LOOK = (
    "The current frame: a numbered screenshot and the time left. The first look starts the episode."
)
LOOK_STREAMING = (
    "The current frame: a numbered screenshot and the time left, and the results of your actions "
    "settled since the previous look. The first look starts the episode. Without newer_than it "
    "answers at once, perhaps with the frame you have already. With newer_than it waits until there "
    "is something new; use it when you have nothing to do before the screen changes or an action's "
    "result comes. gui_action and cancel can be called while it waits."
)
NEWER_THAN = {
    "type": "object",
    "properties": {
        "newer_than": {
            "type": "integer",
            "minimum": 1,
            "description": (
                "Number of the newest FRAME you have. The look waits for a newer frame, the result "
                "of an action, a message from the user or the end of the episode, whichever comes "
                "first."
            ),
        }
    },
    "additionalProperties": False,
}

FINISHED = (
    "Received. The episode ends as soon as the actions you sent before this one have run. If a look still "
    "brings a frame then, the user has more for you."
)
FINISH = {
    "type": "object",
    "properties": {
        "outcome": {
            "type": "string",
            "enum": ["done", "fail"],
            "description": "done: the task is done. fail: it cannot be done.",
        }
    },
    "required": ["outcome"],
    "additionalProperties": False,
}

ASKED = "Received. The user's answer comes with a later look."
QUESTION = {
    "type": "object",
    "properties": {"question": {"type": "string", "description": "The question, in words."}},
    "required": ["question"],
    "additionalProperties": False,
}

# True of every tool: it reaches no further than the episode's sandbox. Codex, run without a person
# (codex exec), refuses the calls of a tool that does not say so.
CONTAINED = types.ToolAnnotations(destructive_hint=False, open_world_hint=False)

# What the user says in the middle of the task, as the model reads it.
USER_MESSAGE = "MESSAGE FROM THE USER ({at_s:.1f} s into the episode): {text}"

# What the desktop played, as the model reads it beside the sound itself.
SOUND = "SOUND, attached: what was played from {:.1f} s to {:.1f} s into the episode."

# What became of an action, by its status or, where it did not run, by the reason (protocol/act.py
# ExecutionResult), where the name does not say. These tools send no no_action.
STATUS_NOTES = {
    "rejected": "the environment refused it; nothing ran",
    "task_ended": "the episode ended first; nothing ran",
    "time_limit": "the time limit came first; nothing ran",
    "tick_limit": "the time limit, in world time, came first; nothing ran",
    "action_limit": "the action limit was reached; nothing ran",
    "cost_limit": "the cost limit was reached; nothing ran",
    "superseded": "a newer action took its place before it ran",
    "cancelled": "cancelled before it ran",
    "invalid_run": "the run became invalid",
    "after_rejected": "the environment refused one before it; nothing ran",
}

# Why an episode ended, by the cause or, of a limit, by the reason (protocol/base.py EpisodeEnded);
# the paused clock's horizon is tick_limit.
ENDS = {
    "task": "the task ended",
    "time_limit": "the time limit was reached",
    "tick_limit": "the time limit, in world time, was reached",
    "action_limit": "the last action allowed was taken",
    "cost_limit": "the cost limit was reached",
    "invalid_run": "the run became invalid",
}

# The server's (server.py InterfaceServer.ask): the path a request is logged under, the backend's
# method and its request; the backend's answer, or the error the agent gets in its place.
Ask = Callable[[str, Callable[..., Any], WireModel | None], Awaitable[WireModel]]
# What a tool answers: the lines of its text, a frame's image, and whether it is an error.
Answer = tuple[list[str], bytes | None, bool]


def unsupported(sheet: TaskSheet) -> str | None:
    """Why the episode of ``sheet`` cannot be played through MCP; None when it can."""
    if sheet.rules.clock == "token":
        return (
            "the episode runs on the token clock, which needs each decision's output tokens; a "
            "command-line agent does not report them"
        )
    if sheet.limits.cost_usd is not None:
        return (
            "the episode has a cost limit, which needs what each action has cost; a command-line "
            "agent does not report it"
        )
    if sheet.frames.observation != "screenshot":
        return (
            f"the {sheet.frames.observation} observation level is not supported, as frames come without "
            "marks here; launch with a card whose observation is screenshot"
        )
    if sheet.frames.per_look is not None:
        return (
            f"its looks give up to {sheet.frames.per_look} frames each (frames_per_look), and this "
            "server gives the model one"
        )
    return None


class McpEntrance:
    """The ASGI application at ``{address}/mcp``: the sessions of the agents that connect, all
    playing the one episode. Made and called on the event loop of the episode's server."""

    def __init__(self, backend: Any, ask: Ask) -> None:
        self.episode = Episode(backend, ask)
        server = Server(
            "tide",
            version=PROTOCOL_VERSION,
            instructions=INSTRUCTIONS,
            on_list_tools=self.episode.list_tools,
            on_call_tool=self.episode.call_tool,
        )
        # A busy screen's image is over the 1 MiB the MCP SDK's own client takes in one server-sent
        # event, so sessions get each answer as one JSON body. The newer protocol, without
        # sessions, has that by itself for an answer that comes soon, and with it the watch for a
        # client that gave its call up, which json_response would take away.
        self._sessions = StreamableHTTPSessionManager(server, json_response=True)
        self._single = StreamableHTTPSessionManager(server)
        self._calls = 0  # POST requests in progress; an open GET stream has no end of its own
        self._closing = False
        self._open = asyncio.Event()
        # The sessions' task group is entered and left in this one task.
        self._running = asyncio.create_task(self._run())

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        await self._open.wait()
        if self._running.cancelling():  # Codex says goodbye to its session once it is over
            await Response(status_code=HTTPStatus.SERVICE_UNAVAILABLE)(scope, receive, send)
            return
        version = Headers(scope=scope).get(MCP_PROTOCOL_VERSION_HEADER)
        handshake = version is None or version in HANDSHAKE_PROTOCOL_VERSIONS
        manager = self._sessions if handshake else self._single
        if scope["method"] != "POST":
            await manager.handle_request(scope, receive, send)
            return
        self._calls += 1
        try:
            await manager.handle_request(scope, receive, send)
        finally:
            self._calls -= 1
            if self._closing:
                self.close()

    async def _run(self) -> None:
        async with self._sessions.run(), self._single.run():
            self._open.set()
            await asyncio.Event().wait()  # until close

    def close(self) -> None:
        """End every session once the calls in progress are answered, as with the episode's end, so
        that no stream an agent keeps open holds up the server's end."""
        self._closing = True
        if not self._calls:
            self._running.cancel()


@dataclass
class Frame:
    """One frame the model was given, by its number."""

    number: int
    frame_id: str  # the environment's
    geometry: FrameGeometry  # of the image the model got, to the desktop
    text: str
    image: bytes | None  # JPEG, numbered; kept for the newest frame only
    settled: str | None = None  # turn-based: how its decision settled, once it has


class _Refused(Exception):
    """The interface answered a request with an error."""

    def __init__(self, error: ProtocolError) -> None:
        super().__init__(error.reason)
        self.error = error


class Episode:
    """The tools of one episode. Everything here runs on the server's event loop; the backend's
    methods run on its worker threads (``ask``)."""

    def __init__(self, backend: Any, ask: Ask) -> None:
        self.sheet: TaskSheet = backend.sheet()
        self.refused = unsupported(self.sheet)
        self.turn_based = self.sheet.rules.mode == "turn_based"
        self.playing = False  # the agent looks and acts through these tools
        self._backend = backend
        self._ask = ask
        # One look at a time, so that frames are numbered in the order they came; turn-based also
        # everything else that settles a decision.
        self._looking = asyncio.Lock()
        # Streaming, where a look may wait: actions reach the interface in the order they came.
        self._acting = asyncio.Lock()
        self._tasks: set[asyncio.Task] = set()
        self._frames: dict[int, Frame] = {}
        self._by_id: dict[str, Frame] = {}
        self._newest: Frame | None = None
        self._cursor: str | None = None  # the newest answer's
        self._heard: set[str] = set()  # the messages of the user's the model got, by their ids
        self._end: EpisodeEnded | None = None
        self._news: list[str] = []  # for the model, with the next tool result
        self._sounds: list[bytes] = []  # likewise, each a WAV
        self._actions: dict[str, str] = {}  # action id -> the call as the model made it
        self._tools: dict[str, Callable[[dict], Awaitable[Answer]]] = {
            "task": self._task,
            "look": self._look,
            gui_action.TOOL_NAME: self._act,
        }
        if self.sheet.actions.per_turn is not None:
            self._tools[gui_action.LIST_NAME] = self._act_at_once
        if not self.turn_based:
            self._tools["cancel"] = self._cancel
        if self.sheet.rules.ended_by == "agent":
            self._tools["finish"] = self._finish
        if self.sheet.task.user_answers:
            self._tools["ask_user"] = self._ask_user

    def hear(self, notice: Notice) -> None:
        """What the environment pushes while the agent plays through these tools. What the user says
        is not among it: it comes with a frame."""
        if isinstance(notice, EpisodeEnded):
            self._end = notice

    # ---- the tools ----------------------------------------------------------------------------

    def tools(self) -> list[types.Tool]:
        empty = {"type": "object", "properties": {}, "additionalProperties": False}
        action = gui_action.declaration(
            paused=self.sheet.rules.clock != "wall",
            key_down_up="key_down" in self.sheet.actions.types,
        )
        actions = [action]
        if self.sheet.actions.per_turn is not None:
            actions.append(gui_action.list_declaration(action, self.sheet.actions.per_turn))
        tools = [
            types.Tool(
                name="task",
                description="The goal and the rules of this episode. Reading it starts nothing.",
                input_schema=empty,
                annotations=CONTAINED,
            ),
            types.Tool(
                name="look",
                description=LOOK if self.turn_based else LOOK_STREAMING,
                input_schema=empty if self.turn_based else NEWER_THAN,
                annotations=CONTAINED,
            ),
            *(
                types.Tool(
                    name=each["name"],
                    description=each["description"],
                    input_schema=each["parameters_json_schema"],
                    annotations=CONTAINED,
                )
                for each in actions
            ),
        ]
        if not self.turn_based:
            tools.append(
                types.Tool(
                    name="cancel",
                    description="Withdraw actions that have not started, by their action ids.",
                    input_schema={
                        "type": "object",
                        "properties": {
                            "action_ids": {
                                "type": "array",
                                "items": {"type": "string"},
                                "minItems": 1,
                            }
                        },
                        "required": ["action_ids"],
                        "additionalProperties": False,
                    },
                    annotations=CONTAINED,
                )
            )
        if self.sheet.rules.ended_by == "agent":
            tools.append(
                types.Tool(
                    name="finish",
                    description=(
                        "Say that you have finished, which ends the episode. The task is judged then, "
                        "and only then: call it once everything is done and saved."
                    ),
                    input_schema=FINISH,
                    annotations=CONTAINED,
                )
            )
        if self.sheet.task.user_answers:
            tools.append(
                types.Tool(
                    name="ask_user",
                    description=(
                        "Ask the user something that you need to know and cannot find on the screen. Their answer "
                        "comes a little later, " + _with_what(self.turn_based) + "."
                    ),
                    input_schema=QUESTION,
                    annotations=CONTAINED,
                )
            )
        return tools

    async def list_tools(self, ctx, params) -> types.ListToolsResult:
        return types.ListToolsResult(tools=self.tools())

    async def call_tool(self, ctx, params: types.CallToolRequestParams) -> types.CallToolResult:
        if self.refused is not None:
            lines, image, error = [REFUSED.format(self.refused)], None, True
        elif self._end is not None and params.name != "task":
            lines, image, error = [self._ended_text()], None, False
        else:
            # A call its client gives up, as Claude Code does when its user interrupts it, goes on
            # without it: a frame it brings is numbered, and its news goes with the next result.
            tool = self._start(self._run(self._tools[params.name], params.arguments or {}))
            lines, image, error = await asyncio.shield(tool)
        lines, sounds = self._news + lines, self._sounds
        self._news, self._sounds = [], []
        content: list = [types.TextContent(type="text", text="\n".join(lines))]
        if image is not None:
            data = base64.b64encode(image).decode()
            content.append(types.ImageContent(type="image", data=data, mime_type="image/jpeg"))
        for sound in sounds:
            data = base64.b64encode(sound).decode()
            content.append(types.AudioContent(type="audio", data=data, mime_type="audio/wav"))
        return types.CallToolResult(content=content, is_error=error)

    async def _run(self, tool: Callable[[dict], Awaitable[Answer]], arguments: dict) -> Answer:
        try:
            return await tool(arguments)
        except _Refused as refused:
            return [_refusal(refused.error)], None, True

    async def _task(self, arguments: dict) -> Answer:
        return [task_text(await self._call("/sheet", self._backend.sheet, None))], None, False

    async def _look(self, arguments: dict) -> Answer:
        number = None if self.turn_based else arguments.get("newer_than")
        if number is not None and number not in self._frames:
            return [f"There is no FRAME {number}; look without newer_than."], None, True
        self.playing = True
        async with self._looking:
            # Of an older frame there is something newer already.
            waits = number is not None and self._frames[number] is self._newest
            answer = await self._ask_look(self._cursor if waits else None)
            if isinstance(answer, EpisodeEnded):
                return [self._ended_text()], None, False
            frame = await self._frame(answer)
            return [frame.text], frame.image, False

    async def _act(self, arguments: dict) -> Answer:
        try:
            action = gui_action.checked(arguments)
        except ValueError as refused:
            return [f"Not executed: {refused}."], None, True
        return await self._submit(
            arguments, lambda geometry: gui_action.desktop_action(action, geometry)
        )

    async def _act_at_once(self, arguments: dict) -> Answer:
        try:
            actions = gui_action.checked_list(arguments, self.sheet.actions.per_turn)
        except ValueError as refused:
            return [f"None executed: {refused}."], None, True
        return await self._submit(
            arguments,
            lambda geometry: ActionList(
                actions=[gui_action.desktop_action(each, geometry) for each in actions]
            ),
        )

    async def _submit(
        self,
        arguments: dict,
        action: Callable[[FrameGeometry], DesktopAction | ActionList],
    ) -> Answer:
        """Send the checked call's ``action``, once the frame it names says where its points lie."""
        number = arguments.get("frame")
        if isinstance(number, bool) or not isinstance(number, int):
            return ["Not executed: frame must be the number of a FRAME, such as 1."], None, True
        async with self._looking if self.turn_based else self._acting:
            frame = self._frames.get(number)
            if frame is None:
                refused = f"Not executed: there is no FRAME {arguments['frame']}; look first."
                return [refused], None, True
            if frame.settled is not None:
                newest = self._newest
                refused = (
                    f"Not executed: FRAME {frame.number} is settled already ({frame.settled}). "
                    f"Act on the current frame, FRAME {newest.number}:"
                )
                return [refused, newest.text], newest.image, True
            action_id = f"mcp-{len(self._actions) + 1}"
            self._actions[action_id] = json.dumps(arguments, sort_keys=True)
            submission = Submission(
                action_id=action_id,
                action=action(frame.geometry),
                frame_id=frame.frame_id,
            )
            receipt = await self._call("/act", self._backend.act, submission)
            match receipt:
                case EpisodeEnded():
                    return [self._ended_text()], None, False
                case Received():
                    received = (
                        f"Received: action {action_id}, on FRAME {frame.number}. Its result comes "
                        "with a later look."
                    )
                    return [received], None, False
            result = self._result_line(receipt)
            if not self.turn_based:  # settled on arrival
                return [result], None, False
            return await self._turn_settled(frame, action_id, result)

    async def _turn_settled(self, frame: Frame, action_id: str, result: str) -> Answer:
        """The action's result with the next frame, or with the end."""
        frame.settled = f"by your action {action_id}"
        try:
            answer = await self._ask_look(self._cursor)
            following = None if isinstance(answer, EpisodeEnded) else await self._frame(answer)
        finally:
            self._news.append(result)
        if following is None:
            return [self._ended_text()], None, False
        return [following.text], following.image, False

    async def _finish(self, arguments: dict) -> Answer:
        if arguments.get("outcome") not in ("done", "fail"):
            return ['Not done: outcome must be "done" or "fail".'], None, True
        return await self._tell(arguments, DesktopAction(type=arguments["outcome"]), FINISHED)

    async def _ask_user(self, arguments: dict) -> Answer:
        question = arguments.get("question")
        if not (isinstance(question, str) and question.strip()):
            return ["Not done: question must be a text."], None, True
        return await self._tell(arguments, AskUser(parameters=AskParameters(text=question)), ASKED)

    async def _tell(
        self, arguments: dict, action: DesktopAction | AskUser, received: str
    ) -> Answer:
        """Send what is meant for the user and not for the desktop."""
        if self._newest is None:
            return ["Not done: look first, which starts the episode."], None, True
        meant = self._newest
        async with self._looking if self.turn_based else self._acting:
            if (
                self.turn_based and self._newest is not meant
            ):  # a call before it had this turn, as when it is made again
                newest = self._newest
                refused = f"Not done: FRAME {meant.number} is settled already. The current frame, FRAME {newest.number}:"
                return [refused, newest.text], newest.image, True
            frame, action_id = self._newest, f"mcp-{len(self._actions) + 1}"
            self._actions[action_id] = json.dumps(arguments, sort_keys=True)
            submission = Submission(
                action_id=action_id,
                action=action,
                frame_id=frame.frame_id,
            )
            match await self._call("/act", self._backend.act, submission):
                case EpisodeEnded():
                    return [self._ended_text()], None, False
                case ActionSettled() as settled if self.turn_based:
                    # The next frame comes where the user had more to say than what was finished.
                    return await self._turn_settled(frame, action_id, self._result_line(settled))
        return [received], None, False

    async def _cancel(self, arguments: dict) -> Answer:
        try:
            request = CancelActions(action_ids=arguments.get("action_ids"))
        except ValueError:  # pydantic's ValidationError
            return ["Not done: action_ids must be a non-empty list of action ids."], None, True
        # The interface would keep an id it does not know and refuse the action that gets it later.
        unknown = [action_id for action_id in request.action_ids if action_id not in self._actions]
        if unknown:
            return [f"Not done: there is no action {', '.join(unknown)}."], None, True
        result = await self._call("/cancel", self._backend.cancel, request)
        cancelled = ", ".join(result.cancelled) or "none"
        started = ", ".join(result.started) or "none"
        return (
            [f"Cancelled: {cancelled}. Started or done already, so kept: {started}."],
            None,
            False,
        )

    # ---- the interface ------------------------------------------------------------------------

    def _start(self, work: Coroutine) -> asyncio.Task:
        """Run ``work`` as a task of its own, held here until it is done."""
        task = asyncio.create_task(work)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    async def _ask_look(self, after: str | None):
        return await self._call("/look", self._backend.look, LookRequest(after=after))

    async def _call(self, path: str, method: Callable[..., Any], request: WireModel | None):
        answer = await self._ask(path, method, request)
        if isinstance(answer, ProtocolError):
            raise _Refused(answer)
        if isinstance(answer, EpisodeEnded):
            self._end = answer
        return answer

    # ---- frames and text ----------------------------------------------------------------------

    async def _frame(self, packet: FramePacket) -> Frame:
        """The frame of ``packet``, numbered and prepared the first time it comes. What it brings
        beside the image, the results and what the user said, goes to the model with the current
        tool result, or the next: once, though a turn-based frame looked at again brings its messages
        again. The caller holds ``_looking``."""
        self._cursor = packet.cursor
        known = self._by_id.get(packet.frame_id)
        if known is None:
            number = len(self._frames) + 1
            image, geometry = await asyncio.to_thread(
                gui_action.numbered_frame,
                packet.screenshot.data,
                number,
                packet.geometry.screen_size,
            )
            width, height = geometry.image_size
            line = f"FRAME {number}: {width}x{height} screenshot"
            if packet.remaining_s is not None:
                line += f", {packet.remaining_s:.1f} s left"
            frame = Frame(number, packet.frame_id, geometry, line + ".", image)
            if self._newest is not None:
                self._newest.image = None
            self._frames[number] = self._by_id[packet.frame_id] = self._newest = frame
        # Turn-based the same frame brings the same sound again, streaming what came since.
        if packet.sound is not None and (known is None or not self.turn_based):
            begun = packet.sound.started_at.seconds
            self._news.append(SOUND.format(begun, begun + packet.sound.seconds))
            self._sounds.append(packet.sound.data)
        for message in packet.user_messages or ():
            if message.message_id not in self._heard:
                self._heard.add(message.message_id)
                self._news.append(_said(message))
        self._news += [self._result_line(result) for result in packet.results or ()]
        return known or frame

    def _result_line(self, settled: ActionSettled) -> str:
        if settled.executions is not None:
            each = "; ".join(
                f"{number}. {_status(one)}" for number, one in enumerate(settled.executions, 1)
            )
            return f"Results of {settled.action_id}, action by action: {each}."
        call = self._actions[settled.action_id]
        return f"Result of action {settled.action_id} {call}: {_status(settled.execution)}."

    def _ended_text(self) -> str:
        end = self._end
        if end.cause == "limit":
            cause = ENDS[end.reason]
        else:
            cause = ENDS[end.cause] + (f" ({end.reason})" if end.reason else "")
        return f"The episode has ended: {cause}. Stop now; do not call any more tools."


def task_text(sheet: TaskSheet) -> str:
    """The task sheet as the model reads it."""
    lines = ["GOAL", sheet.task.goal, "", "RULES"]
    limits, timeouts = sheet.limits, sheet.timeouts
    if sheet.rules.mode == "turn_based":
        lines.append(
            "Turn-based: each frame is one decision, and one action settles it. gui_action names "
            "the frame it is based on and answers with the action's result and the next frame. "
            "An action on a frame that is settled already does not run: act on the newest frame. "
            "look shows the current frame again."
        )
        if sheet.actions.per_turn is not None:
            lines[-1] += (
                f" gui_actions settles it with up to {sheet.actions.per_turn} actions at once, which run "
                "one right after another."
            )
    else:
        lines.append(
            "Streaming: the game runs on while you think. look returns the newest frame, with the "
            "results of your actions settled since the previous look; with newer_than, the number "
            "of the frame you have, it first waits for something new. gui_action names the frame "
            "it is based on and returns once the action is received. Actions run one at a time in "
            "the order they arrive; a new action replaces one still waiting to run. cancel "
            "withdraws actions that have not started."
        )
    if "hear" in (sheet.channels or ()):
        lines.append(
            "Sound: each new frame brings what the desktop played since the one before, as an audio "
            "file; without one it was silent."
        )
    limit = f"{limits.time_s:g} s"
    if sheet.rules.clock == "paused":
        lines.append(
            f"Clock: the world is paused while you decide and moves only while actions run; the "
            f"episode lasts {limit} of world time."
        )
    else:
        lines.append(
            f"Clock: real time. The episode lasts {limit} from your first look, and the world "
            "keeps moving while you think."
        )
    if sheet.task.user_speaks:
        lines.append(
            "The user goes on speaking while the episode runs: what they say next comes "
            + _with_what(sheet.rules.mode == "turn_based")
            + ", and is part of the task."
        )
    if sheet.task.user_answers:
        lines.append(
            "The user answers questions: ask with ask_user for what you cannot find out yourself."
        )
    if limits.actions is not None:
        lines.append(
            f"Action limit: the episode ends after {limits.actions} actions, once the last one "
            "has finished. Every action counts, also a wait and one the environment refuses."
        )
    if timeouts.first_look_s is not None:
        lines.append(
            f"First look: at most {timeouts.first_look_s:g} s after you were started; without "
            "one by then the run is invalid."
        )
    if timeouts.decision_s is not None:
        lines.append(
            f"Decision limit: act at most {timeouts.decision_s:g} s, in real time, after you got "
            "a frame, or the run is invalid."
        )
    if timeouts.exit_s is not None:
        lines.append(
            f"After the end: finish within {timeouts.exit_s:g} s; whatever you started that still "
            "runs then is stopped."
        )
    lines.append(
        "You end the episode: call finish once the task is done, or when it cannot be done."
        if sheet.rules.ended_by == "agent"
        else "The referee ends the episode, not you: there is no done or fail action. Keep playing "
        "until a tool says the episode has ended."
    )
    screen = f"{sheet.screen.width}x{sheet.screen.height}"
    lines += [
        "",
        (
            f"SCREEN: a {screen} desktop, sent scaled down. Coordinates are pixels of the frame "
            "image the action names, from its top-left corner."
        ),
    ]
    if sheet.actions.keys:
        lines.append(f"KEYS the task declares: {', '.join(sheet.actions.keys)}.")
    return "\n".join(lines)


def _with_what(turn_based: bool) -> str:
    """What brings the user's words. Turn by turn a look gives the frame again that waits for its action."""
    if turn_based:
        return "with the result of your next action, which can be a wait"
    return "with a look or an action's result"


def _said(message: UserMessage) -> str:
    return USER_MESSAGE.format(at_s=message.said_at.seconds, text=message.text)


def _status(execution: ExecutionResult) -> str:
    text = execution.reason or execution.status
    note = STATUS_NOTES.get(text)
    if note:
        text += f", {note}"
    if execution.detail:
        text += f": {execution.detail}"
    return text


def _refusal(error: ProtocolError) -> str:
    if error.kind == "environment_fault":
        return (
            f"The environment failed ({error.reason}) and the episode is invalid. Stop now; do "
            "not call any more tools."
        )
    return (
        f"The environment refused this tool server's request ({error.kind}: {error.reason}); "
        "nothing happened. That is the tool server's error, not yours."
    )
