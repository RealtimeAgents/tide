"""control.py sign_in | ready | task: keep the key where Dive Makeup reads it; wait until it takes tasks;
give it the task and wait for its end.

Its MCP server offers single actions and only stores a task that is created there. So the sentence goes
into the text field of its floating bar (bar.ps1). What became of a task stands in its database."""

import ctypes
import os
import sqlite3
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

STATE = Path(os.environ["APPDATA"], "DiveMakeup", "state", "divemakeup.db")
LOG = Path(os.environ["LOGS"], "app.log")
NOTHING_SAID = 75  # by which tide knows that this says nothing of Dive Makeup: the sentence did not arrive
# It watches the mouse and keyboard to make way for the user. When that watch breaks it acts no more until
# it is started again, though the bar still says Full Auto.
STALLED = "takeover monitor degraded"


class Credential(ctypes.Structure):  # CREDENTIALW
    _fields_ = [
        ("flags", wintypes.DWORD),
        ("type", wintypes.DWORD),
        ("target", wintypes.LPWSTR),
        ("comment", wintypes.LPWSTR),
        ("written", wintypes.FILETIME),
        ("size", wintypes.DWORD),
        ("secret", ctypes.c_char_p),
        ("persist", wintypes.DWORD),
        ("attribute_count", wintypes.DWORD),
        ("attributes", ctypes.c_void_p),
        ("alias", wintypes.LPWSTR),
        ("user", wintypes.LPWSTR),
    ]


def sign_in():
    """It reads keys from Windows' credential store alone. cmdkey, which Windows has for this, would write
    the key in another encoding and show it on a command line."""
    account = "provider.openrouter.api_key"
    key = os.environ["OPENROUTER_API_KEY"].encode()
    credential = Credential(
        type=1,  # a generic one
        target=f"com.webcasa.divemakeup/{account}",
        size=len(key),
        secret=key,
        persist=1,  # for this sign-in: what a script of tide's starts can save none for longer
        user=account,
    )
    if not ctypes.WinDLL("advapi32", use_last_error=True).CredWriteW(ctypes.byref(credential), 0):
        raise ctypes.WinError(ctypes.get_last_error())
    return 0


def bar(what):
    script = ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "bar.ps1", what]
    return subprocess.run(["powershell.exe", *script], check=False).returncode


def stalled():
    return STALLED in LOG.read_text(errors="replace")


def ready():
    if bar("ready"):
        return 1
    time.sleep(5)
    if stalled():
        print("Dive Makeup acts no more until it is started again:", STALLED)
        return 1
    print("ready")
    return 0


def rows(query, *values):
    with sqlite3.connect(f"{STATE.as_uri()}?mode=ro", uri=True) as database:
        return database.execute(query, values).fetchall()


def newest():
    return rows("SELECT id FROM tasks ORDER BY created_at_unix_ms DESC LIMIT 1")


def task():
    before = newest()
    if bar("enter"):
        print("Dive Makeup did not take the sentence")
        return NOTHING_SAID
    deadline = time.monotonic() + 30
    while (now := newest()) == before:
        if time.monotonic() > deadline:
            print("Dive Makeup started no task")
            return 0
        time.sleep(0.25)
    [(number,)] = now
    steps = "SELECT 'step ' || seq, action_kind, summary, 'outcome ' || outcome FROM task_steps"
    end = "SELECT status, spoken_summary, resume_note FROM tasks WHERE id = ?"
    while rows(end, number)[0][0] in ("queued", "active"):
        time.sleep(0.25)
    said = rows(f"{steps} WHERE task_id = ? ORDER BY seq", number) + rows(end, number)
    for row in said:
        print(*row, sep=" | ")
    if "epoch revoked" in str(said) and stalled():
        print("Dive Makeup acts no more until it is started again:", STALLED)
        return NOTHING_SAID
    return 0


sys.exit({"sign_in": sign_in, "ready": ready, "task": task}[sys.argv[1]]())
