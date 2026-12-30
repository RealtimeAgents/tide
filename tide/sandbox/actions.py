from __future__ import annotations

# Runtime
"""Episode environment boundary for desktop capture, simulated time, and action execution."""

import json as json
import math as math
import threading as threading
import traceback as traceback
from contextlib import contextmanager as contextmanager
from dataclasses import dataclass as dataclass
from dataclasses import replace as replace
from pathlib import Path as Path
from typing import Any as Any

from tide.clock import ScaledClock
from tide.clock import episode_clocks
from tide.entity.actions import MAX_ACTION_DURATION
from tide.entity.actions import Action
from tide.entity.actions import ActionType
from tide.entity.actions import EarlierFrame
from tide.entity.actions import Observation
from tide.entity.actions import normalize_action
from tide.entity.config import EnvironmentBudgetConfig
from tide.sandbox.action_policy import PAGE_RELOAD_KEYS
from tide.sandbox.app_world import WorldNotKeptError
from tide.sandbox.budget import BudgetExceeded
from tide.sandbox.budget import Deadline
from tide.sandbox.budget import operation_budget
from tide.sandbox.guest import GuestRefused
from tide.sandbox.guest import action_timeout
from tide.sandbox.observation.capture import ensure_observation_geometry
from tide.sandbox.task_lifecycle import TaskLifecycle

ENVIRONMENT_BUDGET = EnvironmentBudgetConfig()

# A tapped key (KEY action under the token clock) stays down for this many seconds so that one
# rendered frame observes it: one 60 Hz rAF at any environment fps.
TAP_HOLD_S = 1.0 / 60.0

POINTER_ACTIONS = frozenset(
    {
        "click", "right_click", "double_click", "triple_click",
        "mouse_down", "mouse_up", "scroll", "drag", "move",
    }
)


class ActionRejected(ValueError):
    """The runtime refused a well-formed action; the model is told why and the run stays valid.
    ``case`` names the rule, by which a person who plays is told in other words
    (interface/human.html)."""

    def __init__(self, refusal: str, case: str | None = None):
        super().__init__(refusal)
        self.case = case


@dataclass(frozen=True)
class Execution:
    """What one execute() did, all of it from that call, for the kernel's shells, which answer
    their Execute with it (evaluation/shell.py, env_lanes.py)."""

    # "applied", or "failed" with its rejection or its error.
    status: str
    result: Any = None  # the execution record; {"error"} for a failed action
    coordinate_trace: Any = None  # the guest's, for an applied action the guest ran
    # Token clock: the key identities a hold_key or a key_down now holds; () otherwise.
    held_keys: tuple[str, ...] = ()
    # Wall clock: when the keys of a hold_key go up, in semantic seconds since the origin.
    held_until: float | None = None
    # The state reads of the end checks made inside the action, in order, each (ended, reason,
    # error): what check_end() answered with no error, or (False, None, the error) for one that
    # failed; also of an action that then failed. Only a token-clock key tap makes them.
    end_checks: tuple[tuple[bool, str | None, str | None], ...] = ()
    # The refusal's own words when the runtime or the guest refused the action, which leaves the
    # run valid; else the failure, for which the environment latched the run invalid. Either may
    # be "": which of the two is not None says which it is.
    rejection: str | None = None
    error: str | None = None
    # Token clock: the key identities a key_up released, for the kernel's shell, which ends their
    # leases; () otherwise.
    released_keys: tuple[str, ...] = ()


# Match keyboard repeat behavior under both clocks: repeat only the newest held
# non-modifier key, and stop when it is released. The wall-clock path pins the machine
# to the same delay and interval used by the simulated clock.
AUTOREPEAT_DELAY_S = 0.5
AUTOREPEAT_INTERVAL_S = 0.05
MODIFIER_KEYS = ("ctrl", "shift", "alt", "meta")

# X11's names of keys, which agents write as xdotool takes them, each with the one that every
# machine takes. A '+' joins keys, so a plus is the key it is on, with Shift.
X11_KEY_NAMES = {
    "comma": ",", "period": ".", "slash": "/", "backslash": "\\", "semicolon": ";",
    "apostrophe": "'", "grave": "`", "bracketleft": "[", "bracketright": "]",
    "minus": "-", "equal": "=", "plus": "shift+=",
    "page_up": "pageup", "page_down": "pagedown",
}  # fmt: skip


def _with_usual_key_names(action: Action) -> Action:
    """``action`` with its keys' X11 names replaced, before the policy or a machine reads them:
    under another name a shortcut would slip past the policy."""
    given = action.parameters.get("keys") or [action.parameters.get("key", "")]
    names = [part.strip().lower() for item in given for part in str(item).split("+")]
    if X11_KEY_NAMES.keys().isdisjoint(names):
        return action
    keys = [key for name in names for key in X11_KEY_NAMES.get(name, name).split("+")]
    parameters = {name: value for name, value in action.parameters.items() if name != "key"}
    return replace(action, parameters={**parameters, "keys": list(dict.fromkeys(keys))})


# A wall-clock lease whose keyup the guest cannot execute is retried this often, this many times,
# and then reported as an environment failure (the key is physically stuck down).
WALL_RELEASE_RETRY_S = 0.5
WALL_RELEASE_MAX_ATTEMPTS = 4

# Under a world tempo a tapped key stays down for this long, real seconds, in which the press reaches
# the page, and then until one more animation frame has run (_execute_paced_tap).
PACED_TAP_REACH_S = 1.0 / 60.0
# How long the guest takes for an action that says no duration (guest_server/server.py).
GUEST_DURATIONS_S = {ActionType.HOLD_KEY: 1.0, ActionType.DRAG: 0.5}


