"""A streaming agent without a model, for whoever writes one: it makes every call of the streaming
rules once and needs only the standard library.

    tide run --task TASK_ID --interaction-mode streaming \
      --agent ../tide/examples/streaming_agent.yaml

Two things run side by side, as in a real agent. The eyes ask for the next frame as soon as they
have one, or no more than ``--max-fps`` times a second. The head takes the newest frame, thinks for
``--think-s`` while the world runs on, and acts on the frame it thought about. It moves the pointer
and waits, so it solves nothing.
"""

import argparse
import base64
import json
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

PROTOCOL_VERSION = "0.1.0"  # the version this agent was written for
PAUSES_S = (0.2, 1.0, 3.0)  # before a call is sent again whose connection broke


class Interface:
    def __init__(self, address: str, token: str) -> None:
        self.address = address
        self.headers = {
            "Authorization": f"Bearer {token}",
            "Realtime-Protocol-Version": PROTOCOL_VERSION,
            "Content-Type": "application/json",
        }

    def call(self, path: str, body: dict | None = None) -> dict:
        """Every call can be sent again as it was when its connection broke: an action runs once,
        and a look that names the same cursor gets all that the lost answer had."""
        for pause_s in (*PAUSES_S, None):
            try:
                return self.call_once(path, body)
            except OSError as lost:
                if pause_s is None:
                    raise SystemExit(f"{path}: {lost}") from None
                time.sleep(pause_s)

    def call_once(self, path: str, body: dict | None) -> dict:
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(self.address + path, data, self.headers)
        try:
            with urllib.request.urlopen(request) as answer:
                return json.load(answer)
        except urllib.error.HTTPError as refused:  # its body says why
            error = json.load(refused)
            if refused.code == 400 and path == "/act":  # nothing happened: the agent goes on
                return error
            raise SystemExit(f"{path}: {refused.code} {error}") from None


class Agent:
    def __init__(self, interface: Interface, max_fps: float | None, out: Path | None) -> None:
        self.interface = interface
        self.sheet = interface.call("/sheet")  # reading it starts nothing
        if self.sheet["rules"]["mode"] != "streaming":
            raise SystemExit("this agent plays under streaming rules only")
        # The sheet's seconds are the world's: with a tempo, that many of them pass in a real one.
        self.tempo = self.sheet["rules"].get("tempo", 1.0)
        self.max_fps = max_fps
        self.out = out
        self.goal = [self.sheet["task"]["goal"]]  # and what the user says later
        self.frame: dict | None = None  # the newest
        self.frames = 0
        self.ended = threading.Event()

    # ---- the eyes: one look at a time, each after the last ----

    def watch(self) -> None:
        self.see(self.interface.call("/look", {}))  # the first look starts the clock
        while not self.ended.is_set():
            asked = time.monotonic()
            self.see(self.interface.call("/look", {"after": self.frame["cursor"]}))
            if self.max_fps is not None:
                self.ended.wait(asked + 1 / self.max_fps - time.monotonic())

    def see(self, look: dict) -> None:
        if look["kind"] == "ended":
            print(f"ended: {look.get('reason', look['cause'])}", flush=True)
            self.ended.set()
            return
        for result in look.get("results", ()):
            came_to = result["execution"]  # applied, rejected, or not_run with the reason
            print(f"{result['action_id']}: {came_to.get('reason', came_to['status'])}", flush=True)
        for message in look.get("user_messages", ()):
            print(f"the user says: {message['text']}", flush=True)
            self.goal.append(message["text"])
        # An action's result or the user may end the wait: then the frame can be the one we have.
        if self.frame is None or look["frame_id"] != self.frame["frame_id"]:
            self.frames += 1
            if self.out is not None:
                image = look["screenshot"]
                path = self.out / f"{self.frames:04d}.{image['encoding']}"
                path.write_bytes(base64.urlsafe_b64decode(image["data"]))
        self.frame = look

    # ---- the head: thinks about one frame while the eyes go on ----

    def play(self, think_s: float) -> None:
        width, height = self.sheet["screen"]["width"], self.sheet["screen"]["height"]
        n = 0
        while not self.ended.wait(0.05 if self.frame is None else 0):
            if self.frame is None:
                continue
            basis = self.frame  # the action names this one, whatever has come since
            if self.ended.wait(think_s / self.tempo):
                return
            n += 1
            # Desktop pixels, as the screenshot has them.
            point = {"x": width * (3 + n % 4) // 10, "y": height // 2}
            if n != 2:
                self.act(f"move-{n}", basis, "move", point)
                continue
            # One action runs and one waits behind it; a newer one would take the waiting one's
            # place. This one is taken back while it waits.
            self.act("slow", basis, "wait", {"duration": 2.0})
            self.act("regretted", basis, "move", point)
            answer = self.interface.call("/cancel", {"action_ids": ["regretted"]})
            print(f"cancel: {json.dumps(answer)}", flush=True)

    def act(self, action_id: str, basis: dict, kind: str, parameters: dict) -> None:
        """Send one action. Its result comes with a later look."""
        submission = {
            "action_id": action_id,
            "action": {"type": kind, "parameters": parameters},
            "frame_id": basis["frame_id"],
        }
        if "cost_usd" in self.sheet["limits"]:
            # All it has cost so far, this action's request included.
            submission["usage"] = {"spent_usd": 0.0}
        receipt = self.interface.call("/act", submission)
        if receipt["kind"] == "ended":
            self.ended.set()
        elif receipt["kind"] == "request_invalid":
            print(f"{action_id}: {receipt['reason']}, {receipt.get('detail')}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--env", required=True, help="the episode's address")
    parser.add_argument("--token", required=True)
    parser.add_argument("--max-fps", type=float, help="looks a second at most (default: no limit)")
    parser.add_argument("--think-s", type=float, default=1.5, help="world seconds per action")
    parser.add_argument("--out", type=Path, help="a folder for the frames")
    args = parser.parse_args()
    if args.out is not None:
        args.out.mkdir(parents=True, exist_ok=True)
    agent = Agent(Interface(args.env, args.token), args.max_fps, args.out)
    print(f"goal: {agent.goal[0]}", flush=True)
    head = threading.Thread(target=agent.play, args=(args.think_s,))
    head.start()
    agent.watch()
    head.join()
    print(f"{agent.frames} frames", flush=True)


if __name__ == "__main__":
    main()
