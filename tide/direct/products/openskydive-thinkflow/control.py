"""control.py ready | task | watch: wait until openSkydive takes tasks; or give it the task, have the user
confirm what it asks, and wait for its end; or only have them confirm, for tasks it is told aloud.

The task goes into the text field of its bar (bar.js). The socket of its MCP server takes tasks as
well, but begins a new conversation with each and refuses one while it works; a sentence in the bar
goes on from the last or changes what it is doing. Here the socket only tells how the task goes
(src-tauri/src/remote.rs)."""

import contextlib
import fcntl
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

SUPPORT = Path("~/Library/Application Support/dev.thinkflowlab.openskydive").expanduser()


def send(connection, **message):
    connection.sendall((json.dumps(message) + "\n").encode())


def connect(timeout=None):
    """A connection that the application has greeted, and what comes in on it."""
    door = json.loads((SUPPORT / "mcp.json").read_text())
    connection = socket.create_connection(("127.0.0.1", door["port"]), timeout)
    lines = connection.makefile(encoding="utf-8")
    send(connection, token=door["token"])
    if json.loads(lines.readline())["type"] != "hello":
        raise OSError("it did not greet")
    return connection, lines


def ready():
    reply = None
    for _ in range(120):
        try:
            connection, lines = connect(timeout=10)
            # The mode it is in already. Its bar answers, once it can take a task.
            send(connection, type="set_mode", mode="act")
            reply = json.loads(lines.readline())
            if reply["type"] == "mode_set":
                print("ready")
                return 0
        except (OSError, ValueError) as error:
            reply = repr(error)
        time.sleep(0.5)
    print("openSkydive takes no tasks:", reply)
    return 1


@contextlib.contextmanager
def alone():
    """A sentence that comes while it works has a run.sh of its own; one of them uses the bar at a time."""
    with open("/tmp/openskydive-bar", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def bar(what):
    script = ["osascript", "-l", "JavaScript", "bar.js", what]
    return subprocess.run(script, stdout=subprocess.PIPE, text=True, check=True).stdout.strip()


def say():
    try:
        with alone():
            return bar("say")
    except subprocess.CalledProcessError as error:
        sys.exit(error.returncode)  # bar.js has said why


def confirm():
    """Have the user confirm what it asks now."""
    began = time.monotonic()
    with alone():
        question = bar("question")
        if question:  # and not answered already, or the task changed
            asked = [os.environ["TIDE_USER"], "asks", question, f"{time.monotonic() - began:.2f}"]
            bar(subprocess.run(asked, stdout=subprocess.PIPE, text=True, check=True).stdout.strip())


def history():
    file = SUPPORT / "history.jsonl"
    return [json.loads(line) for line in file.read_text().splitlines()] if file.exists() else []


def record(past, enough):
    """What its history has gained since it had ``past`` lines, once that is ``enough``. A line comes a
    moment after the end of a task, and none for a timer."""
    for _ in range(12):
        if enough(new := history()[past:]):
            break
        time.sleep(0.25)
    return new


def task():
    words = os.environ["TIDE_INSTRUCTION"].strip()

    def has_words(tasks):
        """Whether one of them began with the sentence or read it on the way."""
        return any(words in task["request"] for task in tasks)

    _, lines = connect()
    past = len(history())
    button = say()
    for line in lines:
        print(f"{time.time():.1f} {line}", end="", flush=True)
        event = json.loads(line)
        if event["type"] == "confirm":
            confirm()
        if event["type"] == "paused" and event["resumable"]:
            print("It waits for a person.")
            return 0
        if event["type"] in ("done", "failed", "stopped"):
            new = record(past, any if button == "Change" else has_words)
            print(json.dumps(new, ensure_ascii=False), flush=True)
            if not new or has_words(new):
                return 0
            # The task ended before it read the change, and the words came back to be sent again. Or one
            # before it ended while this sentence was typed: its own end is still to come.
            if button == "Change":
                past += len(new)
                button = say()
    print("openSkydive quit")
    return 1


def watch():
    _, lines = connect()
    for line in lines:
        print(f"{time.time():.1f} {line}", end="", flush=True)
        if json.loads(line)["type"] == "confirm":
            confirm()
    return 0


sys.exit({"ready": ready, "task": task, "watch": watch}[sys.argv[1]]())
