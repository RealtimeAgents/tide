"""control.py ready | task: wait until DeskDive takes tasks, or give it the task and wait for its end.

It types into the session that session.sh starts, and asks DeskDive's own commands about it. DESKDIVE
and LOGS say where the program and its logs are, where they are not in their usual places."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

DESKDIVE = os.environ.get("DESKDIVE", "/usr/local/bin/deskdive")
LOGS = Path(os.environ.get("LOGS", "/logs/agent/deskdive"))
SESSION = LOGS / "session.log"


def deskdive(*words):
    """The lines a DeskDive command prints; None when no session answers."""
    done = subprocess.run([DESKDIVE, *words], capture_output=True, text=True, check=False)
    return None if done.returncode else done.stdout.splitlines()


def state():
    lines = deskdive("session", "status", "--json")
    return lines and json.loads(lines[0])["status"]["session"]["state"]


def ready():
    # A session ends or pauses when a task fails, and only a person at its window could resume it.
    if state() in (None, "paused"):
        subprocess.run(["sh", "session.sh"], check=True)
    for _ in range(60):
        if state() not in (None, "paused"):
            print("DeskDive takes tasks")
            return 0
        time.sleep(0.5)
    print("DeskDive takes no tasks:", SESSION.read_text())
    return 1


def events(after):
    lines = deskdive("events", "--jsonl", "--after", after)
    return None if lines is None else [json.loads(line) for line in lines]


def task():
    if ready():
        return 1
    past = events("0")
    last = past[-1]["stamp"]["sequence"] if past else "0"
    said = SESSION.stat().st_size
    with Path("~/.config/deskdive/input").expanduser().open("a") as session:
        session.write(" ".join(os.environ["TIDE_INSTRUCTION"].splitlines()) + "\n")
    turn = outcome = None
    while outcome is None and (new := events(last)) is not None:
        for event in new:
            last = event["stamp"]["sequence"]
            [(kind, fact)] = event["fact"].items()
            if kind == "turn_opened" and turn is None:
                turn = fact["origin"]
            elif kind == "turn_closed" and fact["origin"] == turn:
                outcome = fact["outcome"]
        time.sleep(0.25)
    print(SESSION.read_bytes()[said:].decode())
    print("DeskDive's outcome:", outcome or "the session ended")
    for command in ("history", "usage"):
        (LOGS / f"{command}.json").write_text("\n".join(deskdive(command, "--json")))
    return 0 if outcome else 1


sys.exit({"ready": ready, "task": task}[sys.argv[1]]())
