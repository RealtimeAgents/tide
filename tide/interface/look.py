"""Looking, on tide's side: one captured observation, with the episode's facts at the look, as the
protocol's frame packet (protocol/look.py), and the episode's end as "ended".

Everything in a packet comes from the one observation the capture made
(sandbox/observation/capture.py BrowserSceneCapture.capture): its id, tick and capture time, its
geometry, its screenshot as captured (desktop pixels, unscaled) and its page structure. Scaling the
image, converting coordinates and numbering the frames the model sees are the agent's.

The page structure is the capture's canonical interactables cut down to PAGE_FIELDS. The capture
reads it at the task sheet's observation level: none at "screenshot", and focus, field state and the
accessibility tree at "som_controls" alone.
A frame whose interactables are not bound to its screenshot is not handed out; the episode is
invalid.
"""

from __future__ import annotations

import copy
import hashlib
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from tide.entity.actions import FrameGeometry, Observation
from tide.evaluation.kernel.events import END_CAUSES, Invalidated
from tide.evaluation.kernel.messages import SaidMessage
from tide.protocol.act import ActionSettled
from tide.protocol.base import EpisodeEnded
from tide.protocol.look import (
    CaptureTime,
    EarlierFrame,
    FramePacket,
    Geometry,
    InlineImage,
    Sound,
    TimeDomain,
    UserMessage,
)
from tide.protocol.sheet import TaskSheet

if TYPE_CHECKING:
    from tide.sandbox.sound import DesktopSound

# The page structure an agent gets: of the canonical interactables
# (sandbox/observation/interactables.py canonical_result), the fields an agent needs to mark the
# controls in the picture, to list them beside it, or to offer them to its model as choices. True keeps
# a value whole; a dict keeps those keys of a dict, or of every dict in a list.
#
# Left out, among others: the page's URL, title and target id, the binding's fingerprint and
# reason codes, the warnings, each control's DOM order, source, frame path and canvas transform,
# and the top-level copies of the active window's controls, which the readers take from the
# active window, which a bound frame always has. The capture's own bookkeeping in the
# observation's metadata (capture latency, render-sync attempts) is not page structure at all.
_CONTROL: dict[str, Any] = {
    key: True
    for key in (
        "id",
        "role",
        "label",
        "semantic_label",
        "context",
        "tag",
        "input_type",
        "bbox",
        "click_point",
        "actions",
        "state",
        "availability",
        "unavailable_reasons",
        # Captured for "som_controls" only.
        "visible_content",
        "select_options",
        "select_multiple",
        "input_constraints",
        # Canvas surfaces.
        "canvas_id",
        "canvas_bbox_screen",
        "css_size",
        "backing_size",
        "internal_target_coverage",
        "internal_target_count",
        "internal_target_map",
        "interaction",
    )
}
PAGE_FIELDS: dict[str, Any] = {
    "observation": {"observation_id": True},
    "scene": {"status": True},
    "binding": {"stable": True, "unstable": True},
    # An agent reads the frame's geometry from the page.
    "frame_geometry": {"image_size": True, "screen_size": True, "capture_bbox_screen": True},
    "windows": {
        "window_id": True,
        "title": True,
        "active": True,
        # Captured for "som_controls" only.
        "ax_tree": True,
        "ax_text": True,
        "ax_capture": True,
        "interactables": _CONTROL,
    },
    "keyboard_actions": {"id": True, "key": True, "label": True},
    "limitations": True,
    "truncated": True,
}
# How a run's agent got its page structure, as the run summary records it: in the frame packet of
# each look, cut to PAGE_FIELDS.
INTERACTABLES_PROTOCOL = "interface_frame_packet_page_fields_v1"


