"""A task played in a desktop application on the lane's machine, not in Chrome.

The subclass says which program to start (app_command), which window is its main one (window) and
which files an episode needs (prepare_episode_files). DesktopApp starts the program, keeps its
window maximized and in front, and gives the action layer the rules for it (action_policy). It
does so through ``self.machine`` (sandbox/machine.py), so nothing here depends on the operating
system.

On the native wall clock the application runs on the machine's time, as any program does. The token
clock, the pause clock and a world tempo run it on a clock of its own (sandbox/app_world.py), which
stands or runs at the tempo while the desktop around it goes on in real time. They take a subclass
that defines ``app_time_s``; ``tide check --clock`` tries one out. What such a task has to mind:

- The application sees its own date. A task that compares times asks app_unix_s(), not the host's
  clock, and an event the application logs is in world seconds after the origin's date.
- A hook that asks the application itself, over its HTTP or websocket interface, asks inside
  ``with self.app_answers():``, since the world may stand. Reading its files needs nothing.
- What the application has to finish before it can be scored, such as a recording, goes inside
  ``with self.app_running():`` in evaluation_snapshot: the world stands at the episode's end, and
  what the application does from then on is after it, for the task to leave out.
- Whatever the application needs in its own time, such as a sound server, app_command starts, so
  that it is on the same clock: ``["bash", "-c", "pulseaudio --start && exec player"]``.
"""

from __future__ import annotations

import time
from contextlib import nullcontext
from typing import TYPE_CHECKING

from tide.tasks.contract import Capabilities, Task

if TYPE_CHECKING:
    from contextlib import AbstractContextManager

    from tide.sandbox.action_policy import ActionPolicy
    from tide.sandbox.app_world import AppWorld
    from tide.sandbox.machine import Machine, WindowMatch


class DesktopApp(Task):
    """One task played in a desktop application on the machine's screen."""

    capabilities = Capabilities()

    # The application's world while it runs on a clock of its own; None on the native wall clock.
    world: AppWorld | None = None
    # The app's main window.
    window: WindowMatch
    app_start_timeout_s: float = 60
    # The desktop's panel takes screen space and shows the agent a taskbar the task does not mean.
    hide_panel: bool = True
    allowed_keys: frozenset[str] | None = None
    blocked_pointer_actions: frozenset[str] = frozenset()

    def app_command(self) -> list[str]:
        """The argv that starts the application."""
        raise NotImplementedError

    def app_environment(self) -> dict[str, str]:
        """The variables the application needs beyond those the machine gives every application."""
        return {}

    def prepare_episode_files(self) -> None:
        """Copy the data and configuration this seed's episode needs (Machine.put, Machine.run)."""

    def app_time_s(self) -> float:
        """How far the application has got, in its own seconds, read from its own state: the frames
        it has drawn over its frame rate, say. Only differences count. A subclass that defines it
        can be paused, stepped and run at a tempo, and the run is invalid when this does not go on
        as fast as the application's clock.

        So it must go on by itself from the origin to the episode's end, whatever the agent does: a
        player's position that the agent can pause is no such count. It must come from the
        application, not from a clock tide could read itself. It is called every few seconds, under
        a tempo on a thread of its own, and should answer within a tenth of a second."""
        raise NotImplementedError

    def machine_problem(self, machine: Machine) -> str | None:
        problem = machine.application_problem()
        return problem and f"{problem}, which task {self.task_id} needs"

    @property
    def can_step(self) -> bool:
        return type(self).app_time_s is not DesktopApp.app_time_s

    def provision(self) -> None:
        if self.hide_panel:
            self.machine.hide_desktop()
        self.prepare_episode_files()
        self._start_app()

    def reset_episode(self) -> dict:
        self.machine.stop_app()
        self.prepare_episode_files()
        self._start_app()
        self.applied_seed = self.seed
        return {"applied_seed": self.applied_seed}

    def start_episode(self) -> dict:
        return {"clock_origin": self.app_unix_s(), "start_hold": True}

    def action_policy(self, scene_capture) -> ActionPolicy:
        from tide.sandbox.action_policy import desktop_policy

        return desktop_policy(
            self.machine,
            allowed_keys=self.allowed_keys,
            blocked_pointer_actions=self.blocked_pointer_actions,
        )

    def _start_app(self) -> None:
        if self.clock_snapshot()["mode"] == "token":
            from tide.sandbox.app_world import AppWorld

            self.world = AppWorld(self.machine, self.app_time_s)
        self.machine.start_app(
            self.app_command(),
            self.window,
            environment=self.app_environment(),
            timeout_s=self.app_start_timeout_s,
        )

    # ---- the application's clock, for the subclass's hooks -----------------------------------
    def app_unix_s(self) -> float:
        """The date the application sees now, Unix seconds."""
        if self.world is None:
            return time.time()  # noqa: TID251
        return self.machine.app_clock().unix_s

    def app_answers(self) -> AbstractContextManager:
        """Inside, the application can answer a question while its time stands, if the world does."""
        return nullcontext() if self.world is None else self.world.answers()

    def app_running(self) -> AbstractContextManager:
        """Inside, the application runs on at normal speed. For evaluation_snapshot alone, after the
        episode's end."""
        return nullcontext() if self.world is None else self.world.running()

    # ---- the application's clock, as tide moves it -------------------------------------------
    def activate_clock(self) -> dict:
        snapshot = super().activate_clock()
        if self.world is not None:
            self.world.freeze()
            if self.tempo is None:
                # The desktop repeats a held key in real time, also while the world stands: on the
                # token clock the environment sends the repeats (advance_clock).
                self.machine.set_key_repeat(0, 0)
        return snapshot

    def start_frozen_episode(self) -> dict:
        """The scored start in a frozen world, in place of start_episode: an episode a reset holds
        is released with the application running and stands again. ``world_s`` is the world second
        it then stands at, counted from the origin start_episode reports."""
        if not self.capabilities.reset_then_start:
            return {"world_s": self.world.begin(), "start_hold": True}
        with self.world.running():
            started = self.start_episode()
        return {**started, "world_s": self.world.begin(started["clock_origin"])}

    def advance_clock(self, frames: float = 1, key_events=()) -> dict:
        """Let the application run ``frames`` on; ``key_events``, the repeats of a held key, are
        sent at their ``at_frames`` into them."""
        before = self.clock_snapshot()
        for event in key_events:
            self.world.run_to((before["frame"] + event["at_frames"]) / before["fps"])
            self.clock_key_event(event["event_type"], event["key"], event["auto_repeat"])
        self.world.run_to((before["frame"] + frames) / before["fps"])
        after = super().advance_clock(frames)
        self.world.check_step()
        return after

    def holds_clock_key(self, key: str) -> bool:
        return self.machine.can_hold(key)

    def clock_key_event(
        self, event_type: str, key: str, auto_repeat: bool = False, held_modifiers=()
    ) -> None:
        """Token clock: press the chord ``key`` and leave it down, or let it go. A repeat is a
        release and a press, as X sends one. Held modifiers are down on the machine already."""
        from tide.sandbox.actions import GuestEnvironment

        keys = [GuestEnvironment._key_identity(part) for part in key.split("+")]
        if event_type == "keyUp" or auto_repeat:
            self.machine.release_keys(keys[::-1])
        if event_type == "keyDown":
            if not auto_repeat:
                self.machine.focus_window()
            self.machine.press_keys(keys)
