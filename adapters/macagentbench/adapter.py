"""MacAgentBench (arXiv 2606.22557): work with the applications of macOS, much of it within reach of a command line. 676
files, which are 169 tasks in four wordings each. Those that tide's machine has the applications and the files for."""

from __future__ import annotations

import ast
import json
import re
import sys
from collections.abc import Iterator
from pathlib import Path

import mac_task
from kit import Git, TaskFolder
from macagentbench.on_this_mac import environment as original_environment
from macagentbench.tools import Tools

SOURCES = (
    Git("https://github.com/JetAstra/MacAgentBench", "65632d1479bfb3aa1d2d3e292628f94d1743808f"),
    Tools(),
)
HERE = Path(__file__).parent
STEPS = 50  # max_steps in its batch_run.py
TOOLS = "/private/var/tide/tools.tar.xz"
# The home folder of the original's user, in tasks and answers.
THEIR_USER = "pipiwu"
FOLDER = "/private/var/tide/checks"  # as in mac_checks.py

APPLICATION = "an application that the machine has not got"
PROGRAM = "a program of the command line that the machine has not got"
ONLY_THERE = "something that is only in the original's machine"
CLOCK = "its check closes and opens the Clock and reads it by position; right answers get 0 (arXiv 2608.02352, D.4)"
# What is left out by the file of the original's evaluators/getter that its check comes from.
CHECKS_LEFT_OUT = {
    "clock": CLOCK,
    "keynote": APPLICATION, "numbers": APPLICATION, "pages": APPLICATION, "vscode": APPLICATION,
    "new_obsidian": APPLICATION,
    "new_blogwatcher": PROGRAM, "new_clawhub": PROGRAM, "new_gifgrep": PROGRAM, "new_github": PROGRAM,
    "new_himalaya": PROGRAM, "new_sherpa_onnx_tts": PROGRAM, "new_songsee": PROGRAM, "new_tmux": PROGRAM,
    "new_video_frames": PROGRAM, "new_whisper": PROGRAM,
    "new_weather": "compares with the forecast of one service, which the task does not name",
}  # fmt: skip
# And by a single check.
CHECK_LEFT_OUT = {
    "terminal_check_package_in_conda_env": PROGRAM,
    "safari_check_steam_cart_contains_top_items": "needs a Safari that takes JavaScript from AppleScript",
    "new_apple_notes_check_file_contains_all_note_titles": ONLY_THERE,
    "new_reminders_check_file_contains_overdue_titles": ONLY_THERE,
    "reminders_check_all_completed_with_expected_items": ONLY_THERE,
    "new_apple_notes_check_export_contains_note_title": "looks for a folder that the task does not tell",
}
# And single tasks, all four wordings or one.
LEFT_OUT = {
    "finder/2": ONLY_THERE,
    "multi_app/finder_multi_1": ONLY_THERE,
    "multi_app/finder_multi_2": ONLY_THERE,
    "multi_app/reminders_multi_4": ONLY_THERE,
    "multi_app/notes_multi_5": "the right answer is that of the original's machine, such as macOS 26.3",
    "multi_app/reminders_multi_5_2": "the right answer is that of the original's machine",
    "multi_app/reminders_multi_5_3": PROGRAM,
    "multi_app/reminders_multi_5_4": PROGRAM,
    "multi_app/terminal_multi_5": PROGRAM,
    "safari/1": "a Safari that is new has no such setting stored, which its check takes for switched off",
    "new_peekaboo/9": "asks for an annotated picture and takes any",
}
# The files whose checks run memo, macnotesapp or remindctl on the machine.
BY_TOOLS = {"notes", "new_apple_notes", "new_reminders"}
GRADE = '''"""MacAgentBench's own evaluation (original/), once, when the agent has finished."""

import runpy
from datetime import date
from pathlib import Path

HERE = Path(__file__).parent
CHECKS = runpy.run_path(str(HERE / "mac_checks.py"))["Checks"]
ENVIRONMENT = runpy.run_path(str(HERE / "on_this_mac.py"))["environment"]
NEXT_WEEK = {next_week}  # whether a check asks for a day in the week with the next number


class MacAgentBench(CHECKS):
    given = "PYTHONPATH=/private/var/tide/checks/python"
    verdict = False  # when a person gives it up, nobody looks

    def judged(self):
        self.verdict = ENVIRONMENT(HERE / "original", self.told, self.answer, HERE / "case.json").evaluate_task()
        return bool(self.verdict)

    def score(self):
        return min(1.0, float(self.verdict))  # of the parts, where the task has some

    def results(self):
        return {{part.name: part.score for part in getattr(self.verdict, "components", ())}}

    def broken(self, state):
        # The original adds 1 to the number of the week, and no year has a week after its last.
        year, week, _ = date.today().isocalendar()
        if NEXT_WEEK and week == date(year, 12, 28).isocalendar().week:
            return "In the last week of a year no day can pass for 'next week' in the original's check"
'''


