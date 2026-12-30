"""The Linux machine: an Apptainer instance of the sandbox image with an XFCE desktop on Xvfb.

Screenshots and actions go through the guest server inside it (guest.py). Windows, held keys and
the desktop's settings are driven by X tools: xdotool, wmctrl, xprop, xwininfo, xset, xfconf. The
application's own clock is the sandbox's worldclock command (images/worldclock).
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import string
import subprocess
from collections.abc import Mapping, Sequence
from contextlib import AbstractContextManager
from pathlib import Path
from typing import TYPE_CHECKING

from tide.clock import SystemClock
from tide.entity.actions import Action
from tide.sandbox import apptainer, desktop, linux_desktop
from tide.sandbox.apptainer import SANDBOX, Container, ImageSpec, image_path
from tide.sandbox.guest import GuestClient
from tide.sandbox.lane import LANE_PORTS, Lane
from tide.sandbox.machine import AppClock, Equipment, Machine, Screen, WindowMatch
from tide.sandbox.own_network import OwnNetwork
from tide.sandbox.sound import DesktopSound

if TYPE_CHECKING:
    from tide.tasks.folder import Task
    from tide.tasks.grade import Stage

# The PID of the command start_app ran, which leads a session of its own: stop_app ends the session.
PID_FILE = "/tmp/desktop-app.pid"
APP_OUTPUT = "/tmp/desktop-app.out"
# The X server gives each connection its own block of this many ids, so two windows whose ids are in
# one block are one program's, also when it does not set _NET_WM_PID (Tk does not). Xvfb's 29 bits
# of ids less 8 for its 256 connections.
X_CLIENT_IDS = 2**21
# How long a window may take to fill the screen. One of a fixed or a greatest size never does.
MAXIMIZE_S = 2.0
# The exit code of _find_windows when the X server's windows could not be read.
WINDOWS_UNREAD = 70
_CLOCK = SystemClock()

# The corner of the top panel shows the login name of whoever runs tide, and with it every film. 3 is
# the panel's number for a title of one's own.
NAME_NOBODY = (
    "xfconf-query -c xfce4-panel -p /plugins/plugin-14/custom-title -n -t string -s User; "
    "xfconf-query -c xfce4-panel -p /plugins/plugin-14/button-title -n -t uint -s 3"
)

# One xfce4-panel process holds both the top panel and the bottom dock. XFCE's own shortcuts (alt+f2
# run dialog, alt+f9 minimize, ctrl+f1..f4 workspaces, ctrl+alt+t terminal) would let the agent
# leave the app, so every shortcut is cleared (the user and the system-default ones both go) and
# the desktop is pinned to one workspace. The panel still runs for a moment after --quit returns,
# and a window maximized meanwhile leaves its space free.
HIDE_DESKTOP_CHROME = (
    "xfce4-panel --quit; "
    "for i in $(seq 50); do pgrep -x xfce4-panel >/dev/null || break; sleep 0.1; done; "
    "xfconf-query -c xfce4-keyboard-shortcuts -r -R -p /commands; "
    "xfconf-query -c xfce4-keyboard-shortcuts -r -R -p /xfwm4; "
    "xfconf-query -c xfwm4 -n -t int -p /general/workspace_count -s 1; true"
)

# The sandbox desktop's own shortcuts (XFCE's xfce4-keyboard-shortcuts.xml), which leave the
# application or change its window: an application's policy refuses them, and lets the
# application have every other chord.
DESKTOP_ESCAPE_CHORDS = frozenset(
    frozenset(chord.split("+"))
    for chord in (
        "meta",  # Super alone and every Super chord
        # Every Ctrl+Alt chord: terminal, file manager, xkill, logout, lock, show desktop and the
        # workspace moves.
        "ctrl+alt",
        "alt+tab", "alt+space",  # window cycling (Alt+Shift+Tab too), the window menu
        # Application menu, app finders (which run any command), and close, stick, move, resize,
        # minimize, maximize, full-screen and keep-above of the window. Alt+F5 is not bound.
        *(f"alt+f{number}" for number in (1, 2, 3, 4, 6, 7, 8, 9, 10, 11, 12)),
        "alt+insert", "alt+delete",  # add and remove a workspace
        "alt+shift+pageup", "alt+shift+pagedown",  # raise and lower the window
        # Switch workspace: the desktop has four (xfwm4 workspace_count), so Ctrl+F5 and up do
        # nothing there.
        *(f"ctrl+f{number}" for number in (1, 2, 3, 4)),
        "ctrl+escape",  # the desktop menu; Ctrl+Shift+Escape the task manager
        "print", "printscreen",  # the screenshot tool, by the guest's and the DOM's name
    )
)  # fmt: skip


# The guest's (pyautogui's X11) other names for keys DESKTOP_ESCAPE_CHORDS names: the left and
# right modifiers and the Print and page keys, so that "altleft+tab" counts as "alt+tab".
GUEST_KEY_ALIASES = {
    "winleft": "super", "winright": "super",
    "altleft": "alt", "altright": "alt",
    "ctrlleft": "ctrl", "ctrlright": "ctrl",
    "shiftleft": "shift", "shiftright": "shift",
    "prtsc": "print", "prtscr": "print", "prntscrn": "print",
    "pgup": "pageup", "pgdn": "pagedown",
}  # fmt: skip


# X keysyms xdotool presses and releases held keys by.
_XDOTOOL_KEYSYMS = {
    "arrowleft": "Left",
    "arrowright": "Right",
    "arrowup": "Up",
    "arrowdown": "Down",
    "space": "space",
    "enter": "Return",
    "escape": "Escape",
    "tab": "Tab",
    "backspace": "BackSpace",
    "delete": "Delete",
    "insert": "Insert",
    "home": "Home",
    "end": "End",
    "pageup": "Prior",
    "pagedown": "Next",
    "ctrl": "Control_L",
    "shift": "Shift_L",
    "alt": "Alt_L",
    "meta": "Super_L",
    **{f"f{number}": f"F{number}" for number in range(1, 13)},
}


def _xdotool_keysym(identity):
    """Return the X keysym for a normalized key identity, or None when unsupported.

    Only ASCII letters and digits map to themselves: xdotool ignores an unknown keysym such as
    'é' with exit code 0, which would report a hold as applied without pressing anything.
    """
    if identity in _XDOTOOL_KEYSYMS:
        return _XDOTOOL_KEYSYMS[identity]
    if len(identity) == 1 and (identity in string.ascii_lowercase or identity in string.digits):
        return identity
    return None


def _sandbox(lane: Lane) -> Container:
    return Container(f"tide-sandbox-L{lane.number}", lane.folder, f":{99 + lane.number}")


class LinuxMachine(Machine):
    """The lane's sandbox instance, started from ``image``."""

    escape_chords = DESKTOP_ESCAPE_CHORDS
    key_aliases = GUEST_KEY_ALIASES
    holdable_keys = (
        "letters, digits, the arrow keys, space, enter, escape, tab, backspace, delete, insert, "
        "home, end, pageup, pagedown, ctrl, shift, alt, meta and f1 to f12"
    )

    def __init__(
        self, image: ImageSpec = SANDBOX, *, lives_s: int | None = None, own_network: bool = False
    ):
        """With ``lives_s`` it ends by itself that long after its start, also when tide is gone. With
        ``own_network`` it does not share this computer's (own_network.py)."""
        self._image, self._lives_s, self._own_network = image, lives_s, own_network
        self.network: OwnNetwork | None = None  # its own, from the start on
        self._own_clock = False  # whether new_app_clock made the application one
        self._sound: DesktopSound | None = None  # once somebody listens

    # ---- before an episode, on the host tide runs on ---------------------------------------
    def prepare(self) -> None:
        apptainer.build_image(self._image)

    def problems(self) -> list[str]:
        problems = []
        if not shutil.which("apptainer"):
            problems.append("Apptainer is missing; install it or load your cluster module")
        path = image_path(self._image)
        if not path.is_file() or not os.access(path, os.R_OK):
            problems.append(f"Missing/unreadable {self._image.name} image: {path}")
        return problems

    def identity(self) -> dict:
        return {}  # container_runtime (apptainer.py runtime_identity) has the image's hash

    def equipment(self) -> Equipment:
        has = linux_desktop.applications(image_path(self._image))
        return Equipment("the Linux sandbox", "linux", has)

    # ---- start over ------------------------------------------------------------------------
    def start(self, lane: Lane) -> None:
        guest, vnc, novnc = (
            lane.port(LANE_PORTS[name]) for name in ("GUEST_AGENT_PORT", "VNC_PORT", "NOVNC_PORT")
        )
        self._screen = Screen(vnc_port=vnc, novnc_port=novnc)
        self._guest = GuestClient(host="localhost", port=guest)
        self._sandbox = _sandbox(lane)
        self._sandbox.start(
            image_path(self._image),
            sandbox=True,
            gpu=apptainer.sandbox_needs_gpu(),
            environment={
                "GUEST_AGENT_PORT": str(guest),
                "VNC_PORT": str(vnc),
                "NOVNC_PORT": str(novnc),
                "DISPLAY": self._sandbox.display,
            },
            lives_s=self._lives_s,
            options=OwnNetwork.OPTIONS if self._own_network else (),
        )
        if self._own_network:
            chrome = lane.port(LANE_PORTS["CHROME_PORT"])
            self.network = OwnNetwork(self._sandbox.pid, (guest, vnc, novnc, chrome))
        if not self._guest.wait_until_ready(max_wait=60):
            raise RuntimeError("guest not ready")
        self._shell(NAME_NOBODY)
        desktop.keep_awake(self._sandbox)

    def stop(self, lane: Lane) -> None:
        _sandbox(lane).stop()
        if self._sound is not None:
            self._sound.close()
        if self.network is not None:
            self.network.wait()  # it listens at ports of the lane

    # ---- the screen, for people and the recording ------------------------------------------
    def screen(self) -> Screen:
        # x11vnc otherwise turns the desktop's key repeat off while a browser is connected to it.
        self.run(["x11vnc", "-R", "repeat"])
        return self._screen

    def start_recording(self, run_dir: Path) -> bool:
        return desktop.start_recording(self._sandbox, run_dir)

    def stop_recording(self, run_dir: Path, frames_dir: Path, fps: float) -> None:
        desktop.stop_recording(self._sandbox, run_dir, frames_dir, fps, sound=self._sound)

    def open_page(self, url: str, debug_port: int) -> None:
        desktop.open_page(self._sandbox, url, debug_port)

    # ---- files and commands ----------------------------------------------------------------
    def run(
        self, command: Sequence[str], *, timeout: float = 120, input: str | None = None
    ) -> subprocess.CompletedProcess[str]:
        return self._sandbox.run(command, timeout=timeout, input=input)

    def command(self, args: Sequence[str]) -> list[str]:
        """What to run on this computer so that ``args`` run in it."""
        return self._sandbox.command(args)

    def run_bytes(
        self, command: Sequence[str], *, timeout: float = 60, input: bytes | None = None
    ) -> subprocess.CompletedProcess[bytes]:
        """``run`` for what is no text."""
        return subprocess.run(
            self.command(command),
            capture_output=True,
            timeout=timeout,
            input=b"" if input is None else input,
            check=False,
        )

    def put(self, source: Path, destination: str) -> None:
        self._sandbox.put(source, destination)

    def read_file(self, path: str) -> bytes:
        read = self.run_bytes(["cat", "--", path])
        if read.returncode:
            detail = read.stderr.decode(errors="replace").strip()
            # A task may score a file that is not there; an instance that is gone is no such answer.
            missing = "No such file or directory" in detail
            raise (FileNotFoundError if missing else RuntimeError)(f"{path}: {detail}")
        return read.stdout

    def sound_problem(self) -> str | None:
        return None

    def listen(self) -> DesktopSound:
        self._sound = DesktopSound(self._sandbox)
        return self._sound

    # ---- the task's application ------------------------------------------------------------
    def application_problem(self) -> str | None:
        return None

    def hide_desktop(self) -> None:
        self._shell(HIDE_DESKTOP_CHROME)

    def start_app(
        self,
        command: Sequence[str],
        window: WindowMatch,
        *,
        environment: Mapping[str, str],
        timeout_s: float,
    ) -> None:
        self._window = window
        gpu = {}
        if apptainer.graphics_mode() == "gpu":
            gpu = apptainer.gpu_app_environment(apptainer.gpu_backend())
        env = [f"{key}={shlex.quote(value)}" for key, value in {**gpu, **environment}.items()]
        # In a session of its own, for stop_app, and because Linux lets the stopped processes of a
        # group run on when the last process outside that has a child in it dies: the runner, when
        # it is killed.
        on_its_clock = "worldclock run -- " if self._own_clock else ""
        # nohup, env, setsid and worldclock exec the app, so $! is the command's own PID.
        self._shell(
            f"nohup env {' '.join(env)} setsid {on_its_clock}{shlex.join(command)} "
            f">{APP_OUTPUT} 2>&1 </dev/null & "
            f"echo $! >{PID_FILE}"
        )
        wid = self._wait_for(lambda: self._windows("echo $main"), timeout_s)
        if not wid:
            raise RuntimeError(
                f"{window}: no window in {timeout_s} s; see {APP_OUTPUT} in the sandbox"
            )
        self._shell(f"wmctrl -i -r {wid} -b add,maximized_vert,maximized_horz", timeout=10)
        self._wait_for(
            lambda: (
                "MAXIMIZED_HORZ" in self._shell(f"xprop -id {wid} _NET_WM_STATE", timeout=10).stdout
            ),
            MAXIMIZE_S,
        )
        self._shell(f"xdotool windowactivate --sync {wid}", timeout=10)

    def stop_app(self) -> None:
        if self._own_clock:
            self.run_app(1.0)  # a frozen application cannot close
        # Ask everything the command started to close first (it may save state), then end it.
        self._shell(
            f"session=$(cat {PID_FILE}); "
            "for signal in TERM KILL; do pkill -$signal -s $session; "
            "for i in $(seq 50); do pgrep -s $session >/dev/null || exit 0; sleep 0.1; done; done"
        )

    # ---- the application on a clock of its own ---------------------------------------------
    def clock_problem(self) -> str | None:
        return None

    def new_app_clock(self) -> None:
        self._worldclock("worldclock init 1")
        self._own_clock = True

    def run_app(self, rate: float, until_s: float | None = None) -> AppClock:
        until = "" if until_s is None else f" --until {until_s:.6f}"
        return self._worldclock(f"worldclock rate {rate:.9g} && worldclock thaw{until}")

    def wait_app(self, timeout: float) -> AppClock:
        return self._worldclock("worldclock wait", timeout)

    def freeze_app(self) -> AppClock:
        return self._worldclock("worldclock freeze")

    def app_clock(self) -> AppClock:
        return self._worldclock("true")

    def _worldclock(self, command: str, timeout: float = 10) -> AppClock:
        """What the application's clock shows after ``command``."""
        result = self._guest.execute_command(f"{command} && worldclock status", timeout=timeout)
        if result["returncode"] != 0:
            raise RuntimeError(f"{command} failed: {result['stderr'].strip()[:500]}")
        status = json.loads(result["stdout"])
        unclocked, real_timers = (
            tuple(f"{process['name']} (pid {process['pid']})" for process in status[which])
            for which in ("unclocked", "real_timers")
        )
        return AppClock(
            world_s=status["world_s"],
            unix_s=status["unix_s_at_0"] + status["world_s"],
            read_at=status["real_monotonic_s"],  # the sandbox shares the host's kernel
            unclocked=unclocked,
            real_timers=real_timers,
        )

    # ---- a task given by its folder --------------------------------------------------------
    def stage(self, task: Task, *, seed: int) -> AbstractContextManager[Stage]:
        return linux_desktop.set_stage(task, self, seed=seed)

    def chrome_port(self) -> int:
        return linux_desktop.chrome_port()

    # ---- an agent that plays through tide: look ---------------------------------------------
    def agent_problem(self) -> str | None:
        return None

    def screenshot(self) -> tuple[bytes, float]:
        return self._guest.screenshot()

    def window_rects(self) -> tuple[tuple[int, int, int, int], ...]:
        # The main window, then the others above it (the root window lists them from the bottom up):
        # where one lies under it, a click lands on the main window, its title bar too.
        listed = self._windows(
            '[ "$main" ] && xwininfo -id $main && '
            "printf '%d\\n' $(xprop -root _NET_CLIENT_LIST_STACKING | grep -o '0x[0-9a-f]*') | "
            "sed \"0,/^$main\\$/d\" | grep -Fxf <(printf '%s\\n' $others) | "
            "while read -r id; do xwininfo -id $id; done"
        )
        rects = []
        for window in listed.split("xwininfo: Window id:")[1:]:
            info = dict(line.strip().split(": ", 1) for line in window.splitlines() if ": " in line)
            # A window that closed since it was listed has none.
            if info.get("Map State") == "IsViewable":
                # xdotool getwindowgeometry adds the title bar to Y twice under xfwm4; xwininfo's
                # absolute position is the client area's true place on the screen.
                names = ("Absolute upper-left X", "Absolute upper-left Y", "Width", "Height")
                rects.append(tuple(int(info[name]) for name in names))
            elif not rects:
                break  # the main window, listed first, is minimized
        return tuple(rects)

    # ---- act -------------------------------------------------------------------------------
    def execute_action(self, action: Action) -> dict:
        return self._guest.execute_action(action)

    def can_hold(self, key: str) -> bool:
        return _xdotool_keysym(key) is not None

    def press_keys(self, keys: Sequence[str]) -> None:
        self._guest_command(["xdotool", "keydown", "--", *map(_xdotool_keysym, keys)])

    def release_keys(self, keys: Sequence[str]) -> None:
        self._guest_command(["xdotool", "keyup", "--", *map(_xdotool_keysym, keys)])

    def set_key_repeat(self, delay_ms: int, rate_hz: int) -> None:
        repeat = ["rate", str(delay_ms), str(rate_hz)] if rate_hz else ["off"]
        self._guest_command(["xset", "r", *repeat])

    def focus_window(self) -> bool:
        # A minimized main window comes back whichever window has the focus: without it pointer
        # actions are refused (window_rects). wmctrl -a also brings a minimized window back;
        # xdotool windowactivate does not.
        done = self._windows(
            '[ "$main" ] || exit; '
            "if ! xprop -id $main _NET_WM_STATE | grep -q _NET_WM_STATE_HIDDEN && "
            "printf '%s\\n' $main $others | grep -Fxq \"$(xdotool getactivewindow)\"; "
            "then exit; fi; "
            "wmctrl -i -a $main; echo activated; "
            # The window manager gives the focus after wmctrl returned: wait, as the key input that
            # asked for it follows at once.
            "for i in $(seq 20); do "
            '[ "$(xdotool getactivewindow)" = $main ] && break; sleep 0.05; done'
        )
        return bool(done)

    # ---- the commands ----------------------------------------------------------------------
    def _shell(self, script: str, timeout: float = 120) -> subprocess.CompletedProcess[str]:
        return self.run(["bash", "-c", script], timeout=timeout)

    def _guest_command(self, argv: list[str]) -> None:
        """Run a key command through the guest server, whose requests keep to the action's budget
        (guest.py, budget.py)."""
        result = self._guest.execute_command(shlex.join(argv), timeout=10)
        if result["returncode"] != 0:
            raise RuntimeError(f"{argv[0]} {argv[1]} failed: {result['stderr'].strip()[:200]}")

    def _windows(self, script: str) -> str:
        """What ``script`` prints after _find_windows; RuntimeError when the windows could not be
        read, which is no answer to where the application's are. It runs through the guest server,
        as it runs before every key and pointer action: apptainer exec alone takes 50 ms, the
        server 4."""
        command = shlex.join(["bash", "-c", f"{self._find_windows()} {script}"])
        result = self._guest.execute_command(command, timeout=10)
        # -1: the guest server gave the command up.
        if result["returncode"] in (WINDOWS_UNREAD, -1):
            raise RuntimeError(f"could not read the windows: {result['stderr'].strip()[:500]}")
        return result["stdout"].strip()

    def _find_windows(self) -> str:
        """The bash commands that set ``main`` to the app's main window, empty when there is none,
        and ``others`` to the other windows of the same process, as decimal ids. Minimized windows
        are among them; menus and other windows the window manager does not manage are not. They
        exit with WINDOWS_UNREAD when the X server does not answer."""
        # xdotool takes one pattern a search: the managed windows that every search finds. The
        # window manager puts them two deep in the tree of all windows.
        matching = "".join(
            f" | grep -Fxf <(ask xdotool search --maxdepth 2 {option} {shlex.quote(pattern)})"
            for option, pattern in (
                ("--class", self._window.program),
                ("--name", self._window.title),
            )
            if pattern
        )
        return (
            # Both tools fail when a window, of whichever program, closes while they read it: they
            # are asked again. xdotool fails without a word when it finds none.
            f"trap 'exit {WINDOWS_UNREAD}' TERM; "
            "ask() { for i in {1..20}; do "
            'if answer=$("$@" 2>&1); then echo "$answer"; return; fi; [ "$answer" ] || return; '
            'done; echo "$answer" >&2; kill $$; }; '
            "windows=$(ask wmctrl -lp | "
            "while read -r id _ pid _; do printf '%d %d\\n' $id $pid; done); "
            f"main=$(cut -d' ' -f1 <<<\"$windows\"{matching} | head -1); "
            'others=$(awk -v main="$main" \'{pid[$1] = $2} END {for (id in pid) if (id != main && '
            f"(int(id / {X_CLIENT_IDS}) == int(main / {X_CLIENT_IDS}) || "
            'pid[id] > 0 && pid[id] == pid[main])) print id}\' <<<"$windows");'
        )

    def _wait_for(self, probe, timeout_s: float):
        """What ``probe`` returns once that is something; None when nothing came in time."""
        deadline = _CLOCK.monotonic() + timeout_s
        while _CLOCK.monotonic() < deadline:
            value = probe()
            if value:
                return value
            _CLOCK.sleep(0.1)
        return None
