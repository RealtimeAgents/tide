"""Makes the clicks and keys of hand.py at the VNC server on a port of this computer, a line of JSON at a time. It
runs by itself, with vncdotool, which tide does not depend on."""

import json
import os
import sys

from vncdotool import api

client = api.connect(f"127.0.0.1::{sys.argv[1]}", password=os.environ["VNC_PASSWORD"])
client.timeout = 10
print("ready", flush=True)
for line in sys.stdin:
    words = json.loads(line)
    try:
        while words:
            if words[0] == "click":
                x, y = (round(float(word)) for word in words[1:3])
                client.mouseMove(x, y)
                client.mousePress(1)
                words = words[3:]
            elif words[0] == "press":
                client.keyPress(words[1])
                words = words[2:]
            else:
                raise ValueError(f"{words[0]!r} is neither click nor press")
        print("done", flush=True)
    except Exception as error:  # for the script that asked, which prints it
        print(f"{type(error).__name__}: {error}", flush=True)
