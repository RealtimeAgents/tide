"""Runs in the sandbox, for linux_desktop.py, which gives it as python3's input:

    python3 - applications       the names of the applications the menu shows
    python3 - start RUNNING      start one that shows no window
    python3 - open WINDOW...     open them one after the other, so that the last is in front; their ids
    python3 - windows            the windows there are, the front one first (System in tasks/stage.py)

RUNNING and WINDOW are those of a desktop.yaml (tasks/desktop.py), as JSON. It prints JSON.
"""

import json
import os
import shlex
import shutil
import subprocess
import sys
import time
from configparser import ConfigParser
from pathlib import Path

from Xlib import X, error
from Xlib.display import Display

MENU = (Path.home() / ".local/share/applications", Path("/usr/share/applications"))
SHOWN = ("NORMAL", "DIALOG", "UTILITY")  # the panels, the desktop and notifications are other types
ON_ALL_DESKTOPS = 0xFFFFFFFF


def applications():
    """The menu's entries by the name each has there: its file's name and its command."""
    found = {}
    for file in (file for place in MENU for file in sorted(place.glob("*.desktop"))):
        entry = ConfigParser(interpolation=None, strict=False)
        entry.read(file, "utf-8")
        entry = entry["Desktop Entry"]
        if entry.get("NoDisplay") != "true" and "Exec" in entry:
            # %U and the like stand for the documents it is given.
            command = [word for word in shlex.split(entry["Exec"]) if not word.startswith("%")]
            found.setdefault(entry["Name"], (file.stem, command))
    if shutil.which("google-chrome-stable"):  # also where it is Chromium, on arm64
        found.setdefault("Google Chrome", ("google-chrome", ["google-chrome-stable"]))
    return found


