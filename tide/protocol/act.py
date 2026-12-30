"""Acting: the submission an agent sends, the environment's receipt, what came of an action, and
cancelling.

The submission is the environment's action form: desktop pixels or keys, based on an environment
frame. It is not a model's action schema, which may take screenshot coordinates and SoM marks; the
agent maps one to the other. Both use the one action vocabulary below.
"""

from typing import Annotated, Any, Literal, get_args

from pydantic import ConfigDict, Field, TypeAdapter, model_validator

from tide.entity.actions import (
    BUTTONS,
    MAX_ACTION_DURATION,
    MODIFIERS,
    Action,
    ActionType,
    validate_action,
)
from tide.protocol.base import Absent, EpisodeEnded, Request, WireModel

# The wire vocabulary, spelled out so that a change to ActionType is a protocol change: a test
# holds the two equal. tide runs a done or fail as a wait.
ActionTypeName = Literal[
    "click",
    "right_click",
    "double_click",
    "triple_click",
    "mouse_down",
    "mouse_up",
    "type",
    "key",
    "hold_key",
    "key_down",
    "key_up",
    "scroll",
    "drag",
    "move",
    "wait",
    "done",
    "fail",
]
ACTION_TYPES: tuple[str, ...] = get_args(ActionTypeName)


# The parameters each action type takes, as types. They state for a client what the action check
# (entity/actions.py validate_action) accepts, and only the JSON Schema is made from them: a
# DesktopAction keeps its parameters as given and is checked by validate_action, whose answers
# and reasons do not change.

# A desktop pixel coordinate; an x goes with its y.
Coordinate = float
# Seconds, within the bound a single action has.
Duration = Annotated[float, Field(ge=0, le=MAX_ACTION_DURATION)]
Button = Literal[BUTTONS]
# One modifier name, or several joined by "+", such as ctrl+shift. validate_action also takes the
# names in any case and with spaces around the "+"; the schema states the plain spelling.
Modifier = Annotated[str, Field(pattern=rf"^({'|'.join(MODIFIERS)})(\+({'|'.join(MODIFIERS)}))*$")]
# A key, or a combination of keys joined by "+", such as ctrl+a; no part is blank.
KeyName = Annotated[str, Field(pattern=r"^[^+]*[^+\s][^+]*(\+[^+]*[^+\s][^+]*)*$")]
_POINT = {"dependentRequired": {"x": ["y"], "y": ["x"]}}


class ClickParameters(Request):
    """Where to click, at the pointer when left out, with which button and modifiers."""

    model_config = ConfigDict(json_schema_extra=_POINT)

    x: Coordinate | Absent = None
    y: Coordinate | Absent = None
    button: Button | Absent = None
    modifier: Modifier | Absent = None


class FixedClickParameters(Request):
    """Where to click, at the pointer when left out, and with which modifiers; the action names
    its button."""

    model_config = ConfigDict(json_schema_extra=_POINT)

    x: Coordinate | Absent = None
    y: Coordinate | Absent = None
    modifier: Modifier | Absent = None


class MouseButtonParameters(Request):
    """Where to press or release a mouse button, at the pointer when left out."""

    model_config = ConfigDict(json_schema_extra=_POINT)

    x: Coordinate | Absent = None
    y: Coordinate | Absent = None
    button: Button | Absent = None
    duration: Duration | Absent = None


class MoveParameters(Request):
    """Where to move the pointer to."""

    x: Coordinate
    y: Coordinate
    duration: Duration | Absent = None


class TypeParameters(Request):
    """The text to type."""

    text: str


class AskParameters(Request):
    """The question, in words."""

    text: Annotated[str, Field(pattern=r"\S")]


class _Keys(Request):
    """A key in ``key``, or keys in ``keys``: one of the two."""

    model_config = ConfigDict(
        json_schema_extra={"oneOf": [{"required": ["key"]}, {"required": ["keys"]}]}
    )

    key: KeyName | Absent = None
    keys: Annotated[list[KeyName], Field(min_length=1)] | Absent = None


