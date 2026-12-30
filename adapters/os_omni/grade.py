"""OS-Omni's own set-up and its own check of the task (theirs.py), on tide's desktop.

Their check runs once, when the agent is through. It closes the browser first, so that Chrome writes down what
the pages stored, and then reads that and the files on the machine.
"""

import json
import re
import shlex
import subprocess
import sys
from pathlib import Path

from tide.clock import SystemClock
from tide.tasks import Grade

HERE = Path(__file__).resolve().parent
CASE = json.loads((HERE / "case.json").read_text("utf-8"))
CLOCK = SystemClock()

sys.path[:0] = [str(HERE), str(HERE / "osomni")]
import initializers.linux.cua_review as helpers
import initializers.linux.opennote as notes
import theirs

# tide has opened the application's page already.
helpers.launch_guest = lambda *_, **__: None


class Controller:
    """The machine, by the names OS-Omni's code has for what it asks of one."""

    def __init__(self, machine):
        self._machine = machine
        started = machine.read("~/.local/bin/google-chrome").decode()
        self._chrome_port = re.search(r"--remote-debugging-port=(\d+)", started)[1]

    def run_bash_script(self, script, *, timeout=30, working_dir=None):
        go = f"cd {shlex.quote(working_dir)}\n" if working_dir else ""
        return self._run("bash -s", f'export PATH="$HOME/.local/bin:$PATH"\n{go}{script}', timeout)

    def run_python_script(self, code, *, timeout=30):
        return self._run("python3 -", code, timeout)

    def upload_file(self, source, target):
        self._machine.put(source, target)

    def launch_app(self, name):
        """The page is open; a server that their set-up has stopped starts again."""
        if CASE["server"]:
            self.run_bash_script(CASE["server"])
        return {"status": "success"}

    def _run(self, program, text, timeout):
        # On their machine Chrome is always debugged at port 1337.
        text = re.sub(r"\b1337\b", self._chrome_port, text)
        try:
            done = self._machine.run(program, stdin=text.encode(), timeout=timeout, check=False)
        except subprocess.TimeoutExpired:
            return {"output": "", "error": "it took too long", "returncode": 124}
        out, err = done.stdout.decode(errors="replace"), done.stderr.decode(errors="replace")
        return {"output": out, "error": err, "returncode": done.returncode}


class OSOmni(theirs.Verdict, Grade):
    def __init__(self, stage):
        super().__init__(stage)
        self._controller = Controller(self.machine)
        self._loaded()
        notes.OpenNoteInitializer._establish_baseline = staticmethod(self._save_notes)
        theirs.set_up(self._controller, CASE)
        # Many of their set-ups mend the application's files or start its server, and some open its page again.
        page = self._loaded()
        self.chrome.read(page, f"location.replace({json.dumps(CASE['page'])})")
        for other in self.chrome.pages():
            if other["id"] != page["id"]:
                self._controller.run_bash_script(
                    f"curl -s http://127.0.0.1:1337/json/close/{other['id']}"
                )
        CLOCK.sleep(1)
        self._loaded()

    def _save_notes(self, _controller, params, saved):
        """The notes that a task says are saved already. Theirs closes the browser and changes what the page has
        stored in a second one. Here the page stays open, and the same script of theirs runs in it."""
        asked = {
            "key": notes.STATE_KEY,
            "saved": saved,
            "required": params.get("required_note_ids") or [],
            "forbidden": params.get("forbidden_note_titles") or [],
            "notifications": params.get("required_notifications") or [],
        }
        script = notes._EDIT_JS.replace("__CFG__", json.dumps(asked))
        found = json.loads(self.chrome.read(self._loaded(), script))
        if (
            found["loggedIn"] != params.get("expected_logged_in", found["loggedIn"])
            or {*asked["required"]} - {*found["present"]}
            or found["forbidden"]
            or {*asked["notifications"]} - {*found["notifications"]}
        ):
            raise RuntimeError(f"OpenNote is not as the task says: {found}")
        return json.dumps(found)

    def _loaded(self):
        """A page of the application, once it is all there. Many have several, such as one to sign in."""
        its = CASE["page"].rpartition("/")[0]
        for _ in range(300):
            for page in self.chrome.pages():
                if (
                    page["url"].startswith(its)
                    and self.chrome.read(page, "document.readyState") == "complete"
                ):
                    return page
            CLOCK.sleep(0.2)
        raise RuntimeError(f"No page of {its} came up within a minute")

    def verdict(self):
        return theirs.check(self._controller, CASE)
