"""control.py ready | task: wait until the application takes tasks, or give it the task and wait for
its end.

It speaks to the application through the socket its own MCP server uses (src/openskydive/server)."""

import json
import os
import socket
import sys
import time
from pathlib import Path

SOCKET = Path("~/.openskydive/control-8765.sock").expanduser()


def call(**request):
    with socket.socket(socket.AF_UNIX) as connection:
        connection.settimeout(10)
        connection.connect(str(SOCKET))
        connection.sendall((json.dumps(request) + "\n").encode())
        return json.loads(connection.makefile().readline())


def ready():
    reply = None
    for _ in range(120):
        try:
            # It answers this once it is connected and has taken a picture of the screen. The mode is
            # the one start.sh chose.
            reply = call(op="observe")
            if (reply.get("value") or {}).get("mode") == "drive":
                print("ready in Drive mode")
                return 0
        except (OSError, ValueError) as error:
            reply = repr(error)
        time.sleep(0.5)
    print("The application takes no tasks:", reply)
    for file in (
        "~/Library/Application Support/OpenSkydive/readiness.json",
        "~/Library/Logs/OpenSkydive/brain.log",
    ):
        if (path := Path(file).expanduser()).exists():
            print(path.read_text())
    return 1


def task():
    reply = call(op="run_task", text=os.environ["TIDE_INSTRUCTION"])
    print(json.dumps(reply, ensure_ascii=False), flush=True)
    if "value" not in reply:
        return 1
    # While it works it refuses to change its mode. The task's own state does not tell: the model can
    # call a task done, or begin another, and go on.
    while "error" in call(op="set_mode", mode="drive"):
        time.sleep(0.25)
    print(json.dumps(call(op="task_status", id=reply["value"]["task_id"]), ensure_ascii=False))
    return 0


sys.exit({"ready": ready, "task": task}[sys.argv[1]]())
