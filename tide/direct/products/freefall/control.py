"""control.py ready | task: wait until Freefall takes tasks, or give it the task and wait for its end.

It speaks to the application through the socket its own MCP server uses (src/freefall/server), with the
token that Freefall leaves beside it at each start."""

import glob
import json
import os
import shutil
import socket
import sys
import time


def call(**request):
    paths = glob.glob(os.path.expanduser("~/.freefall/control-*.sock"))
    if not paths:
        raise OSError("no control socket")
    with open(paths[0].removesuffix(".sock") + ".token") as file:
        request["token"] = file.read().strip()
    with socket.socket(socket.AF_UNIX) as connection:
        connection.settimeout(10)
        connection.connect(paths[0])
        connection.sendall((json.dumps(request) + "\n").encode())
        return json.loads(connection.makefile().readline())


def ready():
    reply = None
    for _ in range(120):
        try:
            # The mode start.sh chose; it takes one once it is connected and has nothing to do.
            reply = call(op="set_mode", mode="drive")
            if (reply.get("value") or {}).get("mode") == "drive":
                print("ready in Drive mode")
                return 0
        except (OSError, ValueError) as error:
            reply = repr(error)
        time.sleep(0.5)
    print("Freefall takes no tasks:", reply)
    for path in (
        "~/Library/Application Support/Freefall/readiness.json",
        "~/Library/Logs/Freefall/brain.log",
    ):
        if os.path.exists(os.path.expanduser(path)):
            shutil.copy(os.path.expanduser(path), "/logs/agent/freefall")
    return 1


def task():
    reply = call(op="run_task", text=os.environ["TIDE_INSTRUCTION"])
    print(json.dumps(reply, ensure_ascii=False), flush=True)
    started = reply.get("value")
    if not started:
        return 1
    # A sentence of numbered lines is a list of tasks, which it does one after another.
    number = started.get("list", [started["task_id"]])[-1]
    while True:
        state = call(op="task_status", id=number).get("value") or {}
        if state.get("outcome"):
            print(json.dumps(state, ensure_ascii=False))
            return 0
        time.sleep(0.25)


sys.exit({"ready": ready, "task": task}[sys.argv[1]]())
