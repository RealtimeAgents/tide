"""The computer an episode runs on, as tide and its tasks use it, whatever its operating system.

What a machine does comes in groups. Every machine has the first, which any player needs, an
agent, a person or a program that acts by itself: to start over, to show and film the screen, to
open a page, to run commands and to copy files. Three more are for a task given by its folder,
whose desktop it sets up; for an agent that plays through tide, which looks and acts by them; and
for a task that is played in an application of its own. A machine without one of the last two says
so in words (agent_problem, application_problem), and has none of that group's methods.

Each operating system has one class; everything outside that class is the same for all. Linux is
linux_machine.py, with linux_vm.py for a task that brings a disk of its own, and macOS
direct/mac_machine.py; places.py names those that a task folder is played on. A machine may also run the
application on a clock of its own, which the token clock, the pause clock and a world tempo need
(app_world.py). One that cannot says why (clock_problem).

Positions are pixels of the screenshot. Keys are named as GuestEnvironment._key_identity names them
("ctrl", "a", "arrowleft"); "meta" is the Super, Windows or Command key.
"""

from __future__ import annotations

import platform
import re
import subprocess
from abc import ABC, abstractmethod
from collections.abc import Mapping, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar, NamedTuple

from tide.entity.actions import Action
from tide.sandbox.lane import Lane
from tide.sandbox.watch import Load, here

if TYPE_CHECKING:
    from tide.sandbox.sound import DesktopSound
    from tide.tasks.folder import Task
    from tide.tasks.grade import Stage


@dataclass(frozen=True)
class WindowMatch:
    """Which window is the application's main one: the first that matches every pattern given.
    Both are regular expressions, searched for in the name; "" matches any window."""

    title: str = ""
    # The program the window belongs to: the X window class on Linux, the process name on Windows,
    # the application's name on macOS.
    program: str = ""


@dataclass(frozen=True)
class AppClock:
    """What the application's own clock showed when the machine read it."""

    world_s: float  # seconds since new_app_clock made it
    unix_s: float  # the date the application saw
    read_at: float  # when it was read, on the monotonic clock of the host tide runs on
    # The application's processes that do not follow the clock, as the machine names them, and those
    # that do but have set a timer of the operating system's own, which comes in real time.
    unclocked: tuple[str, ...] = ()
    real_timers: tuple[str, ...] = ()


@dataclass(frozen=True)
class Equipment:
    """What a machine has for a task folder, as it says before anything starts (tasks/folder.py
    problems)."""

    name: str  # as a sentence calls it
    system: str  # linux, macos or windows
    applications: frozenset[str] = frozenset()  # by the names desktop.yaml gives them
    computer: str | None = None  # the image it is made from, where the task names one


class Screen(NamedTuple):
    """Where this computer shows a machine's screen to a person, on ports of 127.0.0.1."""

    vnc_port: int  # a VNC server without a password, which takes the mouse and the keys too
    novnc_port: int  # a web server with noVNC's files


def this_computer() -> str:
    """The processor of the computer that tide runs on."""
    told = Path("/proc/cpuinfo").read_text()
    named = re.search(r"^model name\s*: (.+)$", told, re.MULTILINE)
    return named[1] if named else platform.machine()