class KeyParameters(_Keys):
    """The key or keys to press, ``repeat`` times."""

    repeat: Annotated[int, Field(ge=1, le=100)] | Absent = None


class HoldKeyParameters(_Keys):
    """The key or keys to hold, for ``duration`` seconds."""

    duration: Duration | Absent = None


class KeyStateParameters(_Keys):
    """The key or keys to press until released, or to release."""


class ScrollParameters(Request):
    """Where to scroll, at the pointer when left out, by how much across and down (not both 0),
    and with which modifiers."""

    model_config = ConfigDict(
        json_schema_extra={
            **_POINT,
            "not": {"properties": {"dx": {"const": 0}, "dy": {"const": 0}}},
        }
    )

    x: Coordinate | Absent = None
    y: Coordinate | Absent = None
    dx: float
    dy: float
    modifier: Modifier | Absent = None


class DragParameters(Request):
    """Where to drag from, the pointer when left out, and to."""

    model_config = ConfigDict(json_schema_extra={"dependentRequired": {"x1": ["y1"], "y1": ["x1"]}})

    x1: Coordinate | Absent = None
    y1: Coordinate | Absent = None
    x2: Coordinate
    y2: Coordinate
    duration: Duration | Absent = None
    button: Button | Absent = None
    modifier: Modifier | Absent = None


class WaitParameters(Request):
    """How long to wait."""

    duration: Duration | Absent = None


class NoParameters(Request):
    """Nothing: done and fail take no parameters."""


class ClickAction(Request):
    type: Literal["click"]
    parameters: ClickParameters | Absent = None


class FixedClickAction(Request):
    type: Literal["right_click", "double_click", "triple_click"]
    parameters: FixedClickParameters | Absent = None


class MouseButtonAction(Request):
    type: Literal["mouse_down", "mouse_up"]
    parameters: MouseButtonParameters | Absent = None


class MoveAction(Request):
    type: Literal["move"]
    parameters: MoveParameters


class TypeAction(Request):
    type: Literal["type"]
    parameters: TypeParameters


class KeyAction(Request):
    type: Literal["key"]
    parameters: KeyParameters


class HoldKeyAction(Request):
    type: Literal["hold_key"]
    parameters: HoldKeyParameters


class KeyStateAction(Request):
    type: Literal["key_down", "key_up"]
    parameters: KeyStateParameters


class ScrollAction(Request):
    type: Literal["scroll"]
    parameters: ScrollParameters


class DragAction(Request):
    type: Literal["drag"]
    parameters: DragParameters


class WaitAction(Request):
    type: Literal["wait"]
    parameters: WaitParameters | Absent = None


class EndAction(Request):
    type: Literal["done", "fail"]
    parameters: NoParameters | Absent = None


_ACTION_FORMS = TypeAdapter(
    Annotated[
        ClickAction
        | FixedClickAction
        | MouseButtonAction
        | MoveAction
        | TypeAction
        | KeyAction
        | HoldKeyAction
        | KeyStateAction
        | ScrollAction
        | DragAction
        | WaitAction
        | EndAction,
        Field(discriminator="type"),
    ]
)


class DesktopAction(Request):
    """One action in desktop pixels, with the parameters of the guest's action dispatcher."""

    type: ActionTypeName
    parameters: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _check_parameters(self) -> "DesktopAction":
        try:
            ok, reason = validate_action(Action(ActionType(self.type), dict(self.parameters)))
        except OverflowError:
            raise ValueError("a number is too large") from None
        if not ok:
            raise ValueError(reason)
        return self

    @classmethod
    def __get_pydantic_json_schema__(cls, core_schema, handler):
        # The schema of the action forms above, by action type, in place of the open parameters.
        return handler(_ACTION_FORMS.core_schema)


class AskUser(Request):
    """A question to the user, who hears it and not the desktop: only where the sheet says that they answer
    (task.user_answers). To the environment it is a wait."""

    type: Literal["ask"] = "ask"
    parameters: AskParameters