class UnboundFrame(Exception):
    """The frame's interactables are not bound to its screenshot: the episode is invalid. The
    reason is the inspection's code for it."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def frame_packet(
    observation: Observation,
    sheet: TaskSheet,
    *,
    cursor: str,
    origin: float,
    remaining_s: float,
    remaining_tokens: int | None = None,
    results: tuple[ActionSettled, ...] | None = None,
    sound: Sound | None = None,
    user_messages: tuple[UserMessage, ...] | None = None,
) -> FramePacket:
    """The frame packet of one captured observation, under the episode's task sheet.

    ``cursor`` is the look's (cursors.py). ``origin`` is the episode's origin on the operational
    clock (GuestEnvironment.t0), which the wall clock's capture times count from, world time under a
    tempo too. ``remaining_tokens`` is the decision's token allowance and goes with the token clock
    only; ``results``, the actions that settled since, with streaming rules only; ``sound``, what was
    played since, for an agent that hears;
    ``user_messages``, what the user said since, when they said anything.
    """
    rules = sheet.rules
    if (remaining_tokens is not None) != (rules.clock == "token"):
        raise ValueError("a token allowance goes with the token clock, and only with it")
    metadata = observation.metadata
    # The capture time on the referee's clock (evaluation/shell.py ``_capture``): the wall clock
    # stamps a frame on the operational clock, which GuestEnvironment.capture makes the world's
    # Unix time under a world tempo; on the token clock and paused it restamps the frame in the
    # world's seconds.
    domain = _domain(sheet)
    started = origin if rules.clock == "wall" else 0.0
    captured_at = CaptureTime(seconds=observation.timestamp - started, domain=domain)
    earlier = None
    if sheet.frames.per_look is not None:
        earlier = tuple(
            EarlierFrame(
                frame_id=name,
                tick=frame.tick_number,
                captured_at=CaptureTime(seconds=frame.timestamp - started, domain=domain),
                screenshot=InlineImage(
                    encoding="jpeg",
                    sha256=hashlib.sha256(frame.screenshot).hexdigest(),
                    data=frame.screenshot,
                ),
            )
            for name, frame in zip(observation.earlier_ids(), observation.earlier)
        )
    geometry = FrameGeometry.from_dict(metadata["frame_geometry"])
    page = None
    if sheet.frames.observation != "screenshot":
        interactables = metadata["interactables"]
        if interactables["scene"]["status"] != "ok":
            raise UnboundFrame("interactables_scene_unavailable")
        if not interactables["binding"]["stable"]:
            raise UnboundFrame("interactables_binding_unstable")
        page = _cut(interactables, PAGE_FIELDS)
    return FramePacket(
        frame_id=metadata["observation_id"],
        cursor=cursor,
        tick=observation.tick_number,
        captured_at=captured_at,
        geometry=Geometry(
            image_size=geometry.image_size,
            screen_size=geometry.screen_size,
            capture_bbox_screen=geometry.capture_bbox_screen,
        ),
        # The capture's digest of these very bytes.
        screenshot=InlineImage(
            encoding="jpeg", sha256=metadata["screenshot_sha256"], data=observation.screenshot
        ),
        page=page,
        remaining_s=remaining_s,
        remaining_tokens=remaining_tokens,
        earlier=earlier,
        results=results,
        sound=sound,
        user_messages=user_messages,
    )


class Ears:
    """What an access layer hands an agent of the desktop's sound: nothing where nobody listens."""

    def __init__(self, sound: DesktopSound | None):
        self._sound = sound

    def begin(self, post: Callable[[object], None], origin: float) -> int:
        """The episode starts at ``origin``, Unix seconds: the place in the sound that ``since`` begins
        at. A sound that is lost is ``post``-ed as the run's fault."""
        self._post, self._origin = post, origin
        return 0 if self._sound is None else self._sound.position(origin)

    def since(self, place: int) -> tuple[Sound | None, int]:
        """What was played from ``place`` to now, None when nothing was, and the place now."""
        if self._sound is None:
            return None, place
        if self._sound.lost:
            detail = "the sandbox's sound server or its recorder has ended"
            self._post(Invalidated("environment", "sound_lost", detail))
            return None, place
        played, now = self._sound.since(place)
        if played is None:
            return None, now
        data = played.wav()
        sound = Sound(
            started_at=CaptureTime(seconds=played.began_unix_s - self._origin, domain="episode"),
            seconds=played.seconds,
            sha256=hashlib.sha256(data).hexdigest(),
            data=data,
        )
        return sound, now


def user_message(said: SaidMessage, sheet: TaskSheet) -> UserMessage:
    """What the user said, as the agent gets it under the episode's task sheet."""
    return UserMessage(
        message_id=str(said.number + 1),
        text=said.text,
        said_at=CaptureTime(seconds=said.said_at_s, domain=_domain(sheet)),
    )


def _domain(sheet: TaskSheet) -> TimeDomain:
    """What the times of the episode's frames and messages count."""
    return "episode" if sheet.rules.clock == "wall" and sheet.rules.tempo is None else "world"


def _cut(value: Any, fields: dict[str, Any] | bool) -> Any:
    """``value`` with only ``fields``. What is kept whole is copied: the packet shares nothing
    with the observation, which tide's records go on reading."""
    if fields is True:
        return copy.deepcopy(value)
    if isinstance(value, list):
        return [_cut(item, fields) for item in value]
    return {key: _cut(value[key], sub) for key, sub in fields.items() if key in value}


def end_notice(cause: str, reason: str | None) -> EpisodeEnded:
    """The episode's end as the agent is told it, from the referee's end cause
    (kernel/events.py END_CAUSES) and reason, as the shells' ``episode_ended`` hook gives them
    (evaluation/shell.py KernelAgent). A limit is named by the referee's stop reason, and an invalid
    run by its reason code, never its detail. The task's own end names no reason: a task's terminal
    reason can say how the episode was judged ("order_dispatched_with_superseded_address"), and
    scores do not go out."""
    if cause == "invalid":
        return EpisodeEnded(cause="invalid_run", reason=reason)
    if cause == "environment":
        return EpisodeEnded(cause="task")
    return EpisodeEnded(cause="limit", reason=END_CAUSES[cause].stop_reason)
