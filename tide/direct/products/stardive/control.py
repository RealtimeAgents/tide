"""control.py ready | task: wait until StarDive takes tasks, or give it the task and wait for its end.

The task goes into the text field of its floating bar, through the accessibility interface: no mouse,
no clipboard, and the application in front stays there. The socket of its MCP server takes tasks as
well, but not as the user's own: it then asks before it closes a window, which it does not for a typed
one, and leaves out its shortcut to a button the user names. Here the socket only tells how the typed
one goes (src/freefall/server)."""

import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import ApplicationServices as ax
from AppKit import NSRunningApplication

SOCKET = Path("~/.stardive/control-8765.sock").expanduser()
READINESS = Path("~/Library/Application Support/StarDive/readiness.json").expanduser()
NOTHING_SAID = 75  # by which tide knows that the sentence did not arrive, and nothing is said of the product


def call(op, **arguments):
    with socket.socket(socket.AF_UNIX) as connection:
        connection.settimeout(10)
        connection.connect(str(SOCKET))
        connection.sendall((json.dumps({"op": op, **arguments}) + "\n").encode())
        reply = json.loads(connection.makefile().readline())
    if "value" not in reply:
        raise OSError(reply)
    return reply["value"]


def attribute(element, name):
    return ax.AXUIElementCopyAttributeValue(element, name, None)[1]


def find(name, *values):
    """The element of the floating bar whose attribute ``name`` is one of ``values``."""

    def search(elements):
        for element in elements or ():
            if attribute(element, name) in values:
                return element
            if found := search(attribute(element, "AXChildren")):
                return found
        return None

    app = NSRunningApplication.runningApplicationsWithBundleIdentifier_("com.starixs.StarDive")[0]
    windows = attribute(ax.AXUIElementCreateApplication(app.processIdentifier()), "AXWindows")
    return search([bar for bar in windows or () if attribute(bar, "AXTitle") == "StarDive"])


def press(button):
    ax.AXUIElementPerformAction(button, "AXPress")


def wait_for(condition, seconds):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if value := condition():
            return value
        time.sleep(0.5)
    return None


def text_field():
    """The field, which the bar shows once its keyboard button is pressed. Opening the application
    again, as with a click in the Dock, shows the bar and leaves the other one in front."""
    if field := find("AXRole", "AXTextField", "AXTextArea"):
        return field
    if keyboard := find("AXDescription", "Type instead"):
        press(keyboard)
    else:
        subprocess.run(["open", "-g", "-a", "/Applications/StarDive.app"], check=True)
    return None


def ready():
    problem = None
    for _ in range(120):
        try:
            # It answers this once it is connected and has taken a picture of the screen.
            print("ready in", call("observe")["mode"], "mode")
            return 0
        except (OSError, ValueError) as error:
            problem = error
        time.sleep(0.5)
    print("StarDive takes no tasks:", problem)
    if READINESS.exists():
        print(READINESS.read_text())
    return 1


def task():
    before = {task["task_id"] for task in call("tasks")}
    field = wait_for(text_field, 30)
    if field is None:
        print("StarDive does not show its text field")
        return NOTHING_SAID
    ax.AXUIElementSetAttributeValue(field, "AXFocused", True)
    # Inserted, as typing does it: a new AXValue would be shown and never reach the application.
    ax.AXUIElementSetAttributeValue(field, "AXSelectedText", os.environ["TIDE_INSTRUCTION"])
    if not (button := wait_for(lambda: find("AXDescription", "Send command"), 5)):
        print("StarDive shows no button to send the sentence with")
        return NOTHING_SAID
    press(button)
    new = wait_for(lambda: [t for t in call("tasks") if t["task_id"] not in before], 30)
    if new is None:
        print("StarDive did not take the task; its brain.log may say why")
        return NOTHING_SAID
    # The task's own state does not tell: the model can call a task done, or begin another, and go on.
    while call("status")["busy"]:
        time.sleep(0.25)
    print(json.dumps(call("task_status", id=new[0]["task_id"]), ensure_ascii=False))
    return 0


sys.exit({"ready": ready, "task": task}[sys.argv[1]]())
