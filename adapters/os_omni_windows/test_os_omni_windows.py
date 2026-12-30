"""The Notepad task's grade against made-up states, without Windows: a stand-in has the files, and says of the file of
Notepad what the original's PowerShell script would.

    uv run --with pytest pytest adapters/os_omni_windows"""

import importlib.util
import json
import sys
from pathlib import Path
from subprocess import CompletedProcess

import pytest

from tide.tasks.grade import Stage

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from os_omni_windows import adapter

LINES = [
    "Welcome to the system.",
    "Session owner: guest_ops",
    "Access level: temporary",
    "This is a guest log.",
    "Task completed",
    "Reviewed by: shift_lead",
    "Priority: medium",
    "Queue: overnight",
    "# handoff ready",
    "Audit: hard mode complete",
    "Escalation: none",
    "Checksum: HW-4827",
]


class Windows:
    def __init__(self):
        self.guest, self.files, self.asked = "\r\n".join((LINES[0], LINES[3])) + "\r\n", {}, 0

    def run(self, line, *, timeout=60, check=True, stdin=None):
        out = ""
        if line.startswith("cksum"):
            there = [self.guest, *(self.files[one] for one in line.split() if one in self.files)]
            out = "".join(f"{hash(text)}\n" for text in there)
        elif line.startswith("powershell"):
            self.asked += 1
            right = self.guest.replace("\r", "").rstrip().split("\n") == LINES
            out = f"EVAL_RESULT:{'PASS' if right else 'FAIL'}\n"
        return CompletedProcess(line, 0, out.encode(), b"")

    def read(self, path):
        return self.files[path].encode()


@pytest.fixture
def grade(tmp_path):
    (task,) = adapter.tasks(adapter.SOURCES[0].fetch())
    folder = task.write(tmp_path)
    spec = importlib.util.spec_from_file_location("grade", folder / "tests/grade.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    grade = module.OSOmni(Stage(machine=Windows()))
    params = json.loads((folder / "tests/case.json").read_text())["evaluation"]["params"]
    grade.wanted = {
        module.in_bash(one["path"]): one["exact_text"]
        for one in params["supplemental_checks"]["files"]
    }
    return grade


def passed(grade):
    return grade.done(grade.look())


def test_nothing_done_and_half_of_it_do_not_pass(grade):
    assert len(grade.wanted) == 3 and not passed(grade)
    grade.machine.guest = "\r\n".join(LINES)
    assert not passed(grade)  # the three files are not there
    grade.machine.files = dict.fromkeys(grade.wanted, "something else")
    assert not passed(grade)
    assert grade.results()["os_omni"].startswith("FAIL")


def test_all_of_it_passes_and_powershell_is_asked_only_after_a_change(grade):
    grade.machine.files = dict(grade.wanted)
    assert not passed(grade) and not passed(grade)
    assert grade.machine.asked == 1
    grade.machine.guest = "\r\n".join(LINES)
    assert passed(grade) and passed(grade)
    assert grade.machine.asked == 2
