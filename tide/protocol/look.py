"""Looking: one frame and what is bound to it, or why there is none.

The first look starts the episode and its clock, once. Every answer has a ``cursor``, which says how
far the agent has got: the next look names it (``after``) and gets what came since. An agent whose
connection broke names the last cursor it did get, and what was sent since comes again: nothing the
user said and no result is lost. Turn-based, what comes after a frame is the next one, once an
action on it has run. Streaming, it is the newest of the frames tide captures at the input frame
rate, with the actions that settled and what the user said since.
"""

from typing import Annotated, Any, Literal

from pydantic import Field, TypeAdapter

from tide.protocol.act import ActionSettled
from tide.protocol.base import Absent, EpisodeEnded, Request, WireModel


class LookRequest(Request):
    # The cursor of an answer the agent has; it has everything up to there, and waits for what comes
    # after. Turn-based that is the next frame. Streaming it is a newer frame, an action that settled,
    # something the user said, or the end; the frame it brings is the newest there is, the same one
    # when it was not a frame that ended the wait. Acts and cancels go through meanwhile; one look at
    # a time.
    # Left out: the newest frame at once, and everything sent before counts as received.
    after: str | Absent = None


# episode: real seconds since the episode started (the wall clock, plain Chrome); world: the
# world's own seconds (the token clock, paused, a task sheet with a tempo).
TimeDomain = Literal["episode", "world"]


class CaptureTime(WireModel):
    seconds: float
    domain: TimeDomain


class Geometry(WireModel):
    """The screenshot's pixels against the desktop's, as a frame's geometry holds them."""

    image_size: tuple[int, int]
    screen_size: tuple[int, int]
    capture_bbox_screen: tuple[float, float, float, float]


class InlineImage(WireModel):
    source: Literal["inline"] = "inline"
    encoding: Literal["png", "jpeg"]  # tide sends jpeg; an agent decodes by this field
    sha256: str
    data: bytes


class Sound(WireModel):
    """What the desktop played, one channel of 16 bits, from its first sound to its last."""

    source: Literal["inline"] = "inline"
    encoding: Literal["wav"] = "wav"
    started_at: CaptureTime
    seconds: float
    sha256: str
    data: bytes


class Page(WireModel):
    """The page structure bound to a frame, at its top level: what the frame's capture found, cut
    to the fields an agent reads. What each field holds is not typed further yet. Coordinates are
    desktop pixels; frame_geometry maps them to the screenshot's."""

    observation: dict[str, Any]  # the observation's id
    scene: dict[str, Any]  # the scene's status
    binding: dict[str, Any]  # whether the structure is bound to the frame: stable or unstable
    frame_geometry: dict[str, Any]  # the screenshot's size, the screen's and the captured box
    # Each window's id, title and whether it is active, and its interactables: each control's id,
    # role, label, bounding box, click point, actions, state and availability.
    windows: list[dict[str, Any]]
    keyboard_actions: list[dict[str, Any]]  # the keyboard actions the page declares
    limitations: list[str]  # what the capture could not inspect
    truncated: bool  # whether windows or controls were left out


class _SchemaOf:
    """Publish ``model``'s JSON Schema for a field the code keeps as plain data: only the schema
    is made from the model."""

    def __init__(self, model):
        self.adapter = TypeAdapter(model)

    def __get_pydantic_json_schema__(self, core_schema, handler):
        return handler(self.adapter.core_schema)


class EarlierFrame(WireModel):
    """A frame that passed between two looks: what the screen showed, and when. It has no geometry
    and no page structure: an action's coordinates belong to the look's current frame."""

    frame_id: str
    tick: float | Absent = None
    captured_at: CaptureTime
    screenshot: InlineImage


class UserMessage(WireModel):
    """The user speaks while the agent works, to correct, add to or stop what the task sheet's goal
    asks: text to take as that goal is, not something seen on the screen. They come in the order they
    were said, with a look: turn-based with the first frame captured after, streaming with the next.
    An open notice channel brings each as it is said, and the look again: one ``message_id`` is one
    message."""

    kind: Literal["user_message"] = "user_message"
    message_id: str
    text: str
    said_at: CaptureTime  # on the clock of a frame's captured_at


class FramePacket(WireModel):
    """One frame: everything in it was captured together and stays bound to it, but for
    ``earlier``."""

    kind: Literal["frame"] = "frame"
    # Which frame it is, for the actions decided on it: the same frame has the same id however often it
    # is sent. Not the frame number the model sees, which the agent keeps.
    frame_id: str
    # How far the agent has got with this answer, for the next look: never the same twice.
    cursor: str
    tick: float | Absent = None  # the world's tick, where the environment counts ticks
    captured_at: CaptureTime
    geometry: Geometry
    screenshot: InlineImage
    # The page structure bound to the frame, at the task sheet's frames.observation; absent at
    # "screenshot".
    page: Annotated[dict[str, Any], _SchemaOf(Page)] | Absent = None
    # For reference only: the referee decides whether an action counts.
    remaining_s: float | Absent = None
    remaining_tokens: Annotated[int, Field(ge=0)] | Absent = None  # token clock only
    # With the task sheet's frames.per_look only: the latest frames that passed since the previous
    # look, oldest first, fewer when fewer passed.
    earlier: tuple[EarlierFrame, ...] | Absent = None
    # Streaming only: the actions that settled since, in the order they settled. Turn-based, a result
    # is the act's answer instead.
    results: tuple[ActionSettled, ...] | Absent = None
    # Where the task sheet's channels have "hear": what was played since. Absent when nothing was.
    sound: Sound | Absent = None
    # What the user said since, in a task whose user speaks while the agent works.
    user_messages: tuple[UserMessage, ...] | Absent = None


LookResult = Annotated[FramePacket | EpisodeEnded, Field(discriminator="kind")]
