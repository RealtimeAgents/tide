from __future__ import annotations

from tide.entity.actions import (
    DESKTOP_SIZE,
    FrameGeometry,
    Observation,
)
from tide.sandbox.observation.encoding import image_size, screenshot_observation


def ensure_observation_geometry(
    observation: Observation, screen_size: tuple[int, int] = DESKTOP_SIZE
) -> FrameGeometry:
    metadata = observation.metadata if isinstance(observation.metadata, dict) else {}
    observation.metadata = metadata
    existing = metadata.get("frame_geometry")
    if isinstance(existing, dict):
        return FrameGeometry.from_dict(existing)
    geometry = FrameGeometry(image_size(observation.screenshot, screen_size), screen_size)
    metadata["frame_geometry"] = geometry.to_dict()
    return geometry


# Browser scene
"""A browser task's frames: the desktop's screenshot and, for an agent whose observation level sends
it, the page structure of every visible Chrome window, bound to it."""

import threading as threading
from typing import Callable as Callable

from tide.clock import Clock
from tide.clock import SystemClock
from tide.entity.actions import DESKTOP_SIZE
from tide.sandbox.browser.cdp import close_port
from tide.sandbox.browser.cdp import ensure_page_focus
from tide.sandbox.browser.cdp import page_metrics
from tide.sandbox.browser.cdp import probe_interactables
from tide.sandbox.observation.interactables import canonical_result
from tide.sandbox.observation.specs import load_tool_spec

_CAPTURE_BINDING_ATTEMPTS = 3


