"""OS-Omni's own check of the task, by its own code (osomni/): a PowerShell script reads the file of Notepad, and its
runner compares the three others word for word. It is asked anew whenever one of the four has changed."""

import json
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

from tide.tasks import Grade

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "osomni"))
from platforms.windows.runners.evaluation import run_task_evaluation

CASE = json.loads((HERE / "case.json").read_text("utf-8"))
PARAMS = CASE["evaluation"]["params"]


def in_bash(path):
    """A path of Windows' as the machine's bash has it."""
    return "/" + path[0].lower() + path[2:].replace("\\", "/")


FILES = [in_bash(one["path"]) for one in PARAMS["supplemental_checks"]["files"]]
SUMS = f"cksum ~/Downloads/guest.txt {' '.join(FILES)} 2>/dev/null"


class Controller:
    """tide's machine by the names their check has for what it asks of theirs."""

    def __init__(self, machine):
        self._machine = machine

    def run_powershell_script(self, script, *, timeout=30, working_dir=None):
        script = f"cat >/tmp/check.ps1 <<'END'\n{script}\nEND\n"
        self._machine.run(script)
        line = (
            'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$(cygpath -w /tmp/check.ps1)"'
        )
        done = self._machine.run(line, timeout=timeout, check=False)
        return {"output": done.stdout.decode(errors="replace"), "returncode": done.returncode}

    def get_file(self, path):
        return self._machine.read(in_bash(path))


class OSOmni(Grade):
    def __init__(self, stage):
        super().__init__(stage)
        self._sums, self._said = None, {"status": "FAIL", "message": "not all four files are there"}

    def look(self):
        sums = self.machine.run(SUMS, check=False).stdout
        # Before all four are there it cannot pass, and PowerShell takes a second to start.
        if sums != self._sums and len(sums.splitlines()) == 1 + len(FILES):
            self._said = self._ask()
        self._sums = sums
        return self._said

    def _ask(self):
        asked = SimpleNamespace(
            task_id=CASE["task_id"],
            instruction=CASE["instruction"],
            metadata=CASE["metadata"],
            evaluation=SimpleNamespace(**CASE["evaluation"]),
        )
        with tempfile.TemporaryDirectory() as folder:
            done = run_task_evaluation(
                task=asked,
                controller=Controller(self.machine),
                final_observation=None,
                model_id="",
                run_dir=Path(folder),
            )
        return {name: done.summary[name] for name in ("status", "message")}

    def done(self, state):
        return state["status"] == "PASS"

    def broken(self, state):
        return state["message"] if state["status"] == "ERROR" else None

    def faults(self):
        return []  # the original knows none, and Notepad may be closed

    def results(self):
        return {"os_omni": f"{self._said['status']}: {self._said['message']}"}