class Machine(ABC):
    """One lane's computer, with at most one application of the task's open on it."""

    # ==== what every player needs ===========================================================
    # ---- before an episode, on the host tide runs on ---------------------------------------
    @abstractmethod
    def prepare(self) -> None:
        """Build or fetch the image start needs, unless it is there and current."""

    @abstractmethod
    def problems(self) -> list[str]:
        """What on this host keeps start from working, each a line for whoever runs tide; empty
        when nothing does. It only looks: it builds and starts nothing."""

    @abstractmethod
    def identity(self) -> dict:
        """What the machine is made from, by content and not by path or date, for the run's settings
        and their fingerprint; {} when the settings' container images say it already."""

    def equipment(self) -> Equipment:
        """What it has for a task folder. It only looks. ValueError when it cannot be told, as where the
        machine is on a computer that is not reached."""
        return Equipment(type(self).__name__, "unknown")

    def computer(self) -> str:
        """The processor of the computer it runs on, such as Apple M1 Pro."""
        return this_computer()

    # ---- start over ------------------------------------------------------------------------
    @abstractmethod
    def start(self, lane: Lane) -> None:
        """Start the machine from its image on ``lane``, with nothing left of an earlier episode,
        and return once it can be used. Every method below needs it started."""

    @abstractmethod
    def stop(self, lane: Lane) -> None:
        """Stop the machine that runs on ``lane`` and discard what the episode changed on it. The
        last cleanup calls it on an object that started none: it finds the machine by the lane,
        and does nothing when none runs."""

    def load(self) -> Load:
        """How it fares from now on, and whatever it runs on."""
        return Load(here())

    # ---- the screen, for people and the recording ------------------------------------------
    @abstractmethod
    def screen(self) -> Screen:
        """The screen for a person to watch and to play on."""

    @abstractmethod
    def start_recording(self, run_dir: Path) -> bool:
        """Start recording the screen; False when it could not start, which fails no episode."""

    @abstractmethod
    def stop_recording(self, run_dir: Path, frames_dir: Path, fps: float) -> None:
        """End the recording and leave it in ``run_dir`` as video.mp4, with the host's clock time
        of its first frame in recording-timing.json; without a recording, make video.mp4 from the
        frames in ``frames_dir`` at ``fps``."""

    @abstractmethod
    def open_page(self, url: str, debug_port: int) -> None:
        """Show a page in Chrome, whose debugger listens on ``debug_port`` of 127.0.0.1, and return
        once it is there."""

    # ---- files and commands ----------------------------------------------------------------
    @abstractmethod
    def run(
        self, command: Sequence[str], *, timeout: float = 120, input: str | None = None
    ) -> subprocess.CompletedProcess[str]:
        """Run ``command`` on the machine, not through a shell, and return its output."""

    @abstractmethod
    def put(self, source: Path, destination: str) -> None:
        """Copy a host file, or a directory's content, to ``destination`` on the machine."""

    @abstractmethod
    def read_file(self, path: str) -> bytes:
        """The content of a file on the machine; FileNotFoundError when there is none."""

    # ==== for a task given by its folder (tasks/folder.py) ==================================
    # Whether the image that the task's server runs in, if it has one, runs on this computer beside the
    # machine. Where not, prepare() makes it where it runs, and an episode uses no container of this computer.
    serves_here: ClassVar[bool] = True

    def stage(self, task: Task, *, seed: int) -> AbstractContextManager[Stage]:
        """The desktop of ``task`` for one episode, with its server, which gets ``seed``, and what its
        grade asks of both."""
        raise NotImplementedError

    def chrome_port(self) -> int | None:
        """The port of this computer at which the Chrome of a task that is a page and nothing else can be
        read for an agent, known before the start: the task is then played as every web task is, with
        nothing but the page to use. None: as any other desktop, the whole of it, by its picture."""
        return None

    # ==== for an agent that plays through tide ==============================================
    # Chords that leave the application or change its window, which a desktop task's policy refuses
    # (action_policy.py desktop_policy), and this system's other names for keys, each with the
    # usual one.
    escape_chords: ClassVar[frozenset[frozenset[str]]]
    key_aliases: ClassVar[Mapping[str, str]]
    # The keys can_hold takes, in words, for the agent whose key_down is refused.
    holdable_keys: ClassVar[str]

    def agent_problem(self) -> str | None:
        """Why no agent can look and act on this machine through tide, a line for whoever runs tide;
        None when it can, and what is in this group then works. It only looks."""
        return f"{type(self).__name__} gives tide no screenshots and takes no input from it"

    def sound_problem(self) -> str | None:
        """Why tide cannot hear what this machine plays, a line for whoever runs tide; None when it
        can, and listen then works. It only looks."""
        return f"{type(self).__name__} gives tide no sound"

    def listen(self) -> DesktopSound:
        """Hear what is played from now on. The film gets it, too. Before the first program starts."""
        raise NotImplementedError

    def screenshot(self) -> tuple[bytes, float]:
        """The whole screen as a JPEG of quality 95 at full colour resolution (4:4:4), which goes to
        the agent and into the run's frames as it is, and when it was read, Unix seconds on the
        clock of the host tide runs on."""
        raise NotImplementedError

    def window_rects(self) -> tuple[tuple[int, int, int, int], ...]:
        """The parts of the screen that are the application's, each (x, y, width, height): its
        windows, dialogs included, without what closes or minimizes the main one, and its menus
        where the system shows them outside the windows. Empty while the main window is minimized
        or gone."""
        raise NotImplementedError

    def execute_action(self, action: Action) -> dict:
        """Carry out one action and return the guest's reply; GuestRefused when it is not valid."""
        raise NotImplementedError

    def can_hold(self, key: str) -> bool:
        """Whether press_keys can press ``key``."""
        raise NotImplementedError

    def press_keys(self, keys: Sequence[str]) -> None:
        """Press ``keys`` in order and leave them down. This, release_keys and set_key_repeat
        raise when the machine did not do it, and keep to the operation's time (budget.py)."""
        raise NotImplementedError

    def release_keys(self, keys: Sequence[str]) -> None:
        """Release ``keys`` in the order given; one that is up already stays up. Also called from
        the thread that ends timed holds."""
        raise NotImplementedError

    def set_key_repeat(self, delay_ms: int, rate_hz: int) -> None:
        """Set how a key held down repeats, in real time; a rate of 0 turns repeating off."""
        raise NotImplementedError

    def focus_window(self) -> bool:
        """Give the application the focus, bringing its main window to the front, also from
        minimized; True when it had to. While any window of the application has the focus, such as
        a dialog, it is left there."""
        raise NotImplementedError

    # ==== for a task played in an application of its own ====================================
    def application_problem(self) -> str | None:
        """Why this machine cannot run a task's application, a line for whoever runs tide; None when
        it can, and hide_desktop, start_app and stop_app then work. It only looks."""
        return f"{type(self).__name__} cannot start a task's application"

    def hide_desktop(self) -> None:
        """Take away what the desktop shows beside the application and its own shortcuts."""
        raise NotImplementedError

    def start_app(
        self,
        command: Sequence[str],
        window: WindowMatch,
        *,
        environment: Mapping[str, str],
        timeout_s: float,
    ) -> None:
        """Start the application and return once its main window has the focus and fills the screen,
        as far as the system and the window allow; RuntimeError when that takes longer than
        ``timeout_s``."""
        raise NotImplementedError

    def stop_app(self) -> None:
        """Ask the application start_app started to close, and end it if it does not."""
        raise NotImplementedError

    # ==== for an application on a clock of its own ==========================================
    # Only the application is on it: the desktop, the input, the screenshots and the recording go
    # on in real time. Input sent to a frozen application reaches it, in order, once it runs.
    def clock_problem(self) -> str | None:
        """Why this machine cannot run an application on a clock of its own, a line for whoever
        runs tide; None when it can, and the methods below then work. It only looks."""
        return f"{type(self).__name__} cannot run an application on a clock of its own"

    def new_app_clock(self) -> None:
        """Make the clock the next start_app starts the application on, running at rate 1. An
        earlier one ends, with everything still on it, frozen or not."""
        raise NotImplementedError

    def run_app(self, rate: float, until_s: float | None = None) -> AppClock:
        """Let the application run on, ``rate`` seconds of its clock to a real one, and return at
        once. With ``until_s`` the machine itself freezes it when its clock shows that; one that
        shows it already stays frozen. At rate 0 it runs while its time stands."""
        raise NotImplementedError

    def wait_app(self, timeout: float) -> AppClock:
        """Return once run_app's ``until_s`` is reached and the application stands; RuntimeError
        when that takes longer than ``timeout`` real seconds."""
        raise NotImplementedError

    def freeze_app(self) -> AppClock:
        """Freeze the application with everything it started, and return once it all stands. A
        frozen one stays as it is."""
        raise NotImplementedError

    def app_clock(self) -> AppClock:
        """What the application's clock shows now."""
        raise NotImplementedError
