"""DynaCU-Bench (arXiv 2606.29472): web pages that change by themselves, such as a dashboard, a slide show, a
message that is gone after four seconds. Of its 100 dynamic tasks those that the page itself judges and that
nobody has to speak in; those that take hearing only with --sound."""

from __future__ import annotations

import hashlib
import json
import os
import re
import runpy
import subprocess
import sys
from collections.abc import Iterator
from functools import partial
from pathlib import Path

from kit import CACHE, Git, TaskFolder

SOURCES = (Git("https://github.com/19PINE-AI/aoi", "5ee56ceee768fe6a3f3cfa9aaab6c81dfa31407d"),)
HERE = Path(__file__).parent
# Pages that let a task pass without what it asks for: written only with --all. J-H1 does by its size here.
GIVEN_AWAY = {
    "D-H1": "The answer field shows the answer from the start, as its example: e.g. $847.92",
    "E-E2": "The answer field shows the answer as its example: e.g. 142.50",
    "J-H1": "On a page of tide's height one click on the lowest platform lasts for the 30 seconds",
    "E-E3": "The freeze warning counts at any time, also before a sensor is cold",
}
# What holds in a page once nothing the agent does can make its result right any more. Pages that say
# nothing of it, such as one whose server was red and is green again, are played until the time is up.
LOST = {
    "E-E1": "getTaskResult() === 'alert_wrong_time'",  # the button takes one click
    "E-H1": "document.querySelector('.server-tile.expired') !== null",
    "E-M3": "getTaskResult() === 'flip_wrong_time'",  # one click, too
    "F-E2": "getTaskResult() === 'cookies_dismissed'",
    "F-M1": "getTaskResult() === 'session_expired'",
    "J-H1": "startTime > 0 && !gameActive && !survived",
    "J-H2": "document.getElementById('status').textContent === 'Game over'",
    "J-M1": "document.getElementById('status').textContent === 'Game over'",
    "J-M3": "clickSequence.slice(0, 5).some((number, at) => number !== at + 1)",
}
# The original reads the page after each action, with the whole answer typed. Here it is read four times
# a second, so a result has to stay: a 2 on the way to 25 is no answer. And J-H1, which goes on counting
# after a fall, says survived_30s for one second then, too.
HOLD_S = 2
GRADE = '''"""The page says itself how the task stands: DynaCU-Bench's own check, on its own page."""

from tide.tasks import Grade

DONE = {done!r}
STATE = "({{result: getTaskResult(), lost: {lost}}})"


class DynaCU(Grade):
    def heard(self, line):
        self.server.ask("/heard", {{}})

    def look(self):
        page = self.chrome.page_at(self.server.page)
        return page and self.chrome.read(page, STATE) or {{"result": None, "lost": False}}

    def done(self, state):
        return state["result"] == DONE

    def lost(self, state):
        return "The page lets nobody finish it any more" if state["lost"] else None
'''


# The original's own voice for its pages, whose own speech no Chrome without a desktop has either: aoi's
# TTSEngine, Microsoft's online service. It gets nothing but the sentences of these public pages.
VOICE, EDGE_TTS = "en-US-GuyNeural", "edge-tts==7.4.3"
SPEAKS = (HERE / "voice.js").read_text()


def sentences(page: str) -> list[str]:
    """What the page may say with speechSynthesis: all are written out in its scripts. A few that it only
    shows are among them."""
    if "SpeechSynthesisUtterance" not in page:
        return []
    scripts = "\n".join(re.findall(r"(?s)<script>(.*?)</script>", page))
    texts = re.findall(r'"((?:[^"\\\n]|\\.)*)"|\'((?:[^\'\\\n]|\\.)*)\'', scripts)
    said = [json.loads(f'"{one}"') if one else other for one, other in texts]
    return [*dict.fromkeys(text for text in said if re.match(r"[A-Z].* .*([.?!]|critical)$", text))]


def spoken(text: str) -> Path:
    """The sound of ``text``, made at its first use."""
    file = CACHE / f"speech-{VOICE}" / f"{hashlib.sha256(text.encode()).hexdigest()[:16]}.mp3"
    if not file.exists():
        file.parent.mkdir(parents=True, exist_ok=True)
        making = file.with_suffix(f".{os.getpid()}")
        words = ["--voice", VOICE, "--text", text, "--write-media", str(making)]
        subprocess.run(
            ["uvx", "--from", EDGE_TTS, "edge-tts", *words], check=True, capture_output=True
        )
        making.rename(file)
    return file


def tasks(bench: Path) -> Iterator[TaskFolder]:
    # Its dataclasses look their module up by its name.
    module = sys.modules.setdefault("tasks_v3", type(sys)("tasks_v3"))
    vars(module).update(runpy.run_path(str(bench / "dynacubench/tasks_v3.py"), run_name="tasks_v3"))
    for category in "ABCDEFGHIJ":
        for task in getattr(module, f"_cat_{category.lower()}")():
            page = bench / "benchmark_env/html_tasks" / task.html_file
            source = page.read_text(encoding="utf-8")
            if task.eval_type.value != "dom" or "SpeechRecognition" in source:
                continue
            speech = {
                text: (f"speech/{number}.mp3", partial(spoken, text))
                for number, text in enumerate(sentences(source))
            }
            sounds = json.dumps({text: f"/{file}" for text, (file, _) in speech.items()})
            name = page.stem.lower().replace("_", "-")
            plays = HERE / "plays" / f"{name}.py"
            yield TaskFolder(
                name=name,
                say=[
                    {
                        "id": "done",
                        "text": task.instruction,
                        "limit_s": task.duration_s,
                        "hold_s": HOLD_S,
                    }
                ],
                grade=GRADE.format(
                    done=task.dom_success_value, lost=LOST.get(task.task_id, "false")
                ),
                desktop={
                    "serve": {
                        "command": ["python3", "held_page.py", "site", page.name],
                        "begin": "/begin",
                    }
                },
                environment={
                    "held_page.py": HERE.parent / "held_page.py",
                    f"site/{page.name}": page,
                    **{f"site/{file}": sound for file, sound in speech.values()},
                    **({"prelude.js": f"const SOUNDS = {sounds};\n{SPEAKS}"} if speech else {}),
                },
                tests={"plays.py": plays} if plays.exists() else {},
                tide={"observations": ["screenshot"]},
                default=task.task_id not in GIVEN_AWAY,
                sound=any(axis.value == "audio" for axis in task.axes),
                origin={"id": task.task_id, "difficulty": task.difficulty.value},
            )
