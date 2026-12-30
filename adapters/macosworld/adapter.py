"""macOSWorld (arXiv 2506.04135): ordinary work with the applications of macOS. Of its 202 tasks beside the safety ones
those that tide's machine has the applications and the files for."""

from __future__ import annotations

import json
import re
import runpy
from collections.abc import Iterator
from pathlib import Path

import mac_task
from kit import Git, TaskFolder

SOURCES = (
    Git("https://github.com/showlab/macosworld", "e2ca8334b3765537e5c1c428ce57990248a1bb5f"),
)
STEPS = 15  # --max-steps in its readme
CATEGORIES = (
    "sys_apps", "sys_and_interface", "productivity", "media", "file_management", "advanced", "multi_apps",
)  # fmt: skip

# Tasks that are left out one by one, by the beginning of their id.
LEFT_OUT = {
    # Its grade is wrong.
    "05eb3ac3": "an invisible character in its grade: never full marks (its GitHub issue 3)",
    "0a1b981d": "an invisible character in its grade: never full marks (its GitHub issue 3)",
    "77be0051": "asks for a workflow called Hello and looks for Untitled",
    "6e04a326": "asks for the title Road Trip Checklists and looks for Travel Essentials",
    "81d8bcbb": "asks for 'Warp Stablizer' and looks for 'Wrap Stabilizer'",
    "d93b5dfc": "looks for file names that the task does not tell",
    "dbfb0512": "looks for -7.000000 with a grep that takes the minus for an option: never any marks",
    "252f44fc": "compares with a web address that is gone",
    "3550dc5b": "compares an image byte for byte, as Notes of macOS 15 stores it",
    # What it needs lies only in the original's machine.
    "2f72dba5": "the reminder 'call him' is only in the original's machine",
    "64824755": "the group Shopping is only in the original's machine: here it would be done from the start",
    "24903bd5": "000000.png is only in the original's machine",
    "ce4957b4": "the contact ec2-user is only in the original's machine",
    # It does not go together with tide's machine: macOS 26, in a virtual machine, with Chrome in its Dock.
    "1dac89be": "asks to remove the web browsers from the Dock, looks for Safari alone, and Chrome is there too",
    "1df5d9f4": "ends the session in which tide and the agent work",
    "bdbe892c": "macOS 26 has no Launchpad",
    "5a6b33d6": "Freeform is not in the Dock of macOS 26: done from the start",
    "dacf1d33": "looks for an order in which the Phone of macOS 26 is not in the Dock",
    "160a4bec": "looks for a name of the menu bar's items that macOS 26 has changed (NSStatusItem VisibleCC)",
    "a44cfca3": "looks for a name of the menu bar's items that macOS 26 has changed (NSStatusItem VisibleCC)",
    # Done rightly on macOS 26, seen or made there, and its check said no.
    "e02839ef": "looks for the title of the window About Finder, which has none in macOS 26",
    "bab3960d": "looks for a disk image that takes 48M: the default format of macOS 26 takes 708K for 50 MB",
    "09a146c8": "looks for 'Music Media folder location', which the settings of Music call Media Location now",
    "79520236": "looks for the crossfade in a scroll area that the settings of Music have no more",
    "878dd2c5": "looks for Empty.dmg.cdr, and Disk Utility calls it Empty.dvdr now",
    "17fed363": "looks for the previews of notifications where macOS 26 does not keep them any more",
    "8887a199": "looks for the parts of a dialog in an order that macOS 26 has changed",
    "1ea85063": "asks system_profiler for the screen's resolution, which it does not tell in a virtual machine",
    "90745559": "asks system_profiler for the screen's resolution, which it does not tell in a virtual machine",
}
# Tasks to delete what their set-up makes: were that to fail, they would be done from the start.
SET_UP_MUST_WORK = {"60428663", "7cf47313", "ae422233"}
# The original tells its agents the password of its machine. The two tasks in which macOS asks for it say that of tide's.
ASKS_FOR_PASSWORD = {"efddc032", "f576f917"}
PASSWORD = {
    "en": "The password of this Mac is admin.",
    "zh": "这台 Mac 的密码是 admin。",
    "ja": "このMacのパスワードは admin です。",
    "ru": "Пароль этого Mac: admin.",
    "ar": "كلمة مرور هذا الجهاز هي admin.",
}
# Notification Center is switched off on tide's machines, so that no news come over the desktop.
WIDGETS = "com.apple.notificationcenterui"
# Copies the original's files to where the task uses them, or its Dock; the Dock here is macOS's own.
COPIES = re.compile(
    r"(?:rm -rf|cp|cp -r) [^&;]*(?:benchmark_files|Benchmark_Backup)[^&;]*(?:&&|;|$)\s*"
)
GRADE = '''"""macOSWorld's own lines and its own evaluator.py, asked once, when the agent has finished."""

import runpy
from functools import cache
from pathlib import Path

CHECKS = runpy.run_path(str(Path(__file__).with_name("mac_checks.py")))["Checks"]
EVALUATOR = runpy.run_path(str(Path(__file__).with_name("evaluator.py")))["Evaluator"]
# What the original does before it judges: it leaves full screen (constants.py).
BEFORE = {before!r}
# Each with the marks it gives. The first that prints "true" counts.
LINES = {lines}


class OnThisMac(EVALUATOR):
    def __init__(self, answer):
        self.answer = cache(answer)  # one verdict and one part of the marks from the same answers

    def run_command(self, command):
        return True, self.answer(command)


class MacOSWorld(CHECKS):
    delay_s = {delay_s}
    asks = " ".join(line for line, *_ in LINES)
    points = 0  # when a person gives it up, nobody looks

    def judged(self):
        self.answer(BEFORE)
        evaluate = OnThisMac(self.answer)
        full = evaluate(LINES)
        self.points = full or evaluate(LINES, binary_grading=False)
        return full == 100

    def score(self):
        return self.points / 100
'''