class GuestEnvironment:
    """Imperative environment state used by the model-independent harness scheduler."""

    def __init__(
        self,
        guest,
        task,
        frames_dir=None,
        stop_check=None,
        scene_capture=None,
        action_audit_path=None,
        clock_mode="token",
        wall_start_time=None,
        clocks=None,
    ):
        self.g = guest
        # One environment tick, from the task clock the task and its service advance by.
        fps = task.clock_snapshot()["fps"]
        self.d = 1.0 / fps
        # Wall-clock time, waits and key releases read the semantic clock; under the token clock
        # it is the FrameClock that holds the logical tick. Records read the operational clock.
        self.clocks = clocks or episode_clocks(clock_mode, fps)
        if clock_mode == "token" and self.clocks.semantic.frame_seconds != self.d:
            raise ValueError(
                f"the frame clock counts {self.clocks.semantic.frame_seconds:g} s frames, "
                f"the task {self.d:g} s ticks"
            )
        # World seconds per real second under a world tempo (tempo.py), whose semantic clock is the
        # wall clock scaled; None without one.
        scaled = isinstance(self.clocks.semantic, ScaledClock)
        self.tempo = self.clocks.semantic.rate if scaled else None
        real = self.clocks.semantic.base if scaled else self.clocks.semantic
        if clock_mode != "token" and real is not self.clocks.operational:
            raise ValueError("the wall clock reads one clock for world and real time")
        # Under a tempo, what moves the world on (tempo.py WorldPacer), which the runner sets.
        self.pacer = None
        self.t0 = (
            self.clocks.operational.time() if wall_start_time is None else float(wall_start_time)
        )
        self.clock_mode = clock_mode
        self.task = task
        # Which hooks the task has, which the environment and the kernel's shells ask.
        self.task_lifecycle = TaskLifecycle(task)
        self._episode_horizon_tick = None
        # Token-clock holds are leases on individual keys. This lets a movement hold survive later
        # actions and lets overlapping chords extend shared keys without an early keyUp.
        self._held_keys = {}
        # The one held key whose auto-repeat presses are currently scheduled (see AUTOREPEAT_*).
        self._repeat_key = None
        # What the execute() in hand reports as Execution.held_keys: the identities of the keys
        # a token-clock hold_key leased, for the kernel's shell, which ends the leases itself; ()
        # on the wall clock, whose release timer ends them.
        self._action_held_keys = ()
        # ... and as Execution.released_keys: the keys a token-clock key_up released.
        self._action_released_keys = ()
        # ... and as Execution.end_checks: the end checks its key tap made, for the kernel's
        # shell, which counts failed state reads: each (ended, reason, error) as check_end()
        # answered or failed, (False, None, None) also when the task has no end check.
        self._action_end_checks = ()
        # Wall-clock leases: identity -> {"wire", "expires_at" (semantic clock time, inf for a
        # key_down's)}, and "stuck" once the release timer gave up on the key, left for the cleanup
        # to release.
        # _wall_lock guards them and the release timer and is never held over a guest request,
        # so the key checks and the hold snapshot do not wait for one; _wall_commands serializes
        # the requests that press and release leased keys with the lease changes they make.
        self._wall_holds = {}
        self._wall_lock = threading.RLock()
        self._wall_commands = threading.RLock()
        self._wall_timer = None
        self._wall_timer_generation = 0
        self._wall_closed = False
        self._wall_release_failures = 0
        # Set by the kernel's shell: called with the invalid-run record when the release timer
        # invalidates the run.
        self.on_invalid = None
        # Result of pinning the wall display's auto-repeat to AUTOREPEAT_* (set on first use).
        self._wall_autorepeat = None
        self._held_mouse_buttons = set()
        self.scene_capture = scene_capture
        # The rules the model's actions are checked against (_reject), and how key input keeps the
        # task's focus: a page's in Chrome, an application's window (sandbox/action_policy.py).
        self.action_policy = task.action_policy(scene_capture)
        self.actions = 0
        self.frames_dir = frames_dir
        self.fi = 0
        self._fi_lock = threading.Lock()
        self.stop_check = stop_check
        # The conditions of the user messages not said yet, by message number, which the runner
        # sets (tasks/contract.py UserMessage.when). check_end asks them after a read that found the
        # task not over, and tells the kernel's shell of the ones met, which sets on_message_met.
        self.message_conditions = {}
        self.on_message_met = None
        self.on_user_spoke = None  # as well, for what the user says in answer to a question
        # Set by the runner, for the shell to call when the agent has got some of them.
        self.on_messages_received = None
        self.failed = 0
        self.capture_latencies = []
        self.capture_times = []
        self.frame_ages = []
        self.action_audit_path = Path(action_audit_path) if action_audit_path else None
        self._audit_lock = threading.Lock()

    def set_episode_horizon(self, max_tick):
        """Install the scheduler-owned hard stop for every token-clock advance."""
        value = float(max_tick)
        if not math.isfinite(value) or value < 0:
            raise ValueError("episode horizon must be a non-negative finite tick")
        self._episode_horizon_tick = value

    @property
    def _logical_tick(self):
        """The token clock's tick (frames advanced), kept by the semantic FrameClock."""
        return self.clocks.semantic.frame

    @_logical_tick.setter
    def _logical_tick(self, value):
        self.clocks.semantic.frame = value

    def tick_index(self):
        if self.clock_mode == "token":
            return self._logical_tick
        return int(self.clock_position())

    def clock_position(self):
        """Return the current clock in frames without quantizing wall time."""
        if self.clock_mode == "token":
            return self._logical_tick
        return max(0.0, (self.clocks.semantic.time() - self.t0) / self.d)

    def capture(self):
        started = self.clocks.operational.time()
        with operation_budget(
            "capture", ENVIRONMENT_BUDGET.capture_s, clock=self.clocks.operational
        ):
            obs = (
                self.scene_capture.capture(self.tick_index())
                if self.scene_capture is not None
                else Observation(*self.g.screenshot(), self.tick_index())
            )
        ensure_observation_geometry(obs)
        # The capture stamped real time; the observation carries the world's.
        if self.clock_mode == "token":
            obs.timestamp = self.clocks.semantic.monotonic()
        else:
            obs.timestamp = self.clocks.world(obs.timestamp)
        finished = self.clocks.operational.time()
        self.capture_latencies.append(finished - started)
        self.capture_times.append(getattr(obs, "timestamp", finished))
        obs.metadata["capture_latency_s"] = round(finished - started, 6)
        if self.frames_dir is not None:
            try:
                with self._fi_lock:
                    index = self.fi
                    self.fi += 1
                (self.frames_dir / f"frame_{index:05d}.jpeg").write_bytes(obs.screenshot)
            except Exception:
                pass
        return obs

    def glance(self):
        """The screen now, for the next look's earlier frames (evaluation/earlier_frames.py): one
        screenshot and its time, with no page probe. On the wall clock it is called beside the
        other operations, from a thread of its own, so it asks nothing of the task there."""
        tick = self.tick_index()
        with operation_budget(
            "earlier frame", ENVIRONMENT_BUDGET.capture_s, clock=self.clocks.operational
        ):
            screenshot, taken_at = self.g.screenshot()
            if self.clock_mode != "token":
                return EarlierFrame(screenshot, self.clocks.world(taken_at), tick)
            # The frame the clock stands at, as BrowserSceneCapture.capture waits for it.
            is_current = getattr(self.task, "captured_frame_is_current", None)
            while is_current is not None and not is_current(screenshot):
                self.clocks.operational.sleep(0.01)
                screenshot, _ = self.g.screenshot()
        return EarlierFrame(screenshot, self.clocks.semantic.monotonic(), tick)

    def attach_earlier(self, obs, earlier):
        """Give the frame just captured the earlier ones its look returns with it, and keep their
        images beside its own."""
        obs.earlier = earlier
        if self.frames_dir is not None:
            for number, frame in enumerate(earlier, 1):
                name = f"frame_{self.fi - 1:05d}_earlier_{number}.jpeg"
                (self.frames_dir / name).write_bytes(frame.screenshot)

    def wait_until_tick(self, target):
        if self.clock_mode == "token":
            target = float(target)
            if self._episode_horizon_tick is not None:
                target = min(target, self._episode_horizon_tick)
            while self._logical_tick + 1e-9 < target:
                step = min(1.0, float(target) - self._logical_tick)
                if self._held_keys:
                    # Hold expiries split the advance so the keyUp lands at its exact tick; the
                    # repeating key's presses are delivered inside the advance instead.
                    next_expiry = min(item["expires_at_tick"] for item in self._held_keys.values())
                    step = min(step, max(0.0, next_expiry - self._logical_tick))
                    if step <= 1e-9:
                        self._release_expired_clock_keys()
                        continue
                self._advance_clock(step)
                self._release_expired_clock_keys()
                if self._ended_after_step():
                    break

    def _ended_after_step(self):
        """The end check after each token step of wait_until_tick: the kernel counts failed reads,
        so every check goes to the action's end checks as (ended, reason, error), and after a
        failed one, (False, None, its traceback), the advance goes on."""
        try:
            ended, reason = self.check_end()
        except Exception:  # noqa: BLE001 - the kernel counts the failed read
            self._action_end_checks += ((False, None, traceback.format_exc()),)
            return False
        self._action_end_checks += ((ended, reason, None),)
        return ended

    def step_clock(self, step):
        """Token clock, for the kernel's shell: advance ``step`` ticks, never past the episode
        horizon. Leases are not cut, no key is released and the end is not checked: the kernel
        does each (evaluation/shell.py)."""
        step = float(step)
        if self._episode_horizon_tick is not None:
            step = min(step, self._episode_horizon_tick - self._logical_tick)
        if step > 0:
            self._advance_clock(step)

    def _advance_clock(self, step):
        """Advance the task clock ``step`` ticks, with the repeating key's presses due meanwhile."""
        repeat_events, repeats_sent = self._pending_repeat_events(step)
        try:
            with operation_budget(
                "clock advance",
                ENVIRONMENT_BUDGET.clock_advance_s,
                clock=self.clocks.operational,
            ):
                if repeat_events:
                    self.task.advance_clock(step, key_events=repeat_events)
                else:
                    self.task.advance_clock(step)
        except WorldNotKeptError as exc:
            # The step itself was made: the shell invalidates the run once it returns.
            self._invalid_run = {
                "category": "environment",
                "reason": exc.reason,
                "detail": str(exc),
            }
        except Exception as exc:
            self._invalid_run = {
                "category": "environment",
                "reason": "clock_advance_failed",
                "detail": str(exc),
            }
            raise
        if repeat_events and self._repeat_key in self._held_keys:
            self._held_keys[self._repeat_key]["repeats_sent"] = repeats_sent
        self._logical_tick += step
        if abs(self._logical_tick - round(self._logical_tick)) < 1e-9:
            self._logical_tick = int(round(self._logical_tick))

    def render_current_frame(self):
        """Publish action-visible pixels without advancing the token clock."""
        if self.clock_mode != "token":
            return None
        renderer = self.task_lifecycle.frame_renderer
        if renderer is None:
            return None
        try:
            with operation_budget(
                "frame render", ENVIRONMENT_BUDGET.clock_advance_s, clock=self.clocks.operational
            ):
                return renderer()
        except Exception as exc:
            self._invalid_run = {
                "category": "environment",
                "reason": "frame_render_failed",
                "detail": str(exc),
            }
            raise

    @staticmethod
    def _key_identity(key):
        aliases = {
            "left": "arrowleft",
            "right": "arrowright",
            "up": "arrowup",
            "down": "arrowdown",
            "control": "ctrl",
            "return": "enter",
            "esc": "escape",
            "del": "delete",
            "super": "meta",
            "cmd": "meta",
            "command": "meta",
            "win": "meta",
        }
        value = str(key).strip().lower()
        return aliases.get(value, value)

    def _named_key(self, key):
        """The key's identity, also under one of the machine's other names for it
        (ActionPolicy.key_aliases): under those a shortcut would slip past the policy."""
        name = str(key).strip().lower()
        return self._key_identity(self.action_policy.key_aliases.get(name, name))

    def _key_chord(self, action):
        raw_items = action.parameters.get("keys")
        if raw_items is None:
            raw_items = [action.parameters.get("key", "")]
        parts = []
        seen = set()
        for item in raw_items:
            for part in str(item).split("+"):
                wire = part.strip()
                identity = self._named_key(wire)
                if wire and identity not in seen:
                    parts.append((identity, wire))
                    seen.add(identity)
        if not parts:
            raise ValueError("key action requires at least one key")
        return parts, "+".join(wire for _, wire in parts)

    def _held_modifiers(self, exclude=()):
        """Modifier identities currently held under the token clock, minus ``exclude``."""
        return [
            identity
            for identity in MODIFIER_KEYS
            if identity in self._held_keys and identity not in exclude
        ]

    def _clock_key_event(self, event_type, chord, held_modifiers):
        """Send one token-clock key event within its own budget."""
        with operation_budget(
            "key press" if event_type == "keyDown" else "key release",
            ENVIRONMENT_BUDGET.key_event_s,
            clock=self.clocks.operational,
        ):
            self.task.clock_key_event(event_type, chord, held_modifiers=held_modifiers)

    def release_keys(self, keys):
        """Token clock, for the kernel's shell: release these held keys, by identity, whose lease
        ended; a key that is not held is skipped."""
        self._release_clock_keys(keys)

    def _clock_key_up(self, identities):
        """Release these held token-clock keys in one keyUp, in the order they were pressed; a key
        that is not held is skipped."""
        wanted = set(identities)
        selected = [identity for identity in self._held_keys if identity in wanted]
        if not selected:
            return
        chord = "+".join(self._held_keys[identity]["wire"] for identity in selected)
        self._clock_key_event("keyUp", chord, held_modifiers=self._held_modifiers(exclude=selected))
        for identity in selected:
            self._held_keys.pop(identity, None)
        if self._repeat_key in selected:
            self._repeat_key = None

    def _release_clock_keys(self, identities):
        """_clock_key_up, invalidating the run when it fails."""
        try:
            self._clock_key_up(identities)
        except Exception as exc:
            self._invalid_run = {
                "category": "environment",
                "reason": "clock_key_release_failed",
                "detail": str(exc),
            }
            raise

    def _release_expired_clock_keys(self):
        expired = [
            identity
            for identity, item in self._held_keys.items()
            if item["expires_at_tick"] <= self._logical_tick + 1e-9
        ]
        self._release_clock_keys(expired)

    def _start_autorepeat(self, identity):
        """A fresh press of a non-modifier key makes it the (only) auto-repeating key."""
        if identity in MODIFIER_KEYS or identity not in self._held_keys:
            self._repeat_key = None
            return
        self._repeat_key = identity
        self._held_keys[identity]["repeat_origin_tick"] = self._logical_tick
        self._held_keys[identity]["repeats_sent"] = 0

    def _pending_repeat_events(self, step):
        """Auto-repeat presses due within the next ``step`` ticks, and the repeat count after them.

        Repeat k fires at ``origin + delay + k * interval``; computing every tick from the press
        instead of accumulating an interval keeps a repeat that sits on an advance boundary from
        drifting a few ulps below the next advance's start (which the frame scheduler rejects).
        A repeat on the end of this advance goes with the next one. When that end is on the page's
        frame grid this advance renders the frame there, and the game sees the repeat a frame later
        than a keyboard would deliver it (sandbox/browser/clock.py cdp_advance_rendered_frame).
        """
        item = self._held_keys.get(self._repeat_key) if self._repeat_key else None
        if not item or "repeat_origin_tick" not in item:
            return [], None
        delay = AUTOREPEAT_DELAY_S / self.d
        interval = AUTOREPEAT_INTERVAL_S / self.d
        limit = min(self._logical_tick + step, item["expires_at_tick"])
        held_modifiers = self._held_modifiers(exclude=(self._repeat_key,))
        events = []
        sent = int(item.get("repeats_sent", 0))
        while True:
            repeat_tick = item["repeat_origin_tick"] + delay + sent * interval
            if repeat_tick >= limit - 1e-9:
                break
            events.append(
                {
                    "at_frames": max(0.0, repeat_tick - self._logical_tick),
                    "event_type": "keyDown",
                    "key": item["wire"],
                    "auto_repeat": True,
                    "held_modifiers": held_modifiers,
                }
            )
            sent += 1
        return events, sent

    def _active_hold_snapshot(self):
        # A key_down's key is held until a key_up: it has no time left to count down, and an
        # infinite one would go into the records as Infinity, which is not JSON.
        if self.clock_mode != "token":
            now = self.clocks.semantic.time()
            with self._wall_lock:
                return [
                    {"key": item["wire"], "held_until": "key_up"}
                    if item["expires_at"] == math.inf
                    else {
                        "key": item["wire"],
                        "remaining_seconds": round(max(0.0, item["expires_at"] - now), 3),
                    }
                    for item in self._wall_holds.values()
                ]
        return [
            {"key": item["wire"], "held_until": "key_up"}
            if item["expires_at_tick"] == math.inf
            else {
                "key": item["wire"],
                "remaining_simulated_seconds": round(
                    max(
                        0.0,
                        (item["expires_at_tick"] - self._logical_tick) * self.d,
                    ),
                    9,
                ),
            }
            for item in self._held_keys.values()
        ]

    def _reject_page_reload(self, action):
        """Refuse the page-reload shortcuts where reloading discards or breaks off the episode
        (ActionPolicy.refuse_reload, PAGE_RELOAD_KEYS)."""
        if not self.action_policy.refuse_reload:
            return
        try:
            parts, chord = self._key_chord(action)
        except ValueError:
            return  # the guest rejects an empty chord with HTTP 400
        identities = {identity for identity, _ in parts}
        with self._wall_lock:
            held = set(self._held_keys) | set(self._wall_holds)
        if identities & PAGE_RELOAD_KEYS or (
            "r" in identities and (identities | held) & {"ctrl", "meta"}
        ):
            raise ActionRejected(
                f"page reload shortcut {chord!r} is disabled: reloading the page would break off "
                "this episode",
                "shortcut",
            )

    def _reject_blocked_chord(self, action):
        """Refuse the chords the task's policy blocks: those that operate the browser or the
        desktop instead of the page or the application (ActionPolicy.blocked_chords)."""
        try:
            parts, chord = self._key_chord(action)
        except ValueError:
            return
        pressed = {identity for identity, _ in parts}
        with self._wall_lock:
            held = set(self._held_keys) | set(self._wall_holds)
        active = pressed | (held & set(MODIFIER_KEYS))
        for shortcut, refusal in self.action_policy.blocked_chords.items():
            if shortcut <= active and shortcut - set(MODIFIER_KEYS) <= pressed:
                raise ActionRejected(refusal.format(chord=chord), "shortcut")

    def _reject_unlisted_key(self, action):
        """Refuse a key the task does not take (ActionPolicy.allowed_keys)."""
        allowed = self.action_policy.allowed_keys
        if allowed is None:
            return
        try:
            parts, chord = self._key_chord(action)
        except ValueError:
            return
        if any(identity not in allowed for identity, _ in parts):
            raise ActionRejected(
                f"key {chord!r} is disabled: this task takes only "
                + (", ".join(sorted(allowed)) or "no keys"),
                "key",
            )

    def _reject_blocked_pointer_action(self, action):
        """Refuse a pointer action the task does not take (ActionPolicy.blocked_pointer_actions).
        Where right_click is, a click, press or drag with the right button is refused too; its
        mouse_up is not, so a button held already can be let go."""
        kind = action.action_type.value
        blocked = self.action_policy.blocked_pointer_actions
        if kind in blocked:
            raise ActionRejected(f"{kind} is disabled in this task", kind)
        if (
            "right_click" in blocked
            and kind != "mouse_up"
            and (action.parameters or {}).get("button") == "right"
        ):
            raise ActionRejected(
                f"{kind} with the right button is disabled in this task", "right_button"
            )

    def _reject_zoom_scroll(self, action):
        """Refuse Ctrl/Meta+wheel where the policy says so (ActionPolicy.refuse_zoom_scroll):
        Chrome zooms the page and every mark is displaced afterwards."""
        if not self.action_policy.refuse_zoom_scroll or action.action_type != ActionType.SCROLL:
            return
        modifier = (action.parameters or {}).get("modifier")
        pressed = {self._named_key(part) for part in str(modifier or "").split("+")}
        with self._wall_lock:
            held = set(self._held_keys) | set(self._wall_holds)
        if (pressed | held) & {"ctrl", "meta"}:
            raise ActionRejected(
                "ctrl/meta+scroll is disabled: it zooms the browser instead of scrolling the page",
                "zoom",
            )

    def _reject_outside_region(self, action):
        """Refuse pointer input outside the task's region (ActionPolicy.pointer_region): the page's
        viewport, not the browser's toolbar and tabs; the application's window, not the desktop.
        Each of the action's points must lie in one of the region's rectangles, a drag's two ends
        not necessarily in the same one. Without a region the action may land anywhere, unless the
        policy refuses it then (ActionPolicy.no_region_refusal) and brings the region back for the
        next action."""
        region = self.action_policy.pointer_region()
        if not region:
            refusal = self.action_policy.no_region_refusal
            # Letting a button go is always allowed: one pressed before the window went stays
            # down otherwise.
            if refusal is None or action.action_type == ActionType.MOUSE_UP:
                return
            self.action_policy.ensure_focus()
            raise ActionRejected(refusal.format(action=action.action_type.value), "no_window")
        desktop, _ = normalize_action(action)
        params = desktop.parameters or {}
        for x_key, y_key in (("x", "y"), ("x1", "y1"), ("x2", "y2")):
            x, y = params.get(x_key), params.get(y_key)
            if not (isinstance(x, (int, float)) and isinstance(y, (int, float))):
                continue
            if not any(
                left <= x < left + width and top <= y < top + height
                for left, top, width, height in region
            ):
                does = "scroll" if action.action_type == ActionType.SCROLL else "click"
                raise ActionRejected(
                    self.action_policy.region_refusal.format(action=action.action_type.value),
                    f"{does}_{self.action_policy.region}",
                )

    def _reject_unnamed_wall_key_down(self, action):
        """Refuse a wall-clock key_down of a key the machine cannot hold (Machine.can_hold): a
        hold_key of one falls back to the guest's hold, which blocks for its duration, and a
        key_down has no duration."""
        parts, chord = self._key_chord(action)
        if not all(self.g.can_hold(identity) for identity, _ in parts):
            raise ActionRejected(
                f"key_down cannot hold {chord!r}: it holds {self.g.holdable_keys}"
            )

    def _reject(self, action):
        """Run the _reject_* checks that apply to the action. A key_up is never refused: letting a
        key go is always safe."""
        if action.action_type in (ActionType.KEY, ActionType.HOLD_KEY, ActionType.KEY_DOWN):
            self._reject_page_reload(action)
            self._reject_blocked_chord(action)
            self._reject_unlisted_key(action)
            if self.clock_mode != "token" and action.action_type == ActionType.KEY_DOWN:
                self._reject_unnamed_wall_key_down(action)
        elif action.action_type.value in POINTER_ACTIONS:
            self._reject_blocked_pointer_action(action)
            self._reject_zoom_scroll(action)
            self._reject_outside_region(action)

    def refusal(self, action) -> ActionRejected | None:
        """Why execute() would refuse ``action``, with the words the model gets; None when it would
        carry it out. For a person's input, which reaches the desktop without it
        (interface/human.py)."""
        try:
            self._reject(action)
        except ActionRejected as refused:
            return refused
        return None

    def _sends_clock_key(self, action):
        """Token clock: whether the task sends this action's keys itself (clock_key_event). A key
        it cannot hold down is tapped by the guest and refused as a hold, which the guest would
        time in real seconds."""
        if not self.task_lifecycle.takes_clock_keys or action.action_type not in (
            ActionType.KEY,
            ActionType.HOLD_KEY,
            ActionType.KEY_DOWN,
            ActionType.KEY_UP,
        ):
            return False
        holds = self.task_lifecycle.holds_clock_key
        if holds is None or action.action_type == ActionType.KEY_UP:
            return True
        try:
            parts, chord = self._key_chord(action)
        except ValueError:
            return False  # the guest rejects an empty chord with HTTP 400
        if all(holds(identity) for identity, _ in parts):
            return True
        if action.action_type == ActionType.KEY:
            return False
        raise ActionRejected(
            f"{action.action_type.value} cannot hold {chord!r}: it holds {self.g.holdable_keys}"
        )

    def _count_as_held(self, parts):
        """Keys whose press or release failed may still be down on the page: count them as held,
        so that the cleanup releases them (a key held already keeps its lease). A key that was up
        gets that keyUp as an event too, but the cleanup comes after the scored snapshot is
        frozen."""
        for identity, wire in parts:
            self._held_keys.setdefault(
                identity, {"wire": wire, "expires_at_tick": self._logical_tick}
            )

    def _execute_clock_key(self, action):
        # By their usual names: what the agent wrote may be one that a page or an application is not sent by.
        parts = [(identity, identity) for identity, _ in self._key_chord(action)[0]]
        chord = "+".join(identity for identity, _ in parts)
        requested_identities = {identity for identity, _ in parts}
        if action.action_type == ActionType.KEY:
            repeat = int(action.parameters.get("repeat", 1))
            overlapping = [identity for identity, _ in parts if identity in self._held_keys]
            # Modifiers held by an earlier hold_key stay down: they only flag the tap's events.
            inherited_modifiers = self._held_modifiers(exclude=requested_identities)
            for _ in range(repeat):
                try:
                    self._clock_key_event("keyDown", chord, held_modifiers=inherited_modifiers)
                    # A new press of a repeatable key takes over auto-repeat on a real keyboard;
                    # the tap is released before its first repeat could fire, so nothing repeats
                    # afterwards. Modifier keys do not repeat and leave the repeating key alone.
                    if any(identity not in MODIFIER_KEYS for identity, _ in parts):
                        self._repeat_key = None
                    # Games that poll key state once per draw (reading a keys-down map in draw())
                    # never see a keyDown+keyUp delivered inside one frozen instant. Render
                    # one frame with the key down before releasing it (~17 ms of virtual time).
                    self.wait_until_tick(self._logical_tick + TAP_HOLD_S / self.d)
                    self._clock_key_event("keyUp", chord, held_modifiers=inherited_modifiers)
                except Exception:
                    self._count_as_held(parts)
                    raise
            # A tap of an already-held key must not terminate its outstanding lease. The lease may
            # have expired during the rendered frame above, so only keys still held are pressed
            # again.
            restore_identities = [item for item in overlapping if item in self._held_keys]
            if restore_identities:
                restore = "+".join(self._held_keys[item]["wire"] for item in restore_identities)
                self._clock_key_event(
                    "keyDown",
                    restore,
                    held_modifiers=self._held_modifiers(exclude=restore_identities),
                )
                for identity in restore_identities:
                    if identity not in MODIFIER_KEYS:
                        self._start_autorepeat(identity)
            return {
                "logical_key": chord,
                "effective_chord": "+".join(
                    [
                        *(
                            self._held_keys[item]["wire"]
                            for item in inherited_modifiers
                            if item in self._held_keys
                        ),
                        chord,
                    ]
                ),
                "repeat": repeat,
                "active_holds": self._active_hold_snapshot(),
                "active_mouse_buttons": sorted(self._held_mouse_buttons),
            }

        if action.action_type == ActionType.KEY_UP:
            # The held keys go up, whichever action pressed them; a key that is not held sends
            # nothing, as a keyboard cannot let go of a key that is up.
            released = [identity for identity, _ in parts if identity in self._held_keys]
            released_wires = [self._held_keys[identity]["wire"] for identity in released]
            self._clock_key_up(released)
            self._action_released_keys = tuple(released)
            return {
                "logical_key": chord,
                "released_keys": released_wires,
                "active_holds": self._active_hold_snapshot(),
                "active_mouse_buttons": sorted(self._held_mouse_buttons),
            }

        # A key_down holds its keys until a key_up or the episode's end.
        key_down = action.action_type == ActionType.KEY_DOWN
        duration = math.inf if key_down else float(action.parameters.get("duration", 1.0))
        expires_at = self._logical_tick + duration / self.d
        # Keys that are already down are only extended: a keyboard cannot press a held key again,
        # and grid games move one cell per keydown, so a second press would be an extra move.
        new_parts = [
            (identity, wire) for identity, wire in parts if identity not in self._held_keys
        ]
        # Only the new keys are sent, so every held modifier flags them, the requested ones
        # included: after key_down shift, key_down shift+left sends Left with Shift.
        inherited_modifiers = self._held_modifiers()
        extended = [identity for identity, _ in parts if identity in self._held_keys]
        new_chord = "+".join(wire for _, wire in new_parts)
        if new_parts:
            try:
                self._clock_key_event("keyDown", new_chord, held_modifiers=inherited_modifiers)
                if duration <= 1e-9:
                    self._clock_key_event("keyUp", new_chord, held_modifiers=inherited_modifiers)
            except Exception:
                self._count_as_held(new_parts)
                raise
        if duration <= 1e-9:
            if new_parts:
                # The transient press took over auto-repeat and was released at once.
                self._repeat_key = None
        else:
            for identity, wire in parts:
                current = self._held_keys.get(identity)
                self._held_keys[identity] = {
                    **(current or {}),
                    "wire": current["wire"] if current else wire,
                    "expires_at_tick": max(
                        current["expires_at_tick"] if current else self._logical_tick,
                        expires_at,
                    ),
                }
            for identity, _ in new_parts:
                if identity not in MODIFIER_KEYS:
                    self._start_autorepeat(identity)
            self._action_held_keys = tuple(identity for identity, _ in parts)
        return {
            "logical_key": chord,
            "effective_chord": "+".join(
                [
                    *(
                        self._held_keys[item]["wire"]
                        for item in inherited_modifiers
                        if item in self._held_keys
                    ),
                    chord,
                ]
            ),
            "pressed_keys": [wire for _, wire in new_parts],
            "extended_keys": [
                self._held_keys[item]["wire"] for item in extended if item in self._held_keys
            ],
            **(
                {}
                if key_down
                else {"hold_ticks": duration / self.d, "duration_simulated_seconds": duration}
            ),
            "auto_repeat": {
                "delay_seconds": AUTOREPEAT_DELAY_S,
                "interval_seconds": AUTOREPEAT_INTERVAL_S,
                "repeating_key": (
                    self._held_keys[self._repeat_key]["wire"]
                    if self._repeat_key in self._held_keys
                    else None
                ),
            },
            "active_holds": self._active_hold_snapshot(),
            "active_mouse_buttons": sorted(self._held_mouse_buttons),
        }

    # ---- wall-clock holds -------------------------------------------------------------------
    @contextmanager
    def _wall_commands_within_budget(self):
        """Hold ``_wall_commands``. The release timer holds it during its guest request, which an
        operation waits for no longer than its budget lasts."""
        deadline = Deadline(None, "wall key commands")
        left = deadline.remaining()
        if not self._wall_commands.acquire(timeout=-1 if left is None else left):
            raise deadline.exceeded()
        try:
            yield
        finally:
            self._wall_commands.release()

    def _wall_release(self, identities):
        """Release the given wall-clock leases (caller holds ``_wall_commands``)."""
        with self._wall_lock:
            selected = [identity for identity in identities if identity in self._wall_holds]
        if not selected:
            return
        self.g.release_keys(selected)
        with self._wall_lock:
            for identity in selected:
                self._wall_holds.pop(identity, None)

    def _wall_release_due(self, generation):
        invalid = None
        with self._wall_commands:
            with self._wall_lock:
                if self._wall_closed or generation != self._wall_timer_generation:
                    return
                now = self.clocks.semantic.time()
                expired = [
                    identity
                    for identity, item in self._wall_holds.items()
                    if not item.get("stuck") and item["expires_at"] <= now + 1e-3
                ]
            try:
                self._wall_release(expired)
            except Exception as exc:
                # A key the guest cannot release stays physically down (and auto-repeating). Retry
                # briefly with a floor between attempts; then treat the stuck key as an
                # environment failure instead of hammering the guest from this timer forever, and
                # leave it to the cleanup.
                with self._wall_lock:
                    self._wall_release_failures += 1
                    if self._wall_release_failures < WALL_RELEASE_MAX_ATTEMPTS:
                        self._schedule_wall_release(min_delay=WALL_RELEASE_RETRY_S)
                        return
                    for identity in expired:
                        self._wall_holds[identity]["stuck"] = True
                    if not getattr(self, "_invalid_run", None):
                        self._invalid_run = invalid = {
                            "category": "environment",
                            "reason": "wall_key_release_failed",
                            "detail": str(exc),
                        }
            else:
                with self._wall_lock:
                    self._wall_release_failures = 0
            with self._wall_lock:
                self._schedule_wall_release()
        # On this timer's thread and outside the locks: the callback is the shell's.
        if invalid is not None and self.on_invalid is not None:
            self.on_invalid(invalid)

    def _schedule_wall_release(self, min_delay=0.0):
        """Arm one timer for the earliest outstanding wall lease (caller holds ``_wall_lock``).

        A timer that fired already cannot be cancelled and may be waiting for _wall_commands: the
        generation it was armed with tells it that it has been replaced."""
        if self._wall_timer is not None:
            self._wall_timer.cancel()
            self._wall_timer = None
        self._wall_timer_generation += 1
        # A key_down's lease never expires: a timer for it would wait forever.
        due = [
            item["expires_at"]
            for item in self._wall_holds.values()
            if not item.get("stuck") and item["expires_at"] != math.inf
        ]
        if self._wall_closed or not due:
            return
        clock = self.clocks.semantic
        # The leases are world seconds; the floor between two attempts is real ones.
        delay = max(float(min_delay) * (self.tempo or 1.0), min(due) - clock.time())
        generation = self._wall_timer_generation
        self._wall_timer = clock.timer(delay, lambda: self._wall_release_due(generation))

    def pin_key_repeat(self):
        """Pin the wall display's auto-repeat to the values the token clock emulates (once).

        The machine's desktop applies keyboard settings of its own; pinning makes the wall clock
        independent of its defaults and records whether the pin took effect. The desktop repeats
        in real time: a world tempo scales both, so that a key repeats as often in the world.
        """
        if self._wall_autorepeat is not None:
            return self._wall_autorepeat
        tempo = self.tempo or 1.0
        delay_ms = round(AUTOREPEAT_DELAY_S * 1000.0 / tempo)
        rate_hz = max(1, round(tempo / AUTOREPEAT_INTERVAL_S))
        try:
            self.g.set_key_repeat(delay_ms, rate_hz)
            self._wall_autorepeat = {"pinned": True, "delay_ms": delay_ms, "rate_hz": rate_hz}
        except Exception as exc:
            self._wall_autorepeat = {
                "pinned": False,
                "delay_ms": delay_ms,
                "rate_hz": rate_hz,
                "detail": str(exc)[:200],
            }
        return self._wall_autorepeat

    def _execute_wall_hold(self, action):
        """Press the chord now and release it when the lease expires; never block the loop.

        The lease lasts ``duration`` from the request to press to the request to release: both
        take about as long to reach the desktop, so the keys are down for ``duration``. After a
        slow press they stay down at least min(duration, TAP_HOLD_S) more: TAP_HOLD_S is the token
        clock's tap, 1/60 s (the guest's wall-clock tap is 1/30 s). A key_down's lease lasts until
        a key_up or the episode's end; _reject has refused one of a key the machine cannot hold.
        """
        parts, chord = self._key_chord(action)
        key_down = action.action_type == ActionType.KEY_DOWN
        if key_down:
            duration = math.inf
        else:
            duration = float(action.parameters.get("duration", 1.0))
            if not math.isfinite(duration) or duration <= 0:
                return None
        if not all(self.g.can_hold(identity) for identity, _ in parts):
            return None
        with self._wall_commands_within_budget():
            autorepeat = self.pin_key_repeat()
            now = self.clocks.semantic.time()
            with self._wall_lock:
                new_parts = [
                    (identity, wire) for identity, wire in parts if identity not in self._wall_holds
                ]
            if new_parts:
                try:
                    self.g.press_keys([identity for identity, _ in new_parts])
                except Exception:
                    self._count_as_held_on_the_wall(action)
                    raise
            pressed_at = self.clocks.semantic.time()
            expires_at = max(now + duration, pressed_at + min(duration, TAP_HOLD_S))
            with self._wall_lock:
                for identity, wire in parts:
                    current = self._wall_holds.get(identity)
                    self._wall_holds[identity] = {
                        "wire": current["wire"] if current else wire,
                        "expires_at": max(current["expires_at"] if current else now, expires_at),
                    }
                self._schedule_wall_release()
            result = {
                "status": "ok",
                "timestamp": now,
                "logical_key": chord,
                "pressed_keys": [wire for _, wire in new_parts],
                "extended_keys": [
                    wire for identity, wire in parts if identity not in dict(new_parts)
                ],
                **({} if key_down else {"duration_seconds": duration}),
                "non_blocking": True,
                "display_autorepeat": autorepeat,
                "active_holds": self._active_hold_snapshot(),
                "active_mouse_buttons": sorted(self._held_mouse_buttons),
            }
            if not key_down:
                # A key an earlier hold keeps down longer goes up at that one's end.
                result["lease_seconds"] = round(expires_at - now, 3)
                self._action_held_until = expires_at - self.t0
            return result

    def _execute_paced_tap(self, action):
        """Under a world tempo, tap a key in a world of animation frames; None for any other action.

        A game that reads the keys once per frame sees a tap only when a frame runs while the key
        is down. The guest holds it for a fixed real time, in which a slow world may run none: here
        the pacer says when the frames have run. A world that has come to its end runs no more, and
        the key goes up at once."""
        if (
            self.tempo is None
            or action.action_type != ActionType.KEY
            or self.task_lifecycle.animation_fps is None
        ):
            return None
        parts, chord = self._key_chord(action)
        keys = [identity for identity, _ in parts]
        if not all(self.g.can_hold(key) for key in keys):
            return None
        repeat = int(action.parameters.get("repeat", 1))
        for index in range(repeat):
            if index:
                self._let_a_frame_see_the_keys()
            self.g.press_keys(keys)
            self._let_a_frame_see_the_keys()
            self.g.release_keys(keys[::-1])
        return {"status": "ok", "logical_key": chord, "repeat": repeat}

    def _let_a_frame_see_the_keys(self):
        """Wait until the page has the key input just sent and a frame has run on it, within the
        action's budget."""
        deadline = Deadline(None, "key tap")
        self.clocks.operational.sleep(PACED_TAP_REACH_S)
        if not self.pacer.run_frame(deadline.remaining()):
            raise deadline.exceeded()

    def _guest_action(self, action):
        """``action`` as the guest is asked for it. Under a world tempo its duration, world
        seconds, becomes the real ones the guest takes over it, at most the guest's limit: a slow
        world's long drag ends early there rather than being refused."""
        kind, parameters = action.action_type, action.parameters
        duration = parameters.get("duration", GUEST_DURATIONS_S.get(kind))
        if self.tempo is None or duration is None:
            return action
        real_s = min(duration / self.tempo, MAX_ACTION_DURATION)
        return replace(action, parameters={**parameters, "duration": real_s})

    def _execute_wall_key_up(self, action):
        """Release the chord's held keys, whichever action pressed them; a key that is not held
        sends nothing. A release timer armed for one of them finds it gone and arms the next."""
        parts, chord = self._key_chord(action)
        identities = [identity for identity, _ in parts]
        with self._wall_commands_within_budget():
            with self._wall_lock:
                released = [
                    self._wall_holds[identity]["wire"]
                    for identity in identities
                    if identity in self._wall_holds
                ]
            self._wall_release(identities)
        return {"status": "ok", "logical_key": chord, "released_keys": released}

    def _count_as_held_on_the_wall(self, action):
        """The keys of an action whose press or release failed may still be down on the desktop:
        count those the machine can hold as held, so that the cleanup releases them (a key held
        already keeps its lease). Releasing a key that is up does nothing."""
        try:
            parts, _ = self._key_chord(action)
        except ValueError:
            return
        # The release timer may hold _wall_commands for its guest request: wait no longer than the
        # action's budget lasts, and record nothing without it (the run is invalid already).
        try:
            left = Deadline(None, "wall key commands").remaining()
        except BudgetExceeded:
            left = 0.0
        if not self._wall_commands.acquire(timeout=-1 if left is None else left):
            return
        try:
            with self._wall_lock:
                now = self.clocks.semantic.time()
                for identity, wire in parts:
                    if self.g.can_hold(identity):
                        self._wall_holds.setdefault(identity, {"wire": wire, "expires_at": now})
        finally:
            self._wall_commands.release()

    def _restore_wall_holds(self, action):
        """Press wall-held keys again after a guest action released them.

        A `key` tap goes to the guest as a press and release, which ends the hold of any key
        in its chord, as does a pointer action's modifier, which the guest presses and releases
        around it (guest_server/server.py _with_modifier); the token path re-presses such keys
        so the lease survives, and the wall path must do the same. Returns the wires pressed
        again, if any.
        """
        modifier = action.parameters.get("modifier")
        if modifier:
            identities = [self._named_key(part) for part in modifier.split("+")]
        else:
            try:
                parts, _ = self._key_chord(action)
            except ValueError:
                return []
            identities = [identity for identity, _ in parts]
        # Only actions add leases and the release timer only ends them: a chord with no key held
        # now has none to press again.
        with self._wall_lock:
            if not any(identity in self._wall_holds for identity in identities):
                return []
        with self._wall_commands_within_budget():
            with self._wall_lock:
                selected = [identity for identity in identities if identity in self._wall_holds]
                wires = [self._wall_holds[identity]["wire"] for identity in selected]
            if not selected:
                return []
            self.g.press_keys(selected)
            return wires

    def _release_wall_holds(self):
        with self._wall_lock:
            self._wall_closed = True
            if self._wall_timer is not None:
                self._wall_timer.cancel()
                self._wall_timer = None
        with self._wall_commands:
            self._wall_release(list(self._wall_holds))

    def _release_mouse_inputs(self):
        """Release each held mouse button on its own: one that fails stays held, and the failures
        are raised together once every button was tried."""
        errors = []
        for button in list(self._held_mouse_buttons):
            try:
                self.g.execute_action(Action(ActionType.MOUSE_UP, {"button": button}))
            except Exception as exc:  # noqa: BLE001 - the other buttons are still released
                errors.append(exc)
            else:
                self._held_mouse_buttons.discard(button)
        if errors:
            raise ExceptionGroup("held mouse buttons were not released", errors)

    def release_inputs(self):
        """Best-effort episode cleanup for every stateful input primitive. It runs once the
        outcome is latched: a failure raises for the caller to log and leaves the run as it was."""
        try:
            if self.clock_mode == "token" and self.task_lifecycle.takes_clock_keys:
                self._clock_key_up(list(self._held_keys))
            if self.clock_mode != "token":
                self._release_wall_holds()
        finally:
            self._release_mouse_inputs()

    @staticmethod
    def _refusal(exc):
        """The refusal of the model's action, the runtime's (ActionRejected) or the guest agent's
        (GuestRefused), if ``exc`` is one.

        The guest validates every action body (unknown key names such as ``ctrl+plus``,
        unexpected parameters, ...) and answers 400 on /action. That is the model's action being
        rejected, not an environment failure, so it must not invalidate the run. The guest's
        refusal that comes after the action's budget ran out is one too, and the BudgetExceeded
        keeps it as its cause: the late answer still shows that the guest works. The runtime's own
        checks wait for nothing and refuse first. A 4xx from another endpoint, such as the one
        that presses held keys, does not show that the environment works, and the run is invalid.
        """
        if isinstance(exc, (ActionRejected, GuestRefused)):
            return exc
        if isinstance(exc.__cause__, GuestRefused):
            return exc.__cause__
        return None

    def _execution_failed(self, exc):
        self.failed += 1
        refusal = self._refusal(exc)
        if refusal is None and not getattr(self, "_invalid_run", None):
            self._invalid_run = {
                "category": "environment",
                "reason": "action_execution_failed",
                "detail": str(exc),
            }
        # The model is told the refusal's own words; the execution result keeps the whole failure.
        return Execution(
            "failed",
            {"error": str(exc)},
            held_keys=self._action_held_keys,
            end_checks=self._action_end_checks,
            rejection=None if refusal is None else str(refusal),
            error=str(exc) if refusal is None else None,
        )

    def execute(self, action):
        """Apply one action and return what it did (Execution).

        On the token clock a key_down and a key_up of a task that takes no clock keys go to the
        guest, which refuses them: held through the desktop, a key would auto-repeat in real time,
        also while the world stands still."""
        self._action_held_keys = ()
        self._action_held_until = None
        self._action_released_keys = ()
        self._action_end_checks = ()
        action = _with_usual_key_names(action)
        action_type = action.action_type
        try:
            if self.clock_mode == "token" and self._sends_clock_key(action):
                self._reject(action)
                result = self._execute_clock_key(action)
                self.actions += 1
                return Execution(
                    "applied",
                    result,
                    held_keys=self._action_held_keys,
                    end_checks=self._action_end_checks,
                    released_keys=self._action_released_keys,
                )
            guest_action = self._guest_action(action)
            budget = action_timeout(guest_action, ENVIRONMENT_BUDGET.action_s)
            with operation_budget(
                f"{action_type.value} action", budget, clock=self.clocks.operational
            ):
                # On the wall clock the hold, the re-press after a guest tap and counting the keys
                # of a failed guest request as held wait for the release timer's guest request in
                # flight only while the budget lasts; the key and scroll checks and the hold
                # snapshot below read the leases without waiting for it.
                self._reject(action)
                # Remaining keyboard input travels through the desktop to whatever has the focus:
                # the policy gives it back to the page or the application's window first.
                focus_restored = action_type in (
                    ActionType.KEY,
                    ActionType.HOLD_KEY,
                    ActionType.KEY_DOWN,
                    ActionType.KEY_UP,
                    ActionType.TYPE,
                ) and self.action_policy.ensure_focus()
                barrier_snapshot = self.task_lifecycle.begin_gui_action()
                # How far the world had got when the input went out: behind the tempo's time by
                # the pacer's lag.
                world_s = None if self.tempo is None else self.pacer.world_s
                result = None
                if self.clock_mode != "token" and action_type in (
                    ActionType.HOLD_KEY,
                    ActionType.KEY_DOWN,
                ):
                    # A hold of keys the machine cannot hold and a zero-length hold fall through
                    # to the guest, which validates them (HTTP 400 for unsupported names).
                    result = self._execute_wall_hold(action)
                elif self.clock_mode != "token" and action_type == ActionType.KEY_UP:
                    result = self._execute_wall_key_up(action)
                if result is None:
                    wall_key = self.clock_mode != "token" and action_type in (
                        ActionType.KEY,
                        ActionType.HOLD_KEY,
                    )
                    try:
                        result = self._execute_paced_tap(action)
                        if result is None:
                            result = self.g.execute_action(guest_action)
                    except Exception as exc:
                        # The guest presses and releases these keys itself; a refusal pressed none.
                        if wall_key and self._refusal(exc) is None:
                            self._count_as_held_on_the_wall(action)
                        raise
                    if wall_key or (
                        self.clock_mode != "token" and action.parameters.get("modifier")
                    ):
                        restored = self._restore_wall_holds(action)
                        if restored:
                            if not isinstance(result, dict):
                                result = {"guest_result": result}
                            result["restored_wall_holds"] = restored
                if barrier_snapshot is not None:
                    barrier_result = self.task_lifecycle.complete_gui_action(barrier_snapshot)
                    if not isinstance(result, dict):
                        result = {"guest_result": result}
                    result["business_action_barrier"] = barrier_result
                active_holds = self._active_hold_snapshot()
            if world_s is not None:
                result["world_reached_s"] = round(world_s, 6)
            if focus_restored:
                if not isinstance(result, dict):
                    result = {"guest_result": result}
                result["page_focus_restored"] = True
            coordinate_trace = (result or {}).get("coordinate_trace")
            if action_type == ActionType.MOUSE_DOWN:
                self._held_mouse_buttons.add(action.parameters.get("button", "left"))
            elif action_type == ActionType.MOUSE_UP:
                self._held_mouse_buttons.discard(action.parameters.get("button", "left"))
            if isinstance(result, dict):
                result["active_holds"] = active_holds
                result["active_mouse_buttons"] = sorted(self._held_mouse_buttons)
            self.actions += 1
            return Execution(
                "applied",
                result,
                coordinate_trace,
                held_keys=self._action_held_keys,
                held_until=self._action_held_until,
                end_checks=self._action_end_checks,
            )
        except Exception as exc:
            return self._execution_failed(exc)

    def record_lifecycle(self, record):
        if self.action_audit_path is None:
            return
        with self._audit_lock:
            with self.action_audit_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")

    def say_messages(self):
        """Tell the kernel's shell of the user messages whose condition is met, each once; from any
        thread, before the shell runs too, which then finds them with its first state read."""
        if self.on_message_met is None:
            return
        for number in [n for n, when in [*self.message_conditions.items()] if when()]:
            if self.message_conditions.pop(number, None) is not None:
                self.on_message_met(number)

    def say(self, text):
        """The user says ``text`` now, which no message of the task had."""
        if self.on_user_spoke is not None:
            self.on_user_spoke(text)

    def check_end(self):
        """Ask the task whether the episode is over, for the kernel's shell: ``(ended, reason)``.

        ``_invalid_run`` is neither read nor written: a failed read raises, and the kernel counts
        it (evaluation/shell.py). On the wall clock one read has its own, shorter budget.
        """
        if self.stop_check is None and not self.message_conditions:
            return False, None
        budget = (
            ENVIRONMENT_BUDGET.state_read_s
            if self.clock_mode == "token"
            else ENVIRONMENT_BUDGET.wall_state_read_s
        )
        with operation_budget("state read", budget, clock=self.clocks.operational):
            terminal = self.stop_check is not None and self.stop_check()
            if not terminal:
                self.say_messages()
        if not terminal:
            return False, None
        return True, terminal if isinstance(terminal, str) else None


# Task packages import these two from here.
from tide.sandbox.lane import LANE_PORTS as LANE_PORTS
from tide.sandbox.lane import isolated_task_port as isolated_task_port
