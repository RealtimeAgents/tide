"""control.py ready | task: wait until Kalino takes tasks, or type it the task and wait for its end.

It does as a person at Kalino's terminal: it types into the session of session.plist, and sees on the
last line there, which Kalino keeps rewriting, whose turn it is."""

import os
import sys
import time
from pathlib import Path

KEYBOARD = Path("~/.kalino/input").expanduser()
SCREEN = Path("/logs/agent/kalino/terminal.log")
REWRITE = "\r\x1b[2K"  # what Kalino clears the last line with
TYPED = "  › "  # what it shows before the words that are being typed
# How the last line ends when it is the user's turn: Kalino is done, asks something, or stopped on the way.
USERS_TURN = (
    "Type what to do, then press Enter",
    "Waiting for your answer",
    "press Enter to go on",
)
# And when it hears the user: its speech models are loaded and the microphone is open.
LISTENS = "Listening"


def shown(since):
    """What has come to the terminal from there on."""
    with SCREEN.open("rb") as screen:
        screen.seek(since)
        return screen.read().decode(errors="replace")


def lines(since):
    return [line.rpartition(REWRITE)[2].strip() for line in shown(since).split("\n")]


def keyboard():
    """The way to the session's keyboard; an OSError when there is no session."""
    return open(os.open(KEYBOARD, os.O_WRONLY | os.O_NONBLOCK), "w")


def ready():
    waits = LISTENS if os.environ["TIDE_INPUT"] == "speech" else USERS_TURN
    for _ in range(360):
        if lines(0)[-1].endswith(waits):
            print("Kalino takes tasks")
            return 0
        time.sleep(0.25)
    print("Kalino takes no tasks:", *lines(0), sep="\n")
    return 1


def type_in(sentence):
    """Type it, and return where on the terminal that began. Kalino drops the keys that come while it
    presses some itself; those it takes, it shows at once."""
    while True:
        since = SCREEN.stat().st_size
        with keyboard() as keys:
            keys.write(f"{sentence}\n")
        for _ in range(12):
            time.sleep(0.25)
            if TYPED in shown(since):
                return since


def users_turn(since):
    """Whether it is again, after the sentence, which Kalino repeats once it has it."""
    now = lines(since)
    return any(line.startswith("You: ") for line in now) and now[-1].endswith(USERS_TURN)


def task():
    since = 0
    try:
        since = type_in(" ".join(os.environ["TIDE_INSTRUCTION"].splitlines()))
        looks = 0
        while looks < 2:  # the last line may be that of before for a moment
            time.sleep(0.25)
            looks = looks + 1 if users_turn(since) else 0
            keyboard().close()
    except OSError as error:
        print("Kalino's session has ended:", error)
        return 1
    finally:
        print(*filter(None, lines(since)), sep="\n")
    return 0


sys.exit({"ready": ready, "task": task}[sys.argv[1]]())