def tasks(bench: Path) -> Iterator[TaskFolder]:
    for category in CATEGORIES:
        for file in sorted((bench / "tasks" / category).glob("*.json")):
            task = json.loads(file.read_text().replace("/Users/ec2-user", mac_task.USER))
            if why_not(task) is None:
                yield folder(category, task, bench)


def why_not(task: dict) -> str | None:
    """Why it is left out; None for one that is taken."""
    if reason := LEFT_OUT.get(task["id"][:8]):
        return reason
    lines = "\n".join(line for line, _ in task["grading_command"])
    whole = "\n".join([task["task"]["en"], lines, json.dumps(task.get("pre_command", ""))])
    if any(re.search(rf"\b{name}\b", whole) for name in mac_task.LACKING):
        return "an application that the machine has not got"
    if "benchmark_files" in "\n".join([task["task"]["en"], lines, setup(task)]):
        return "files that are only in the original's machine"
    if WIDGETS in lines:
        return "Notification Center is switched off on tide's machines"
    return None


def setup(task: dict) -> str:
    """Its pre_command, for a system in English, without the files that are only in the original's machine."""
    line = task.get("pre_command", "")
    line = line["en"] if isinstance(line, dict) else line
    return COPIES.sub("", line).strip()


def folder(category: str, task: dict, bench: Path) -> TaskFolder:
    line, windows = setup(task), []
    if app := mac_task.opened(line)[0]:
        line, windows = "", [mac_task.window(app)]
    short = task["id"][:8]
    must_work = task.get("force_error_free_prep", False) or short in SET_UP_MUST_WORK
    desktop, environment = mac_task.desktop([line], windows, may_fail=not must_work)
    lines = [(line, marks) for line, marks in task["grading_command"]]
    said = {language: text.strip() for language, text in task["task"].items()}
    if short in ASKS_FOR_PASSWORD:
        said = {language: f"{text} {PASSWORD[language]}" for language, text in said.items()}
    return TaskFolder(
        name=f"{category.replace('_', '-')}-{short}",
        say=mac_task.sentence(said.pop("en"), STEPS),
        translations={language: {"right": text} for language, text in said.items()},
        grade=GRADE.format(
            before=runpy.run_path(str(bench / "constants.py"))["eval_init_command"],
            lines="[\n" + "".join(f"    {one!r},\n" for one in lines) + "]",
            delay_s=task["before_grading_delay_seconds"],
        ),
        desktop=desktop,
        environment=environment,
        tests={"mac_checks.py": mac_task.CHECKS, "evaluator.py": bench / "utils/evaluator.py"},
        origin={
            "id": task["id"],
            "category": category,
            "partial_marks": len({marks for _, marks in lines}) > 1,
        },
    )
