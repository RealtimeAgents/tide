"""control.py ready | task: wait until MiniSkydive takes tasks, or give it the task and wait for its end.

The task goes into the text field of its floating bar (bar.py). Its server takes tasks as well (POST
/v1/input/text, for its MCP server), but works on them beside the application: without the live
screen, and while the application goes on watching the same screen with a model of its own.

LOGS is the folder of its logs, where that is not the usual one."""

import json
import os
import sys
import time
from urllib.request import urlopen

import bar

LOG = os.environ.get("LOGS", "/logs/agent/miniskydive") + "/brain.log"
NOTHING_SAID = 75  # by which tide knows that the sentence did not arrive, and nothing is said of the product


def server(path):
    with urlopen(f"http://127.0.0.1:8790{path}", timeout=10) as reply:
        return json.load(reply)


def session():
    """The application's own session, beside which the server lists one for other clients."""
    return next((s for s in server("/v1/sessions")["sessions"] if s["kind"] == "app"), None)


def wait_for(condition, seconds):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            if value := condition():
                return value
        except OSError:
            pass  # its server is not up yet
        time.sleep(0.25)
    return None


def log_since(position):
    with open(LOG, encoding="utf-8", errors="replace") as log:
        log.seek(position)
        return [line.rstrip() for line in log if not line.startswith("INFO")]


def ready():
    if not wait_for(lambda: session() and bar.text_field(), 90):
        print("MiniSkydive takes no tasks:", *log_since(0), sep="\n")
        return 1
    permissions = server("/health")["permissions"]
    if not (permissions["screen_recording"] and permissions["accessibility"]):
        print("MiniSkydive lacks a permission:", permissions)
        return 1
    # The machine's microphone is silent, and the notice about it would cover a part of the screen
    # that the model does not know to be covered: the application leaves itself out of its pictures.
    if notice := wait_for(bar.notice, 30):
        bar.dismiss(notice)
    # It showed the model the first screen meanwhile, which fails with a wrong key or model.
    if errors := [line for line in log_since(0) if line.startswith("[ERROR]")]:
        print("MiniSkydive cannot use its model:", *errors, sep="\n")
        return 1
    print("ready")
    return 0


def task():
    position = os.path.getsize(LOG)
    before = session()["tasks_processed"]
    if not wait_for(bar.text_field, 10):
        print("MiniSkydive shows no text field")
        return NOTHING_SAID
    bar.enter(os.environ["TIDE_INSTRUCTION"])
    if not wait_for(lambda: session()["tasks_processed"] > before, 30):
        print(*log_since(position), "MiniSkydive did not take the task", sep="\n")
        return NOTHING_SAID
    # A later task ends this one: MiniSkydive drops what it does when it is told something new.
    while (now := session())["state"] in ("running", "stopping"):
        if now["tasks_processed"] > before + 1:
            break
        time.sleep(0.5)
    print(*log_since(position), sep="\n")
    if now["tasks_processed"] > before + 1:
        print("dropped for a later task")
    return 0


sys.exit({"ready": ready, "task": task}[sys.argv[1]]())
