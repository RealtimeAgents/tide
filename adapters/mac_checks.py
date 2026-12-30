"""The grade of a task whose original judges with shell and AppleScript lines that run on the Mac, once, when the agent
has finished. An adapter copies this file beside grade.py, which says in ``judged`` what the lines mean:

    class MacArena(Checks):
        def judged(self):
            return "true" in self.answer(LINE).lower()

An application that gives no answer is told apart from one that says no. The originals take both for the same, so that a
task to delete a note would be done when Notes hangs.
"""

from __future__ import annotations

import re
import shlex
from subprocess import TimeoutExpired
from typing import NoReturn

from tide.tasks import Grade
from tide.tasks.conversation import EpisodeBroken

# The longest script of an original waits 10 seconds by itself. One that somebody has to allow first never answers.
ANSWER_S = 30
FOLDER = "/private/var/tide/checks"  # what the lines need on the machine
# Stands before macOS's own in the lines' PATH, also for the programs that they start.
OSASCRIPT = f"""#!/bin/sh
perl -e 'alarm shift; exec @ARGV' {ANSWER_S} /usr/bin/osascript "$@" || {{ code=$?; echo $code >>"$UNANSWERED"; exit $code; }}
"""
ALARMED = 142  # what it ends with when the time was up: 128 and the signal
# The applications that the originals ask, by the names that macOS's permissions have for them. A script that may not
# ask one waits for somebody to allow it, and a right result would count for nothing.
SCRIPTED = {
    "Calendar": "com.apple.iCal",
    "Contacts": "com.apple.AddressBook",
    "Finder": "com.apple.finder",
    "Music": "com.apple.Music",
    "Notes": "com.apple.Notes",
    "Reminders": "com.apple.reminders",
    "Safari": "com.apple.Safari",
    "Script Editor": "com.apple.ScriptEditor2",
    "System Settings": "com.apple.systempreferences",
    "Terminal": "com.apple.Terminal",
    "TextEdit": "com.apple.TextEdit",
}
ALLOWED = """sudo sqlite3 -cmd '.timeout 20000' "$HOME/Library/Application Support/com.apple.TCC/TCC.db" \\
"SELECT DISTINCT indirect_object_identifier FROM access WHERE service='kTCCServiceAppleEvents' AND auth_value=2" """


class Unanswered(Exception):
    """An application did not answer what a line asked it, or macOS could not run the script."""


class Checks(Grade):
    shell = "/bin/zsh"  # what the original's lines run in
    given = ""  # variables for them, such as "PYTHONPATH=..."
    delay_s = 0  # how long the original waits before it judges, for what an application writes late
    asks = ""  # its lines, where they are known before: then the agent does not begin on a machine that cannot judge it

    def __init__(self, stage):
        super().__init__(stage)
        self._allowed: set[str] | None = None
        self._broke: Exception | None = None  # on the way to the machine
        self._may_ask(self.asks)

    def _may_ask(self, line: str) -> None:
        """EpisodeBroken when ``line`` asks an application that this machine's scripts may not."""
        asked = {
            name for name in re.findall(r'application \\*"([^"\\]+)', line) if name in SCRIPTED
        }
        if asked and self._allowed is None:
            self._allowed = set(self.machine.run(ALLOWED).stdout.decode().split())
        if refused := sorted(name for name in asked if SCRIPTED[name] not in self._allowed):
            raise EpisodeBroken(
                f"No script may ask {', '.join(refused)} on this machine, as the check does. Its image is an older one: "
                "make it anew: tide setup with the same --env, and --rebuild-base"
            )

    def judged(self) -> bool:
        """Whether the original gives full marks."""
        raise NotImplementedError

    def told(self, line: str, timeout: float = 90) -> str:
        """What the original's ``line`` prints."""
        try:
            self._may_ask(line)
            given = (
                f"export PATH={FOLDER}:/opt/tide/python/bin:$PATH UNANSWERED=$(mktemp) {self.given}"
            )
            codes = 'test ! -s $UNANSWERED || echo unanswered $(tail -1 "$UNANSWERED") >&2'
            whole = f"{given}; {self.shell} -c {shlex.quote(line)}; {codes}"
            done = self.machine.run(whole, timeout=timeout, check=False)
        except TimeoutExpired:
            self._note_unanswered(line, f"no answer within {timeout:g} s")
        except Exception as error:
            # An original may take any error for its own "no" (MacAgentBench does).
            self._broke = error
            raise
        if code := re.search(rb"unanswered (\d+)\n\Z", done.stderr):
            code = int(code[1])
            alarmed = f"no answer within {ANSWER_S} s"
            self._note_unanswered(
                line, alarmed if code == ALARMED else f"osascript ended with {code}"
            )
        return done.stdout.decode(errors="replace").strip()

    def _note_unanswered(self, line: str, how: str) -> NoReturn:
        self.unanswered.append(f"{how}: {line}")
        raise Unanswered(line)

    def answer(self, line: str) -> str:
        """The same, with "" where nobody answered: for an original that counts only what a line prints."""
        try:
            return self.told(line)
        except Unanswered:
            return ""

    # ---- what tide calls ---------------------------------------------------------------------
    def look(self):
        file = f"{FOLDER}/osascript"
        put = f"mkdir -p {FOLDER} && cat >{file} && chmod +x {file} && sleep {self.delay_s}"
        self.machine.run(put, stdin=OSASCRIPT.encode())
        self.unanswered: list[str] = []
        self._broke = None
        right = self.judged()
        if self._broke is not None:
            raise self._broke
        return {"right": right, "unanswered": self.unanswered}

    def right(self, state) -> bool:
        return state["right"]

    def faults(self):
        """None: the originals judge what has become of the task, whichever windows were closed on the way."""
        return []
