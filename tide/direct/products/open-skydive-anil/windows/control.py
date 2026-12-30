"""control.py ready | task: wait until the application takes tasks, or give it the task and wait for
its end.

On Windows a task is a run of its command openskydive-windows, which works with the server that start.sh
started (clients/windows/README.md). It acts in one application, named by its program; here that is the
one whose window is in front."""

import ctypes
import os
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

COMMAND = r"C:\Program Files\OpenSkydive\bin\openskydive-windows.exe"
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


def ready():
    for _ in range(120):
        # Without a task it only asks the server for a session.
        done = subprocess.run([COMMAND, "--fake"], capture_output=True, text=True, check=False)
        if done.returncode == 0:
            print("ready:", done.stdout)
            return 0
        time.sleep(0.5)
    print("The application takes no tasks:", done.stderr)
    return 1


def in_front():
    """The program whose window is in front, such as chrome.exe."""
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    process = wintypes.DWORD()
    user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), ctypes.byref(process))
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, process)
    path, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
    kernel32.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(size))
    kernel32.CloseHandle(handle)
    return Path(path.value).name


def task():
    application = in_front()
    print("in", application, flush=True)
    done = subprocess.run(
        [COMMAND, "--mode", "background", "--private", application]
        + ["--seconds", os.environ["TIDE_DURATION_S"], "--text", os.environ["TIDE_INSTRUCTION"]],
        check=False,
    )
    # 1: it gave the task up, or cannot act in that application, and has said so. 2: it took no task.
    return 1 if done.returncode == 2 else 0


sys.exit({"ready": ready, "task": task}[sys.argv[1]]())
