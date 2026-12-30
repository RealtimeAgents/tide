"""A turn-based agent without a model, to start your own from: it looks, decides and acts until the
episode ends, with the standard library alone. Your model goes into ``decide``; this one moves the
pointer to a random place, so it solves nothing. docs/connect_an_agent.md explains the calls.

    tide run --task TASK_ID --agent ../tide/examples/turn_agent.yaml
"""

import base64
import json
import random
import sys
import urllib.error
import urllib.request

ADDRESS, TOKEN = sys.argv[1:]
HEADERS = {
    "Authorization": f"Bearer {TOKEN}",
    "Realtime-Protocol-Version": "0.1.0",  # the version this agent was written for
    "Content-Type": "application/json",
}


def call(path: str, body: dict | None = None) -> dict:
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(ADDRESS + path, data, HEADERS)
    try:
        with urllib.request.urlopen(request) as answer:
            return json.load(answer)
    except urllib.error.HTTPError as refused:  # its body says why
        error = json.load(refused)
        if refused.code == 400 and path == "/act":  # nothing happened: the caller acts otherwise
            return error
        raise SystemExit(f"{path}: {refused.code} {error}") from None


def decide(goal: str, screenshot: bytes, screen: dict) -> dict:
    """One action, in the pixels of the screenshot, a JPEG."""
    x = random.randint(screen["width"] // 4, screen["width"] * 3 // 4)
    return {"type": "move", "parameters": {"x": x, "y": screen["height"] // 2}}


def act(frame: dict, action_id: str, action: dict) -> dict:
    """What came of the action, decided on that frame; it answers once the action has run."""
    return call("/act", {"action_id": action_id, "action": action, "frame_id": frame["frame_id"]})


sheet = call("/sheet")  # reading it starts nothing
goal = sheet["task"]["goal"]
turn = 0
look = call("/look", {})  # the first look starts the clock
while look["kind"] == "frame":
    turn += 1
    for message in look.get("user_messages", ()):  # what the user says in the middle of the task
        goal += "\n" + message["text"]
    screenshot = base64.urlsafe_b64decode(look["screenshot"]["data"])
    # An id of its own for every action: one runs once, however often it is sent.
    result = act(look, f"action-{turn}", decide(goal, screenshot, sheet["screen"]))
    if result["kind"] == "request_invalid":  # such as a key tide does not know
        print(f"refused: {result['reason']}, {result.get('detail')}", flush=True)
        result = act(look, f"nothing-{turn}", {"type": "no_action"})  # and on to the next frame
    print(json.dumps(result), flush=True)
    look = call("/look", {"after": look["cursor"]})  # the next frame, or the end
print(f"ended: {look.get('reason', look['cause'])}")
