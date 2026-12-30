# /// script
# requires-python = ">=3.12,<3.13"
# dependencies = [
#   "beautifulsoup4", "borb<3", "chardet", "cssselect", "fastdtw", "formulas", "gymnasium~=0.28.1", "icalendar>=6.3,<8",
#   "ImageHash", "imageio-ffmpeg==0.6.0", "json_repair", "librosa", "lxml", "mutagen", "numpy<2", "odfpy", "openai",
#   "opencv-python-headless~=4.8.1.78", "openpyxl", "pandas", "pdfplumber", "Pillow~=11.0", "playwright",
#   "psutil", "pyacoustid", "pydrive", "pymupdf", "pypdf", "PyPDF2", "pytesseract", "python-docx", "python-dotenv",
#   "python-gitlab>=4.5", "python-pptx", "pytz", "PyYAML", "rapidfuzz", "recurring-ical-events>=3.8,<4",
#   "requests~=2.31", "requests-toolbelt~=1.0", "scikit-image", "scipy", "setuptools<81", "tldextract",
#   "websocket-client", "websockets", "xmltodict",
# ]
# ///
"""OSWorld 2.1's own setup and check of one task, on a machine where its guest server runs. It lives in an
environment of its own, as it needs packages that tide does not have.

grade.py starts it in the folder that holds the task (task.py), the original's code (desktop_env) and the task's files
(files), with the machine's ports as JSON, and writes it one word a line, which it answers with a line of JSON:

    set_up           makes the desktop: {"say": [...]}, the user's sentences, as some tasks make up an account anew
    done, or fail    when the agent has said that it cannot be done: {"score": 0.5, "details": {...}}. In a task of
                     several parts that is the score until now, with "part", whether this one is done, and "why_over",
                     why the original stops here, or null
    next             makes the desktop for the next part: {}

or with {"error": "..."}.

    judge.py --about FILE...     what each task's file says of itself, as JSON: adapter.py asks that
"""

import importlib.util
import json
import logging
import os
import re
import socket
import sys
import tempfile
import traceback
import types
import warnings
from collections import deque
from contextlib import contextmanager
from pathlib import Path

HERE = Path.cwd()  # the task's folder; this file lies in one place for all tasks (one_script.py)
os.environ["PYTHON_DOTENV_DISABLED"] = "1"  # the original would load a .env of whoever runs this
os.environ.setdefault("WEBSITE_HOST_SUFFIX", "localhost:8480")  # websites.py
os.environ["OSWORLD_FILE_BASE_URL"] = str(HERE / "files")
os.environ.setdefault("GITLAB_URL", "http://gitlab.localhost:8480")  # websites.py --gitlab
if "--about" in sys.argv:  # two tasks' files are not read without one
    os.environ.setdefault("GITLAB_PRIVATE_TOKEN", "none")
IMPORTS_TORCH = r"(?m)^\s*import torch$"
warnings.simplefilter("ignore")  # of its packages, about their own
sys.modules["easyocr"] = types.ModuleType("easyocr")  # it brings PyTorch, and is loaded for all

_ASKED = socket.getaddrinfo


def _with_localhost(host, *more, **named):
    """The websites have names such as mailhub.localhost, which browsers take for this computer and Python does not."""
    ours = isinstance(host, str) and host.endswith(".localhost")
    return _ASKED("127.0.0.1" if ours else host, *more, **named)


socket.getaddrinfo = _with_localhost
if "--about" not in sys.argv:
    sys.path.insert(0, str(HERE))

PASSWORD = "osworld-public-evaluation"  # of the user of the authors' image
# What the original's agents are told beside the task (mm_agents/prompts.py).
SUDO = f"My computer's password is '{PASSWORD}', feel free to use it when you need sudo rights."


def parts(task) -> list[dict]:
    """The parts of a task that is judged after each of them, as the authors describe them. Most have none."""
    return task.get_phases() if hasattr(type(task), "get_phases") else []


def sentences(task) -> list[str]:
    """What the user says, a sentence for each part. A task is a dict, whose attributes are its class's: what it made
    up for itself is in the dict."""
    first, *more = [part["instruction"].strip() for part in parts(task)] or [
        task["instruction"].strip()
    ]
    return [f"{first}\n\n{SUDO}", *more]


def loaded(file: Path) -> dict:
    """The task that a file of the authors' defines."""
    from desktop_env.task_base import BaseTask

    spec = importlib.util.spec_from_file_location(file.stem, file)
    module = importlib.util.module_from_spec(spec)
    sys.modules[file.stem] = module
    spec.loader.exec_module(module)
    # As the original's task_loader.py finds it. Some files have the class by two names.
    (made,) = {
        one
        for one in vars(module).values()
        if isinstance(one, type) and issubclass(one, BaseTask) and one.__module__ == file.stem
    }
    return made()


