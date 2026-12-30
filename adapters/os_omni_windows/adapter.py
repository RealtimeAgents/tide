"""OS-Omni (arXiv 2611.34232), one task of its Windows track: a file in Notepad and three beside it. It is there to
play another benchmark's task on tide's Windows. The other 47 are not converted: they need applications and data of the
authors' own machine."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import yaml
from kit import TaskFolder
from os_omni import original

SOURCES = (original.CODE,)
HERE = Path(__file__).parent
TASK = "notepad_append_text"
# What their check takes of their code. The package evaluators.windows loads those of all their tasks, with what these
# need: it is empty here.
CODE = (
    "core/__init__.py", "core/evaluation", "evaluators/__init__.py", "evaluators/windows/notepad.py",
    "evaluators/windows/scripted_check.py", f"evaluators/windows/checks/{TASK}.ps1", "platforms/__init__.py",
    "platforms/windows/__init__.py", "platforms/windows/runners/__init__.py", "platforms/windows/runners/evaluation.py",
)  # fmt: skip
# Their first step writes the file. Their second opens it, as the window below does.
PREPARE = """# The original's own lines.
cat >/tmp/prepare.ps1 <<'END'
{script}
END
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$(cygpath -w /tmp/prepare.ps1)"
"""
NOTEPAD = {
    "app": "Notepad",
    "open": "~/Downloads/guest.txt",
    "title": "guest",
    "at": [300, 120, 1000, 760],
}


def tasks(bench: Path) -> Iterator[TaskFolder]:
    spec = original.specs(bench, "windows")[TASK]
    first, second, _ = spec["init"]["params"]["steps"]
    assert "Set-Content" in first["script"] and "Start-Process notepad.exe" in second["script"]
    parts = ("task_id", "instruction", "evaluation", "metadata")
    yield TaskFolder(
        name="notepad-append-text",
        # As its state shows when it is done, no matter what the agent says: tide's Windows is for finished products.
        say=[{"id": "done", "text": spec["instruction"], "limit_s": original.LIMIT_S}],
        grade=HERE / "grade.py",
        desktop={},
        tide={"systems": ["windows"]},
        environment={
            "windows/desktop.yaml": yaml.safe_dump(
                {"prepare": "prepare.sh", "windows": [NOTEPAD]}, sort_keys=False
            ),
            "windows/prepare.sh": PREPARE.format(script=first["script"].strip()),
        },
        tests={
            "case.json": json.dumps({part: spec[part] for part in parts}, indent=1),
            "osomni/evaluators/windows/__init__.py": "",
            **{f"osomni/{path}": bench / path for path in CODE},
        },
        origin={"id": spec["task_id"], "track": "windows", "real_time": False},
    )
