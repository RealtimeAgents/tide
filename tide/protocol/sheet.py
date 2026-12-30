"""The task sheet: what the agent reads once at connect, before the clock starts. It is not a tool
of the model's and takes no episode time. Its fields come in groups, all of them always there: what to
do, how it is played, the screen, the frames, the actions, what ends the episode, and how long the
agent may take."""

from typing import Annotated, Literal

from pydantic import Field

from tide.protocol.act import ActionTypeName
from tide.protocol.base import COMPATIBLE_VERSIONS, Absent, WireModel

# turn_based: one frame, one submission, the next frame; streaming: the world runs on, and actions
# arrive at any time.
Mode = Literal["turn_based", "streaming"]
# wall: the world runs on; token: it moves by the output tokens of each reply; paused: it stops
# while the model thinks.
ClockKind = Literal["wall", "token", "paused"]
# What page structure a frame carries, fixed by tide at launch: none, what SoM marks need, or
# that plus focus, the accessibility tree and control state, which choice models need.
ObservationLevel = Literal["screenshot", "som", "som_controls"]
# Who ends the episode: the referee alone, where a done runs as a wait, or the agent too, whose done or fail
# says that it has finished, in a task that is judged once it has.
EpisodeEnder = Literal["referee", "agent"]
# What an episode has besides frames and actions. say: the agent may speak to the user, in text;
# hear: what the desktop plays reaches the agent, with each frame; speak: the agent has a voice.
# Only hear is there yet: the sheet has the others so that an agent built now still reads the sheets
# of later episodes, and plays them without.
Channel = Literal["say", "hear", "speak"]

Positive = Annotated[float, Field(gt=0)]


class ScreenSize(WireModel):
    width: Annotated[int, Field(gt=0)]
    height: Annotated[int, Field(gt=0)]


class TaskInfo(WireModel):
    """What to do."""

    goal: str  # the task text as written
    category: Literal["browser_game", "realtime", "desktop"] | Absent = None
    # Whether the user goes on speaking while the episode runs, so that ``goal`` is not all of the
    # task: what they say comes as user messages.
    user_speaks: bool | Absent = None
    # Whether the user answers questions, which an agent puts with the action ``ask``. Their answer comes as a
    # user message. It is said here, and not among the actions' types, so that an agent that does not know of it
    # plays on without.
    user_answers: bool | Absent = None


class Rules(WireModel):
    """How it is played, and how time passes."""

    mode: Mode
    clock: ClockKind
    # Wall clock only: how many world seconds pass in each real second, for the agent's own
    # timeouts and pacing; its model is not told. Absent where the world runs by itself, one each.
    tempo: Positive | Absent = None
    # Token clock only: how many output tokens take the time of one of frames.input_fps.
    tokens_per_frame: Annotated[int, Field(gt=0)] | Absent = None
    env_fps: Positive | Absent = None  # the referee's state reads
    ended_by: EpisodeEnder


class Frames(WireModel):
    """What a look gives."""

    input_fps: Positive | Absent = None  # frames for the model
    observation: ObservationLevel
    # Turn-based only: a look gives up to this many frames, the current one and, in its packet's
    # ``earlier``, the env_fps frames before it. Absent where it gives the current one alone.
    per_look: Annotated[int, Field(ge=2)] | Absent = None


class Actions(WireModel):
    """What an agent can do."""

    types: Annotated[list[ActionTypeName], Field(min_length=1)]
    # The keys the task declares; absent where any key goes.
    keys: list[str] | Absent = None
    # Turn-based only: the most actions one submission may list. Absent where it takes one.
    per_turn: Annotated[int, Field(ge=2)] | Absent = None


class Limits(WireModel):
    """What ends the episode, in good order: it is scored as it stands. Each is absent where nothing
    bounds it."""

    # World seconds, as every time of a frame and every duration of an action is: real seconds on
    # the wall clock, unless there is a tempo.
    time_s: Positive | Absent = None
    # Each of these ends the episode at the first frame after the action that reaches it. Every action
    # the environment takes up counts one, also a wait and one it then rejects, but not a no action.
    actions: Annotated[int, Field(gt=0)] | Absent = None
    cost_usd: Positive | Absent = None  # by the usage.spent_usd of the agent's actions


class Timeouts(WireModel):
    """How long the agent may take, in real seconds whatever the clock. Past the first three the run
    is invalid. Each is absent where nothing bounds it."""

    first_look_s: Positive | Absent = None  # from the start of its process to its first look
    # Where the world stands still for it (token, paused): from a frame to the act on it.
    decision_s: Positive | Absent = None
    next_look_s: Positive | Absent = None  # turn-based: from an action's result to the next look
    # From the episode's end until its process, and all that it started, are told to stop.
    exit_s: Positive | Absent = None


class TaskSheet(WireModel):
    protocol_version: Annotated[str, Field(pattern=COMPATIBLE_VERSIONS)]
    # Which of the episode's players this agent is: always the same one in this version. The
    # environment knows an agent by its token, so nothing else names it.
    seat_id: str
    task: TaskInfo
    rules: Rules
    screen: ScreenSize
    frames: Frames
    actions: Actions
    limits: Limits
    timeouts: Timeouts
    channels: tuple[Channel, ...] | Absent = None
