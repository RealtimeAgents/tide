"""control.py ready | task: wait until Blood Fall takes tasks, or give it the task, have the user
confirm what it asks, and wait for its end.

Blood Fall takes orders from a file that BLOODFALL_SIM_CONTROL names, and writes into another what
became of them (pkg/macos/src/ui_sim.blood). The order "submit" does what Return does in its text field.
Its command line and its MCP server take tasks as well, but without its window, and each begins there
as if nothing had been said before."""

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

LOGS = Path("/logs/agent/blood-fall")
OWN = Path("~/.config/blood-fall").expanduser()  # where it keeps its log and the conversation
NOTHING_SAID = 75  # by which tide knows that this says nothing of the product


def order(name, words=""):
    with (LOGS / "orders.jsonl").open("a") as orders:
        orders.write(json.dumps({"cmd": name, "arg": words}) + "\n")


def lines(file, seconds):
    """The lines that come into ``file``, one of its logs, until there was none for ``seconds``."""
    line = ""
    last = time.monotonic()
    while time.monotonic() - last < seconds:
        line += file.readline()
        if line.endswith("\n"):
            yield json.loads(line)
            line = ""
            last = time.monotonic()
        else:
            time.sleep(0.05)


def ready():
    with (LOGS / "events.jsonl").open() as events:
        for event in lines(events, 60):
            if event["kind"] == "preflight" and not (event["ax"] and event["screen"]):
                print("Blood Fall lacks a permission:", event)
                return 1
            if event["kind"] == "ready":
                order("show")  # its window, which is there already
            if event["kind"] == "cmd_applied":
                print("ready")
                return 0
    print("Blood Fall takes no tasks:", (LOGS / "errors.log").read_text())
    return 1


def confirm():
    """Have the user confirm what it asks now. Nobody can answer what could not be read."""
    began = time.monotonic()
    read = ["osascript", "-l", "JavaScript", "question.js"]
    for _ in range(3):
        question = subprocess.run(read, stdout=subprocess.PIPE, text=True, check=False).stdout.strip()
        if question:
            break
    else:
        print("What Blood Fall asks could not be read off the screen")
        sys.exit(NOTHING_SAID)
    asked = [os.environ["TIDE_USER"], "asks", question, f"{time.monotonic() - began:.2f}"]
    said = subprocess.run(asked, stdout=subprocess.PIPE, text=True, check=True).stdout.strip()
    order("confirm_accept" if said == "yes" else "confirm_reject")


def answer():
    """The last sentence it has kept, with its answer and its steps. It keeps none it took for side talk."""
    file = OWN / "session.json"
    kept = json.loads(file.read_text())["exchanges"] if file.exists() else []
    return json.dumps(kept[-1:], ensure_ascii=False)


def running():
    return subprocess.run(["pgrep", "-qx", "BloodFall"], check=False).returncode == 0


def task():
    sentence = os.environ["TIDE_INSTRUCTION"]
    number = None
    with (LOGS / "events.jsonl").open() as events:
        events.seek(0, os.SEEK_END)
        order("submit", sentence)
        while running():
            for event in lines(events, 5):
                print(json.dumps(event), flush=True)
                if event["kind"] == "cmd_applied" and event["cmd"] == "submit" and not event["ok"]:
                    print("Blood Fall did not take the task")
                    return 1
                if event["kind"] == "task_begin" and number is None:
                    number = event["task_id"]
                if event["kind"] == "confirm_shown":
                    confirm()
                if event["kind"] == "task_end" and event["task_id"] == number:
                    print(answer())
                    return 0
    print("Blood Fall quit")
    return 1


sys.exit({"ready": ready, "task": task}[sys.argv[1]]())