class BrowserSceneCapture:
    """Capture screenshots, with immutable, observation-bound browser interactables unless
    ``observation``, the level the agent's card names, is "screenshot"."""

    def __init__(
        self,
        guest,
        task=None,
        *,
        debug_port: int,
        probe: Callable[[dict], dict] | None = None,
        desktop_size: tuple[int, int] = DESKTOP_SIZE,
        observation: str = "som",
        clock: Clock | None = None,
    ):
        self.guest = guest
        self.task = task
        # The operational clock: under the token clock GuestEnvironment restamps the observation
        # with world time.
        self.clock = clock or SystemClock()
        self.task_id = getattr(task, "task_id", None)
        self.debug_port = debug_port
        self.spec = load_tool_spec(task)
        self.observation = observation
        # Text-observation models also receive the accessibility tree and rendered control state.
        self.text_observation = observation == "som_controls"
        if self.text_observation:
            self.spec = {**self.spec, "__text_observation": True}
        self.desktop_size = desktop_size
        self._probe_override = probe
        # The CDP session of the DOM and AX probes (browser/cdp.py client_for): the shared one,
        # unless a capture runs alongside the actions and must not wait for their calls.
        self.cdp_session = ""
        self._lock = threading.Lock()
        self._sequence = 0
        # The task's page among Chrome's targets (tasks/contract.py Task.page_target_hint).
        self._target_hint = getattr(task, "page_target_hint", "")
        # The page viewport in desktop pixels as the latest capture found it; the browser toolbar,
        # tabs and desktop panel lie outside it and are not part of the task.
        self.page_rect: tuple[int, int, int, int] | None = None
        self._finding_page = threading.Lock()

    def _next_id(self) -> str:
        with self._lock:
            self._sequence += 1
            return f"{self.task_id or 'desktop'}:{self._sequence:06d}"

    def _probe(self, *, include_ax_tree: bool = False) -> dict:
        payload = {
            "target_hint": self._target_hint,
            "spec": self.spec,
            "desktop_size": list(self.desktop_size),
        }
        if self._probe_override is not None:
            return self._probe_override(payload)
        try:
            value = probe_interactables(
                self.debug_port,
                target_hint=payload["target_hint"],
                spec=payload["spec"],
                desktop_size=tuple(payload["desktop_size"]),
                include_ax_tree=include_ax_tree,
                session=self.cdp_session,
            )
            if not isinstance(value, dict):
                raise RuntimeError("CDP helper returned a non-object")
            return value
        except Exception as exc:
            return {
                "scene": {
                    "status": "error",
                    "kind": "browser_dom",
                    "reason": f"capture_probe_failed:{type(exc).__name__}",
                },
                "binding": {
                    "stable": False,
                    "unstable": True,
                    "reason_codes": ["capture_probe_error"],
                },
                "actionable_now": [],
                "visible_but_unavailable": [],
                "canvas_surfaces": [],
                "warnings": [str(exc)[:240]],
            }

    def close(self) -> None:
        close_port(self.debug_port)

    def ensure_page_focus(self) -> bool:
        """Return keyboard focus to the page; True when it had moved to the browser toolbar."""
        if self._probe_override is not None:
            return False
        return ensure_page_focus(self.debug_port, clock=self.clock, target_hint=self._target_hint)

    def _place_page(self, metrics) -> None:
        """Take over where the page's metrics place it; without usable ones it stays."""
        if not isinstance(metrics, dict):
            return
        try:
            scale_x = self.desktop_size[0] / (float(metrics.get("screenWidth")) or 1.0)
            scale_y = self.desktop_size[1] / (float(metrics.get("screenHeight")) or 1.0)
            left = float(metrics["contentLeft"])
            top = float(metrics["contentTop"])
            right = left + float(metrics["innerWidth"])
            bottom = top + float(metrics["innerHeight"])
        except (KeyError, TypeError, ValueError):
            return
        if right <= left or bottom <= top:
            return
        self.page_rect = (
            round(left * scale_x),
            round(top * scale_y),
            round(right * scale_x),
            round(bottom * scale_y),
        )

    def _find_page(self) -> None:
        """At the screenshot level: read where the page lies. On a thread of its own, one at a time,
        beside the picture: a page answers between two frames it draws, which in a game may take
        longer than the picture. While it does not answer, it lies where it was."""
        if not self._finding_page.acquire(blocking=False):
            return
        try:
            self._place_page(page_metrics(self.debug_port, target_hint=self._target_hint))
        except Exception:  # noqa: BLE001 - as a failed probe, it stops no capture
            pass
        finally:
            self._finding_page.release()

    def _enrich(self, raw: dict) -> dict:
        raw = dict(raw)
        keys = []
        provider = getattr(self.task, "interactable_providers", None)
        if callable(provider):
            try:
                descriptors = provider() or ()
                for descriptor in descriptors:
                    if not isinstance(descriptor, dict) or descriptor.get("type") != "keyboard":
                        continue
                    for value in descriptor.get("keys", []):
                        if isinstance(value, str) and value:
                            keys.append(
                                {
                                    "id": f"key:{value}",
                                    "key": value,
                                    "label": value,
                                    "source": "scenario_declared",
                                }
                            )
            except Exception as exc:
                raise RuntimeError(
                    f"scenario interactables provider failed: {type(exc).__name__}: {exc}"
                ) from exc
        raw["keyboard_actions"] = keys
        return raw

    def _screenshot(self) -> tuple[bytes, float]:
        """The screen, once it shows the task's current frame, and when it was read."""
        screenshot, captured_at = self.guest.screenshot()
        frame_is_current = getattr(self.task, "captured_frame_is_current", None)
        # Under a world tempo the world does not wait for the capture: the screen shows what a
        # player sees now, as on the wall clock.
        if callable(frame_is_current) and getattr(self.task, "tempo", None) is None:
            deadline = self.clock.monotonic() + 5.0
            while not frame_is_current(screenshot):
                if self.clock.monotonic() >= deadline:
                    raise RuntimeError(
                        f"desktop capture never reached the render fence for {self.task_id}"
                    )
                self.clock.sleep(0.01)
                screenshot, captured_at = self.guest.screenshot()
        return screenshot, captured_at

    def capture(self, tick_number: float) -> Observation:
        observation_id = self._next_id()
        if self.observation == "screenshot":
            if self._probe_override is None:
                self.clock.start_thread(self._find_page, name="find-page")
            return screenshot_observation(
                observation_id, *self._screenshot(), tick_number, self.desktop_size
            )
        for binding_capture_attempts in range(1, _CAPTURE_BINDING_ATTEMPTS + 1):
            # The AX tree is read once, with the observation's binding probe.
            pre = self._probe(include_ax_tree=self.text_observation)
            screenshot, captured_at = self._screenshot()
            post = self._probe() if pre.get("scene", {}).get("status") == "ok" else pre
            pre_binding = pre.setdefault("binding", {})
            if pre.get("scene", {}).get("status") != "ok":
                break
            same = pre.get("scene", {}).get("target_id") == post.get("scene", {}).get(
                "target_id"
            ) and pre_binding.get("fingerprint") == post.get("binding", {}).get("fingerprint")
            pre_binding["stable"] = bool(same)
            pre_binding["unstable"] = not same
            if same:
                break
            pre_binding.setdefault("reason_codes", []).append(
                "interactables_changed_during_capture"
            )
        if pre.get("scene", {}).get("status") == "ok":
            self._place_page(pre.get("metrics"))
        observation = screenshot_observation(
            observation_id, screenshot, captured_at, tick_number, self.desktop_size
        )
        metadata = observation.metadata
        metadata["interactables"] = canonical_result(
            self._enrich(pre),
            observation_id=observation_id,
            screenshot_sha256=metadata["screenshot_sha256"],
            captured_at=captured_at,
            task_id=self.task_id,
            frame_geometry=FrameGeometry.from_dict(metadata["frame_geometry"]),
        )
        metadata["binding_capture_attempts"] = binding_capture_attempts
        return observation