@contextmanager
def noted():
    """The last lines that the task's own file logs meanwhile."""
    lines = deque(maxlen=50)

    class Keep(logging.Handler):
        def emit(self, record):
            if record.pathname == str(HERE / "task.py"):
                lines.append(record.getMessage()[:1000])

    root, keep = logging.getLogger(), Keep(logging.INFO)
    before = root.level
    root.addHandler(keep)
    root.setLevel(logging.INFO)
    kept = []
    try:
        yield kept
    finally:
        kept.extend(lines)
        root.setLevel(before)
        root.removeHandler(keep)


def judge(task: dict, ports: dict[str, int], work: Path):
    from desktop_env.controllers.python import PythonController
    from desktop_env.controllers.setup import SetupController
    from desktop_env.desktop_env import DesktopEnv

    class Judge(DesktopEnv):
        """The original's environment without what starts a computer and gives an agent its screen: the machine runs
        already, and tide's agent acts on it."""

        def __init__(self):
            self.vm_ip, self.os_type, self.client_password = "127.0.0.1", "Ubuntu", PASSWORD
            self.server_port, self.chromium_port = ports["server"], ports["chromium"]
            self.vlc_port, self.provider_name = ports["vlc"], "docker"
            self.enable_proxy = self.current_use_proxy = False
            self.force_disable_vnc = self.force_disable_recording = True  # tide films
            self.action_history, self.cache_dir_base = [], str(work)
            self.user_simulator = None
            self.controller = PythonController(vm_ip=self.vm_ip, server_port=self.server_port)
            self.setup_controller = SetupController(
                vm_ip=self.vm_ip, server_port=self.server_port, chromium_port=self.chromium_port,
                vlc_port=self.vlc_port, cache_dir=str(work), client_password=PASSWORD,
            )  # fmt: skip
            self._set_task_info(task)
            self.setup_controller.reset_cache_dir(self.cache_dir)
            self.parts, self.scores = parts(task), []

        def set_up(self) -> dict:
            if not self.setup_controller.ensure_ready(False):
                raise RuntimeError("The guest server does not answer")
            self._apply_task_runtime_overrides(task)
            stands, _ = self._setup_task(task, False)
            if not stands:
                raise RuntimeError("The authors' setup did not succeed")
            return {"say": sentences(task)}

        def next(self) -> dict:
            self.action_history.clear()
            self.parts[len(self.scores)]["setup"](self.setup_controller, use_proxy=False)
            return {}

        def judged(self, said: str) -> dict:
            """With what the authors' check notes for them on the way, such as what each part of the score is."""
            self.action_history.append(said.upper())  # evaluate() reads the last one
            with noted() as notes:
                answer = self.part_judged() if self.parts else self.whole_judged()
            if notes:
                answer["details"] = {**answer["details"], "notes": notes}
            return answer

        def whole_judged(self) -> dict:
            told = self.evaluate()
            details = told if isinstance(told, dict) else {}
            return {
                "score": float(details.get("score", 0) if details else told),
                "details": details,
            }

        def part_judged(self) -> dict:
            """As lib_run_single.py goes through them: the scores add up, and one that is too low ends it."""
            part = self.parts[len(self.scores)]
            score = float(part["evaluate"](self))
            self.scores.append(score)
            least = part.get("gate_min_score")
            too_low = score < least if least is not None else part.get("gate") and score <= 0
            return {
                "score": round(max(0.0, min(1.0, sum(self.scores))), 4),
                "details": {"parts": self.scores},
                "part": score >= part.get("weight", 1),
                "why_over": f"{part.get('name', 'This part')}: {score:g}, too little to go on"
                if too_low
                else None,
            }

    return Judge()


def about(file: Path) -> dict:
    """What adapter.py needs to know of a task, or why it cannot be told."""
    try:
        task = loaded(file)
        say = sentences(task)
    except Exception as error:  # noqa: BLE001 - whatever it is, it is told
        return {"file": file.name, "error": f"{type(error).__name__}: {error}"}
    names = (
        "id",
        "related_apps",
        "proxy",
        "volume_size",
        "user_simulator",
        "platform",
        "source",
    )
    told = {name: task.get(name) for name in names} | {"file": file.name}
    return told | {"say": say}


def main() -> None:
    answers, sys.stdout = sys.stdout, sys.stderr  # the original prints
    if sys.argv[1] == "--about":
        code, *files = map(Path, sys.argv[2:])
        sys.path.insert(0, str(code))
        json.dump([about(file) for file in files], answers, default=str)
        return
    with tempfile.TemporaryDirectory(prefix="osworld2-") as work:
        if re.search(IMPORTS_TORCH, (HERE / "task.py").read_text("utf-8")):
            import lpips  # noqa: F401 - without it the authors' check would quietly measure something else
        its = judge(loaded(HERE / "task.py"), json.loads(sys.argv[1]), Path(work))
        for asked in map(str.strip, sys.stdin):
            try:
                answer = {"set_up": its.set_up, "next": its.next}.get(
                    asked, lambda asked=asked: its.judged(asked)
                )()
            except Exception as error:  # noqa: BLE001 - whatever it is, it is told
                traceback.print_exc()
                answer = {"error": f"{type(error).__name__}: {error}"}
            print(json.dumps(answer, default=str), file=answers, flush=True)


if __name__ == "__main__":
    main()