def start(one):
    menu = applications()
    if one["app"] not in menu:
        sys.exit(f"There is no application {one['app']}")
    command = [*menu[one["app"]][1], *one["arguments"]]
    if one.get("open"):
        command.append(one["open"])
    subprocess.Popen(
        command,
        cwd=Path.home(),
        env=os.environ | one.get("environment", {}),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def wait_for(what, seconds, found, hint=""):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            if value := found():
                return value
        except (error.XError, TypeError):
            pass  # some applications show a first window and replace it at once
        time.sleep(0.1)
    sys.exit(f"No {what} after {seconds} s{hint}")


class Screen:
    def __init__(self):
        self.display = Display()
        self.root = self.display.screen().root
        self.names = {file.rpartition(".")[2]: name for name, (file, _) in applications().items()}

    def read(self, window, name):
        """What a property of the window holds; nothing when it has none of that name."""
        found = window.get_full_property(self.display.get_atom(name), X.AnyPropertyType)
        return [] if found is None else found.value

    def atoms(self, window, name):
        return [self.display.get_atom_name(atom) for atom in self.read(window, name)]

    def window(self, number):
        return self.display.create_resource_object("window", number)

    def frame(self, window):
        """What is around the window on the left, the right, the top and the bottom: the frame the window
        manager drew, or, less than nothing, the unseen edge of one that draws its own, as Chrome does."""
        outside = self.read(window, "_NET_FRAME_EXTENTS") or [0] * 4
        inside = self.read(window, "_GTK_FRAME_EXTENTS") or [0] * 4
        return [out - in_ for out, in_ in zip(outside, inside)]

    def windows(self):
        found = []
        for number in reversed(self.read(self.root, "_NET_CLIENT_LIST_STACKING")):
            try:
                found += self.described(number)
            except error.XError:
                pass  # closed since it was listed
        return found

    def described(self, number):
        """The window as the only one in a list, or none when it is no application's."""
        window = self.window(number)
        kinds = [kind.rpartition("_")[2] for kind in self.atoms(window, "_NET_WM_WINDOW_TYPE")]
        if kinds and not set(kinds) & set(SHOWN):
            return []
        size, place = window.get_geometry(), window.translate_coords(self.root, 0, 0)
        left, right, top, bottom = self.frame(window)
        (pid,) = self.read(window, "_NET_WM_PID") or [0]
        (desktop,) = self.read(window, "_NET_WM_DESKTOP") or [ON_ALL_DESKTOPS]
        here = desktop in (ON_ALL_DESKTOPS, *self.read(self.root, "_NET_CURRENT_DESKTOP"))
        kind = (window.get_wm_class() or ("", ""))[1]
        try:
            program = os.readlink(f"/proc/{pid}/exe")
        except OSError:
            program = ""
        title = self.read(window, "_NET_WM_NAME") or window.get_wm_name() or ""
        return [{
            "id": number,
            "pid": pid,
            "app": self.names.get(kind.lower(), kind),
            "program": program,
            "title": title.decode(errors="replace") if isinstance(title, bytes) else title,
            "visible": here and "_NET_WM_STATE_HIDDEN" not in self.atoms(window, "_NET_WM_STATE"),
            "at": [
                -place.x - left, -place.y - top, size.width + left + right, size.height + top + bottom
            ],
        }]  # fmt: skip

    def show(self, wanted):
        """Open one window as it is written, and return its id."""
        app, at = wanted["app"], wanted["at"]
        there = self.windows()
        before = {one["id"] for one in there}

        def fresh():
            return next((one for one in self.windows() if one["id"] not in before), None)

        start(wanted)
        same = any(one["app"] == app for one in there)
        taken = ": the one it has already may have taken the document" if same else ""
        wait_for(f"window of {app}", 30, fresh, taken)
        if wanted["title"]:
            wait_for(
                f"window {wanted['title']} of {app}",
                30,
                lambda: (one := fresh()) and wanted["title"] in one["title"],
            )

        def filled():
            """All there is below the panel, as the button of the window does it."""
            window = self.window(fresh()["id"])
            fill = ["wmctrl", "-i", "-r", str(window.id), "-b", "add,maximized_vert,maximized_horz"]
            subprocess.run(fill, check=True)
            return "_NET_WM_STATE_MAXIMIZED_VERT" in self.atoms(window, "_NET_WM_STATE")

        def placed():
            window = self.window(fresh()["id"])
            left, right, top, bottom = self.frame(window)
            # Its place is that of the window manager's frame, where it has one.
            window.configure(
                x=at[0] + min(left, 0),
                y=at[1] + min(top, 0),
                width=at[2] - left - right,
                height=at[3] - top - bottom,
            )
            self.display.sync()
            return all(abs(a - b) <= 2 for a, b in zip(fresh()["at"], at))

        if at:
            whole = at == list(self.read(self.root, "_NET_WORKAREA")[:4])
            # What does not take its place may be a message that there is no such document.
            asked = f": is there a {wanted['open']}?" if wanted["open"] else ""
            wait_for(f"place for {app}", 10, filled if whole else placed, asked)
        number = wait_for(f"window of {app}", 30, fresh)["id"]
        if wanted["minimised"]:
            subprocess.run(["xdotool", "windowminimize", str(number)], check=True)
            wait_for(f"{app} in the panel", 10, lambda: number not in self.visible())
        return number

    def visible(self):
        return [one["id"] for one in self.windows() if one["visible"]]

    def to_front(self, number):
        def in_front():
            subprocess.run(["xdotool", "windowactivate", str(number)], check=True)
            return self.visible()[0] == number

        wait_for(f"window {number} in front", 10, in_front)

    def open(self, wanted):
        opened = [self.show(one) for one in wanted]
        # An application that was still starting comes forward later: the order is made once all are there.
        for number, one in zip(opened, wanted):
            if not one["minimised"]:
                self.to_front(number)
        return opened


what, about = sys.argv[1], [json.loads(one) for one in sys.argv[2:]]
if what == "applications":
    answer = sorted(applications())
elif what == "start":
    answer = start(*about)
elif what == "open":
    answer = Screen().open(about)
else:
    answer = Screen().windows()
print(json.dumps(answer))
