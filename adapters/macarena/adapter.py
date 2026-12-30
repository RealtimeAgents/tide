"""MacArena (arXiv 2606.06560): ordinary work on macOS. Of its own 49 tasks those that tide's machine has the applications
for; the other 372 are ported from OSWorld and macOSWorld."""

from __future__ import annotations

import ast
import json
from collections.abc import Iterator
from pathlib import Path

import mac_task
from kit import Git, TaskFolder

SOURCES = (Git("https://github.com/MacPaw/MacArena", "dcdc7d366da12641578ab90f085d69db91651c58"),)
STEPS = 15  # --max_steps in its readme

# Tasks that are left out one by one, by the beginning of their id.
LEFT_OUT = {
    # Scored wrongly: https://github.com/MacPaw/MacArena/issues/3
    "77c3a6df": "nothing done passes: only looks whether ~/Movies is there",
    "6b2f9a53": "any file of that name passes: its grade has a syntax error, whose text contains True",
    "450f6f33": "asks to merge contacts and looks for a website blocker",
    "d2b53cf2": "asks for a file on the Desktop and looks in Documents",
    "5649b5ef": "looks for the plugin in a folder Obsidian does not use",
    "881123b1": "asks to resize the images in one folder and looks in another",
    "7b655b3b": "deletes the document it has just brought",
    "dcd13aac": "the archive is not where the task says",
    "89d5a9b2": "the images are never fetched: a path without quotes",
    "554ef923": "asks to export all contacts, and there are none",
    # Found here.
    "2131d094": "looks for names of the archive and the shortcut that the task does not tell",
    "2a7bdd6e": "needs pdftotext, or PyPDF2 in a line of Python that has a syntax error: never passes without the first",
    "d012561d": "needs the Python package PIL on the machine",
    "385645e8": "macOS 26 has no wallpaper called Ventura",
}
GRADE = '''"""MacArena's own line and the method of its environment that judges by it, asked once, when the agent has finished."""

import runpy
from pathlib import Path

CHECKS = runpy.run_path(str(Path(__file__).with_name("mac_checks.py")))["Checks"]
EVALUATE = runpy.run_path(str(Path(__file__).with_name("evaluate.py")))["_macosworld_evaluate"]
EVALUATE.__globals__["print"] = lambda *_: None  # it shows every line and answer
# With the marks it gives.
LINES = {lines}


class MacArena(CHECKS):
    shell = "/bin/bash"
    delay_s = {delay_s}
    asks = " ".join(line for line, *_ in LINES)

    # What the method finds in the original's environment.
    evaluator = LINES
    controller = property(lambda self: self)

    def run_bash_script(self, script):
        return {{"status": "success", "output": self.answer(script)}}

    def judged(self):
        return EVALUATE(self) == 1
'''


def tasks(bench: Path) -> Iterator[TaskFolder]:
    for file in sorted((bench / "evaluation_examples/macarena").glob("*/*.json")):
        task = json.loads(file.read_text())
        if why_not(task) is None:
            yield folder(file.parent.name, task, bench)


def why_not(task: dict) -> str | None:
    """Why it is left out; None for one that is taken."""
    if reason := LEFT_OUT.get(task["id"][:8]):
        return reason
    if mac_task.LACKING & set(task["related_apps"]):
        return "an application that the machine has not got"
    return None


def folder(category: str, task: dict, bench: Path) -> TaskFolder:
    desktop, environment = mac_task.desktop([task["pre_command"]], [], "/bin/sh")
    return TaskFolder(
        name=f"{category.replace('_', '-')}-{task['id'][:8]}",
        say=mac_task.sentence(task["instruction"], STEPS),
        grade=GRADE.format(
            lines=repr([tuple(one) for one in task["evaluator"]]),
            delay_s=task["before_grading_delay_seconds"],
        ),
        desktop=desktop,
        environment=environment,
        tests={"mac_checks.py": mac_task.CHECKS, "evaluate.py": evaluate(bench)},
        origin={"id": task["id"], "category": category},
    )


def evaluate(bench: Path) -> str:
    """The one method of desktop_env.py that judges these tasks, as it stands there. The rest of that file needs the
    original's whole environment."""
    text = (bench / "desktop_env/desktop_env.py").read_text()
    [method] = [
        node
        for node in ast.walk(ast.parse(text))
        if isinstance(node, ast.FunctionDef) and node.name == "_macosworld_evaluate"
    ]
    lines = text.splitlines()[method.lineno - 1 : method.end_lineno]
    head = '"""From desktop_env/desktop_env.py of MacArena, unchanged."""\n\n\n'
    return head + "\n".join(line.removeprefix("    ") for line in lines) + "\n"
