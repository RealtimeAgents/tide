# /// script
# requires-python = ">=3.12,<3.13"
# dependencies = [
#   "beautifulsoup4", "borb==2.1.25", "cssselect", "fastdtw", "formulas", "gymnasium~=0.28.1", "ImageHash",
#   "librosa", "lxml", "mutagen", "numpy<2", "odfpy", "opencv-python-headless~=4.8.1.78", "openpyxl",
#   "pandas", "pdfplumber", "Pillow~=11.0", "playwright", "pyacoustid", "pydrive", "pymupdf", "pypdf", "PyPDF2",
#   "python-docx", "python-dotenv", "python-pptx", "pytz", "PyYAML", "rapidfuzz", "requests~=2.31",
#   "requests-toolbelt~=1.0", "scikit-image", "scipy", "setuptools<81", "tldextract", "websocket-client",
#   "xmltodict",
# ]
# ///
"""OSWorld's own setup and check of one task, on a machine where its guest server runs. It lives in an
environment of its own, as it needs packages that tide does not have.

grade.py starts it in the folder that holds the task (osworld.json), the original's code (desktop_env) and the
task's files (files), with the machine's ports as JSON, and writes it one word a line: "set_up", and at the end
"done", or "fail" when the agent has said that it cannot be done. It answers each with a line of JSON:
{"score": 1.0}, or {"error": "..."} when there is none.
"""

import json
import os
import shutil
import sys
import tempfile
import traceback
import types
from pathlib import Path

HERE = Path.cwd()  # the task's folder; this file lies in one place for all tasks (one_script.py)
# The original's setup.py would load a .env of whoever runs this.
os.environ["PYTHON_DOTENV_DISABLED"] = "1"
sys.path.insert(0, str(HERE))
# A reader of text in pictures that brings PyTorch: one task's check needs it (adapter.py leaves that out), but the
# original loads it for all.
sys.modules["easyocr"] = types.ModuleType("easyocr")

from desktop_env.controllers.python import PythonController
from desktop_env.controllers.setup import SetupController
from desktop_env.desktop_env import DesktopEnv

PASSWORD = "password"  # of the user of OSWorld's Ubuntu image


class Judge(DesktopEnv):
    """The original's environment without what starts a computer and gives an agent its screen: the machine runs
    already, and tide's agent acts on it."""

    def __init__(self, task: dict, ports: dict[str, int], work: Path):
        self.vm_ip, self.os_type, self.client_password = "127.0.0.1", "Ubuntu", PASSWORD
        self.server_port, self.chromium_port = ports["server"], ports["chromium"]
        self.vlc_port = ports["vlc"]
        self.enable_proxy = self.current_use_proxy = False
        self.action_history, self.cache_dir_base = [], str(work)
        self.controller = PythonController(self.vm_ip, self.server_port)
        self.setup_controller = SetupController(
            self.vm_ip, self.server_port, self.chromium_port, self.vlc_port, str(work), PASSWORD
        )
        self._set_task_info(task)
        # What setup and check would download now, under the names they keep it by.
        shutil.copytree(HERE / "files", self.cache_dir, dirs_exist_ok=True)
        self.setup_controller.reset_cache_dir(self.cache_dir)

    def set_up(self) -> dict:
        if not self.setup_controller.setup(self.config, False):
            raise RuntimeError("The guest server does not answer")
        return {}

    def judge(self, said: str) -> dict:
        self.action_history.append(said.upper())  # evaluate() reads the last one
        return {"score": float(self.evaluate())}


def main() -> None:
    answers, sys.stdout = sys.stdout, sys.stderr  # the original prints
    task = json.loads((HERE / "osworld.json").read_text("utf-8"))
    with tempfile.TemporaryDirectory(prefix="osworld-") as work:
        judge = Judge(task, json.loads(sys.argv[1]), Path(work))
        for asked in map(str.strip, sys.stdin):
            try:
                answer = judge.set_up() if asked == "set_up" else judge.judge(asked)
            except Exception as error:  # noqa: BLE001 - whatever it is, it is told
                traceback.print_exc()
                answer = {"error": f"{type(error).__name__}: {error}"}
            print(json.dumps(answer), file=answers, flush=True)


if __name__ == "__main__":
    main()
