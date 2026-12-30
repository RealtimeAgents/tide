"""control.py ready | confirm | task: connect the model and wait until OpenSkydive takes tasks, have the
user confirm what it asks, or give it the task and wait for its end.

Its MCP server offers other agents single steps. Its own agent takes a task at the addresses its command
bar uses (docs/built-in-agent.md), and its settings window sends a model to one, too."""

import json
import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

SERVICE = "http://127.0.0.1:18790"
LOG = Path("/logs/agent/openskydive-mars/openskydive.log")
HELPER = Path("~/.local/state/openskydive/native.sock").expanduser()


def service(path, body=None):
    data = None if body is None else json.dumps(body).encode()
    request = Request(SERVICE + path, data, {"Content-Type": "application/json"})
    with urlopen(request, timeout=60) as reply:
        return json.load(reply)


def wait_for(answer, seconds):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            return answer()
        except (OSError, ValueError):
            time.sleep(0.5)
    return None


def coordinates(model):
    """How the model writes a place in a picture, which the settings ask for with each model. Its authors
    say it in docs/models.md, docs/relay-providers.md and, for DeepSeek, bench/steer-done/sides.js."""
    if model.startswith("google/gemini-"):
        return "norm1000yx"
    if model.startswith(("qwen/", "deepseek/")):
        return "norm1000"
    return "pixels"


def connect_model():
    """What "Save and use" in its settings does, but for the one question it tries the model with: that
    alone would go to this address and not to the one start.sh gave it."""
    model = os.environ["TIDE_MODEL"]
    return service(
        "/providers/set",
        {
            "name": "openrouter",
            "base_url": "https://openrouter.ai/api/v1",
            "format": "openai",
            "api_key": os.environ["OPENROUTER_API_KEY"],
            "model": model,
            "convention": coordinates(model),
            "use": True,
            "test": False,
        },
    )


def helper():
    """What the program that sees and acts for it says of itself."""
    with socket.socket(socket.AF_UNIX) as connection:
        connection.settimeout(10)
        connection.connect(str(HELPER))
        connection.sendall(b'{"id": 1, "op": "health"}\n')
        return json.loads(connection.makefile().readline())


def ready():
    if not wait_for(lambda: service("/health"), 60):
        print("OpenSkydive's service does not start")
        return 1
    model = connect_model()
    if not model["ok"]:
        print("OpenSkydive does not take the model:", model["error"])
        return 1
    # The service starts its helper for a check of its own, 20 seconds after itself.
    state = wait_for(helper, 60)
    if not (state and state["accessibility"] and state["screenRecording"]):
        print("OpenSkydive cannot see or act:", state or LOG.read_text())
        return 1
    print("ready with", service("/health")["models"]["agent"])
    return 0


def bar(what):
    """What bar.js does with the question in its command bar."""
    script = ["osascript", "-l", "JavaScript", "bar.js", what]
    return subprocess.run(script, stdout=subprocess.PIPE, text=True, check=False).stdout.strip()


def confirm():
    """Its log says when it asks something. Without an answer the task ends after a minute."""
    with LOG.open() as log:
        log.seek(0, os.SEEK_END)
        while True:
            line = log.readline()
            if not line:
                time.sleep(0.2)
                continue
            began = time.monotonic()
            if "consent: asked (" in line and (question := bar("question")):
                ago = f"{time.monotonic() - began:.2f}"
                asked = [os.environ["TIDE_USER"], "asks", question, ago]
                said = subprocess.run(asked, stdout=subprocess.PIPE, text=True, check=True).stdout
                bar(said.strip())


def hand_over(sentence):
    """As its command bar does: a sentence goes to the task under way, or goes on from the last one."""
    try:
        return service("/agent/steer", {"text": sentence})["run_id"]
    except HTTPError as error:
        if error.code != 404:  # there was none yet
            raise
    return service("/agent", {"instruction": sentence})["run_id"]


def task():
    number = hand_over(os.environ["TIDE_INSTRUCTION"])
    # It sends something every 15 seconds, and first what has happened in this task so far.
    with urlopen(f"{SERVICE}/events?run_id={number}", timeout=60) as events:
        for line in events:
            if not line.startswith(b"data: "):
                continue
            event = json.loads(line.removeprefix(b"data: "))
            if event["type"] != "text":  # a few letters of what the final event has whole
                print(json.dumps(event, ensure_ascii=False), flush=True)
            if event["type"] == "final":
                return 0
    print("OpenSkydive's service ended")
    return 1


sys.exit({"ready": ready, "confirm": confirm, "task": task}[sys.argv[1]]())
