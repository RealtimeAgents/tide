"""say.py: hand live mode $TIDE_INSTRUCTION, have the user confirm what it asks, and wait until it is done.
Without a sentence: switch it on and wait until it listens."""

import fcntl
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

HOME = Path.home()
SOCKET = HOME / ".pa/tide.sock"  # live.py listens there while live mode is on
NOTHING_SAID = 75  # by which tide knows that this says nothing of the product


def dial():
    connection = socket.socket(socket.AF_UNIX)
    connection.connect(str(SOCKET))
    return connection


def live_mode():
    """After three quiet minutes it has switched itself off. Then this switches it on again, as its user would:
    opening the app that runs already does that, and would switch it off if it were on."""
    with (HOME / ".pa/tide.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            return dial()
        except (FileNotFoundError, ConnectionRefusedError):
            subprocess.run(["open", "-g", HOME / "Applications/Live Mode.app"], check=True)
        for _ in range(200):
            time.sleep(0.1)
            try:
                return dial()
            except (FileNotFoundError, ConnectionRefusedError):
                continue
    print("Live mode does not come on")
    sys.exit(NOTHING_SAID)


def say(words):
    """Whether live mode came to an end with it. It takes nothing any more when it has just switched itself off."""
    with live_mode() as connection, connection.makefile("rw") as talk:

        def tell(**what):
            print(json.dumps(what), file=talk, flush=True)

        tell(say=words)
        told = None
        for line in talk:
            told = json.loads(line)
            print(json.dumps(told, ensure_ascii=False), flush=True)
            if "asks" in told:
                asked = [os.environ["TIDE_USER"], "asks", told["asks"], f"{told['ago']:.2f}"]
                user = subprocess.run(asked, stdout=subprocess.PIPE, text=True, check=True)
                tell(answer=user.stdout.strip())
    return told


sentence = os.environ.get("TIDE_INSTRUCTION", "")
while not (last := say(sentence)):
    time.sleep(0.5)
if "done" not in last:
    sys.exit("Live mode quit")