def tasks(bench: Path, tools: Path) -> Iterator[TaskFolder]:
    getters = files_of_getters(bench)
    for file in sorted((bench / "tasks").glob("*/*.json"), key=_in_order):
        task = json.loads(file.read_text().replace(THEIR_USER, Path(mac_task.USER).name))
        if why_not(file, task, getters) is None:
            yield folder(file, task, bench, tools, getters)


def _in_order(file: Path) -> list:
    parts = re.split(r"[/_.]", f"{file.parent.name}/{file.name}")
    return [int(part) if part.isdigit() else part for part in parts]


def files_of_getters(bench: Path) -> dict[str, str]:
    """For each check the file of evaluators/getter it is in."""
    tree = ast.parse((bench / "evaluators/getter/__init__.py").read_text())
    return {
        name.name: node.module
        for node in tree.body
        if isinstance(node, ast.ImportFrom)
        for name in node.names
    }


def checks_of(task: dict) -> set[str]:
    parts = task.get("scoring_components", ())
    return {*task["evaluator"]["func"], *(part["func"] for part in parts)}


def why_not(file: Path, task: dict, getters: dict[str, str]) -> str | None:
    """Why it is left out; None for one that is taken."""
    whole = f"{file.parent.name}/{file.stem}"
    for name in (whole, whole.rpartition("_")[0]):
        if name in LEFT_OUT:
            return LEFT_OUT[name]
    for check in sorted(checks_of(task)):
        if reason := CHECK_LEFT_OUT.get(check) or CHECKS_LEFT_OUT.get(getters[check]):
            return reason
    return None


def _lines_of(step: dict, bench: Path) -> list[str]:
    if step["type"] == "cmd":
        return step["parameters"]["command"]
    said = []  # by one of the original's functions, which runs an AppleScript
    noted = original_environment(bench, lambda line: said.append(line) or "")
    getattr(sys.modules["utils.basic"], step["type"])(noted, **step["parameters"])
    return said


def set_up(task: dict, bench: Path) -> tuple[list[dict], list[str]]:
    """What its config does: the windows it opens, the front one first, and the other shell lines. AppleScript for an
    application whose window is open by then belongs to that window."""
    lines = [line for step in task["config"] for line in _lines_of(step, bench)]
    windows, scripts, others = {}, {}, []
    for line in lines:
        app, page = mac_task.opened(line)
        script = re.fullmatch(r"""osascript -e 'tell application "([\w ]+)" to (.*)'""", line)
        if script and script[1] in windows:
            app = script[1]
            scripts.setdefault(app, []).append(f'tell application "{app}" to {script[2]}')
            if script[2] == "activate":
                windows[app] = windows.pop(app)  # in front now
        elif app:
            windows.pop(app, None)
            windows[app] = mac_task.window(app, **({"open": page} if page else {}))
        else:
            others.append(line)
    for app, said in scripts.items():
        windows[app] = mac_task.window(app, script="\n".join(said))
    return [*windows.values()][::-1], others


def folder(file: Path, task: dict, bench: Path, tools: Path, getters: dict[str, str]) -> TaskFolder:
    windows, lines = set_up(task, bench)
    checks = checks_of(task)
    files = {}
    if {getters[check] for check in checks} & BY_TOOLS or "remindctl" in "\n".join(lines):
        files = {"tools.tar.xz": TOOLS}
        lines = [
            f"mkdir -p {FOLDER} && tar -xJf {TOOLS} -C {FOLDER}",
            *(f"export PATH={FOLDER}:$PATH; {line}" for line in lines),
        ]
    desktop, environment = mac_task.desktop(lines, windows, may_fail=False)
    number, wording = file.stem.rsplit("_", 1)
    category = file.parent.name
    whole = f"{category}/{file.stem}"
    chinese = task.get("instruction_zh")  # four tasks have it
    return TaskFolder(
        name=(file.stem if category == "multi_app" else whole.replace("/", "_")).replace("_", "-"),
        say=mac_task.sentence(task["instruction"], STEPS),
        translations={"zh": {"right": chinese.strip()}} if chinese else {},
        grade=GRADE.format(next_week="reminders_check_work_due_next_week" in checks),
        desktop=desktop | {"files": files},
        environment={**environment, **dict.fromkeys(files, tools)},
        tests={
            "mac_checks.py": mac_task.CHECKS,
            "on_this_mac.py": HERE / "on_this_mac.py",
            "case.json": json.dumps(task, ensure_ascii=False, indent=2),
            "original/controllers/env.py": bench / "controllers/env.py",
            "original/utils/basic.py": bench / "utils/basic.py",
            "original/evaluators": bench / "evaluators",
        },
        default=wording == "1",
        origin={
            "id": whole,
            "task": f"{category}/{number}",
            "wording": int(wording),
            "partial_marks": bool(task.get("scoring_components")),
        },
    )
