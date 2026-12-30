"""The scripted player: an agent of the ordinary interface (tide/protocol) that acts at given times
and never uses the picture.

    python -m tide.plays.player --address A --token T --run-dir DIR (--actions FILE | --random SEED)

FILE is a JSON list of ``[seconds, type, parameters]`` in order of time: world seconds since the
episode began, and an action type of the protocol with its parameters (protocol/act.py), in desktop
pixels. An empty list is the idle player. ``--random`` acts once a second instead: a click anywhere
on the screen or, where the task declares keys, as often a tap of one of them.

It plays under the streaming rules, where an action runs as it arrives. A second action waiting
would replace the first (evaluation/kernel/streaming.py), so each is sent once the one before it has
settled: one that takes long delays the next. One that tide refuses is left out, and printed with the
reason. An action's id is ``<number>@<seconds>``, by which the episode's trace tells how late it
started.
"""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

import requests
from websockets.exceptions import ConnectionClosed
from websockets.sync.client import connect

from tide.clock import SystemClock
from tide.protocol.base import PROTOCOL_VERSION

# How often the player asks whether the action it sent has settled.
SETTLE_POLL_S = 0.01


def random_actions(sheet: dict, seed: int) -> list:
    """One action a second until the time limit of the task sheet ``sheet``."""
    rng = random.Random(seed)
    screen, keys = sheet["screen"], sheet["actions"].get("keys")
    actions = []
    for second in range(1, int(sheet["limits"]["time_s"])):
        if keys and rng.random() < 0.5:
            actions.append([second, "key", {"key": rng.choice(keys)}])
        else:
            point = {"x": rng.randrange(screen["width"]), "y": rng.randrange(screen["height"])}
            actions.append([second, "click", point])
    return actions


class Player:
    """One episode's connection. ``notices`` is its open notice channel, which tells of the episode's
    end."""

    def __init__(self, address: str, headers: dict, run_dir: Path, notices) -> None:
        self._address, self._run_dir, self._notices = address, run_dir, notices
        self._session = requests.Session()
        self._session.headers.update(headers)
        self._clock = SystemClock()

    def sheet(self) -> dict:
        return self._answer(self._session.get(self._address + "/sheet"))

    def play(self, actions: list) -> None:
        """Start the episode with a look, act at the given times and return at the episode's end."""
        frame = self._post("/look", {})
        origin = self._origin()
        for number, (at, kind, parameters) in enumerate(actions):
            if self._ends_within(origin + at - self._clock.time()):
                return
            submission = {
                "action_id": f"{number}@{at}",
                "action": {"type": kind, "parameters": parameters},
                "frame_id": frame["frame_id"],
            }
            # Sent again, the same submission asks for its state.
            while self._act(submission)["kind"] == "received":
                if self._ends_within(SETTLE_POLL_S):
                    return
        self._ends_within(None)

    def _act(self, submission: dict) -> dict:
        answer = self._session.post(self._address + "/act", json=submission)
        if answer.status_code != requests.codes.bad_request:
            return self._answer(answer)
        refused = answer.json()
        print(f"{submission['action_id']}: {refused['reason']}, {refused['detail']}", flush=True)
        return refused

    def _post(self, path: str, body: dict) -> dict:
        return self._answer(self._session.post(self._address + path, json=body))

    def _answer(self, answer: requests.Response) -> dict:
        if not answer.ok:
            raise RuntimeError(f"{answer.url}: {answer.status_code} {answer.text}")
        return answer.json()

    def _origin(self) -> float:
        """When the episode began, in Unix seconds: the runner records it before it answers the
        first look."""
        for line in (self._run_dir / "episode_trace.jsonl").read_text().splitlines():
            record = json.loads(line)
            if record["event"] == "ActiveLoopStarted":
                return record["payload"]["start_unix_s"]
        raise RuntimeError("the episode's trace has no start")

    def _ends_within(self, seconds: float | None) -> bool:
        """Wait ``seconds`` (None: without limit), or until the episode ends; whether it ended. What
        the user says meanwhile changes nothing in the plan."""
        until = None if seconds is None else self._clock.monotonic() + seconds
        try:
            while True:
                left = None if until is None else max(0.0, until - self._clock.monotonic())
                if json.loads(self._notices.recv(left))["kind"] == "ended":
                    return True
        except TimeoutError:
            return False
        except ConnectionClosed:
            return True


def main() -> None:
    parser = argparse.ArgumentParser(description="Play timed actions through the agent interface.")
    parser.add_argument("--address", required=True)
    parser.add_argument("--token", required=True)
    parser.add_argument("--run-dir", required=True, type=Path)
    script = parser.add_mutually_exclusive_group(required=True)
    script.add_argument("--actions", type=Path)
    script.add_argument("--random", type=int, metavar="SEED")
    args = parser.parse_args()
    headers = {
        "Authorization": f"Bearer {args.token}",
        "Realtime-Protocol-Version": PROTOCOL_VERSION,
    }
    channel = args.address.replace("http", "ws", 1) + "/notices"
    with connect(channel, additional_headers=headers) as notices:
        player = Player(args.address, headers, args.run_dir, notices)
        sheet = player.sheet()
        if args.random is None:
            actions = json.loads(args.actions.read_text())
        else:
            actions = random_actions(sheet, args.random)
        player.play(actions)


if __name__ == "__main__":
    main()
