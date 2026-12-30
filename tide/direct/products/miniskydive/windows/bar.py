"""MiniSkydive's floating bar on Windows, through door.py: no mouse, no keyboard, no clipboard, and the
application in front stays there."""

import socket
import time

DOOR = ("127.0.0.1", 8791)


def enter(text):
    with socket.create_connection(DOOR, 10) as door:
        door.sendall(text.encode())


def text_field():
    """Whether it is there; an OSError while it is not."""
    enter("")
    return True


def notice():
    """What it says about the microphone is a caption here, which the model does not see."""
    return True


def dismiss(_):
    time.sleep(8)  # it goes by itself after seven