class NoAction(Request):
    """The agent does nothing on this frame: the model chose not to act, its reply had no action, or the
    agent failed. Turn-based, the next frame comes all the same."""

    type: Literal["no_action"] = "no_action"


class ActionList(Request):
    """Several actions in one turn-based submission, where the task sheet has actions.per_turn and
    no more of them than that. They run in order, one right after the other and each as it would
    alone, and are answered once, with one result per action."""

    type: Literal["list"] = "list"
    actions: Annotated[list[DesktopAction], Field(min_length=1)]


# The agent's own state, kept apart from the environment's errors.
AgentStatus = Literal[
    "normal",
    # The reply was not a valid action: a protocol failure. The referee runs it as one wait, which
    # a real no action (the model chose not to act) does not.
    "format_broken",
    # The model service, or one of the agent's own tools or hooks, failed; the episode is invalid.
    "fault",
]


class Usage(Request):
    """What the agent has used, as it reports it itself. The token clock needs ``output_tokens`` with
    every action, and a cost limit ``spent_usd``: without it the run is invalid, since a number the
    agent does not know is not 0."""

    # Of this action: the complete output tokens, reasoning included, summed over its model requests.
    output_tokens: Annotated[int, Field(ge=0)] | Absent = None
    # US dollars spent on the episode so far, this action's requests included.
    spent_usd: Annotated[float, Field(ge=0)] | Absent = None


class Submission(Request):
    """One action, or turn-based a list of them or an explicit no action, for the environment.

    ``action_id`` is the agent's own, one for each action: a resend with the same content answers the
    stored or current state and never runs twice; other content under a known id is refused.
    """

    action_id: str
    action: Annotated[DesktopAction | ActionList | AskUser | NoAction, Field(discriminator="type")]
    # The frame the action was decided on (FramePacket.frame_id). Turn-based, a frame takes one
    # submission.
    frame_id: str
    # The model reply it came from; streaming cancels a whole reply by it.
    reply_id: str | Absent = None
    usage: Usage | Absent = None
    status: AgentStatus | Absent = None
    # The protocol failure or fault code behind a status other than normal.
    status_reason: str | Absent = None


ExecutionStatus = Literal[
    "applied",  # it ran, also a wait
    "rejected",  # the task does not allow it, and ``detail`` says why; it counts as an action
    "not_run",  # nothing ran, and ``reason`` says why
]


class ExecutionResult(WireModel):
    """What came of one action.

    The reasons of one that did not run, which may become more:

    - superseded: streaming, a newer action took its place while it waited
    - cancelled: the agent withdrew it
    - after_rejected: in a list, one before it was rejected
    - no_action: the agent submitted none
    - task_ended, time_limit, tick_limit, action_limit, cost_limit: the episode ended first
    - invalid_run: the episode became invalid
    """

    status: ExecutionStatus
    reason: str | Absent = None
    detail: str | Absent = None
    # The action the environment ran in place of the one submitted: the wait for a done, a fail or a
    # format-broken reply.
    ran_instead: DesktopAction | Absent = None


class Received(WireModel):
    """Streaming: the action is received. Received is not executed; its result comes with a later
    look."""

    kind: Literal["received"] = "received"
    action_id: str


class ActionSettled(WireModel):
    """What came of a submission. Turn-based it answers the act; streaming it comes with a look, or
    answers a resend."""

    kind: Literal["settled"] = "settled"
    action_id: str
    # Of a list, the action it stopped at: the last one unless the episode ended or one was rejected.
    execution: ExecutionResult
    # Of a list alone: what came of each of its actions, in order, those that did not run too.
    executions: list[ExecutionResult] | Absent = None


ActReceipt = Annotated[Received | ActionSettled | EpisodeEnded, Field(discriminator="kind")]


class CancelActions(Request):
    action_ids: Annotated[list[str], Field(min_length=1)]


class CancelReply(Request):
    """Cancel every action of one model reply, also those that come later."""

    reply_id: str


CancelRequest = CancelActions | CancelReply


class CancelResult(WireModel):
    cancelled: list[str]
    # Already started, or done: an action that has started cannot be cancelled.
    started: list[str]
