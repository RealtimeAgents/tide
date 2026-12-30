# /// script
# requires-python = ">=3.12,<3.13"
# dependencies = ["openpyxl", "Pillow", "python-pptx", "PyYAML"]
# ///
"""OS-Omni's own set-up and check of one task (theirs.py), on a machine where its guest server runs. It lives in an
environment of its own, as it needs packages that tide does not have.

grade.py starts it with the port that leads to that server, and writes it one word a line: "set_up", and at the end
"check". It answers each with a line of JSON: {} and the verdict, or {"error": "..."}.
"""

import json
import sys
import traceback
from pathlib import Path

HERE = Path.cwd()  # the task's folder; this file lies in one place for all tasks (one_script.py)
sys.path.insert(0, str(HERE))
import theirs
from platforms.linux.runtime_env.controller import LinuxRuntimeController

CASE = json.loads((HERE / "case.json").read_text("utf-8"))
THERE = "/tmp/os-omni-files"


class Controller(LinuxRuntimeController):
    """Theirs, but what a task downloads comes out of its folder, so that it is the same when a site changes."""

    def download_file(self, url, remote_path, *, overwrite=True):
        return super().download_file(self._here(url), remote_path, overwrite=overwrite)

    def run_bash_script(self, script, *, timeout=30, working_dir=None):
        return super().run_bash_script(self._here(script), timeout=timeout, working_dir=working_dir)

    def _here(self, text):
        for url, file in CASE["files"].items():
            if url in text:
                self.upload_file(HERE / "files" / file, f"{THERE}/{file}")
                text = text.replace(url, f"file://{THERE}/{file}")
        return text


def main():
    answers, sys.stdout = sys.stdout, sys.stderr  # nothing else may stand between the answers
    controller = Controller(f"http://127.0.0.1:{sys.argv[1]}")
    for asked in map(str.strip, sys.stdin):
        try:
            if asked == "set_up":
                theirs.set_up(controller, CASE)
                controller.run_bash_script(f"rm -rf {THERE}")
                answer = {}
            else:
                answer = theirs.check(controller, CASE, controller.observe())
        except Exception as error:  # noqa: BLE001 - whatever it is, it is told
            traceback.print_exc()
            answer = {"error": f"{type(error).__name__}: {error}"}
        print(json.dumps(answer), file=answers, flush=True)


if __name__ == "__main__":
    main()
