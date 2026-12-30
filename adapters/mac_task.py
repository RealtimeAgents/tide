"""What the adapters of benchmarks for the Mac share when they write a task. The grade's half, mac_checks.py, goes into
every task's folder."""

from __future__ import annotations

import re
import shlex
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

CHECKS = Path(__file__).with_name("mac_checks.py")
USER = "/Users/admin"  # the home folder on tide's machines
PYTHON = "/opt/tide/python/bin"  # its python3
# The originals count steps and not seconds. Twenty seconds for each is a guess on the generous side, for a slow model
# that thinks before every click; ten minutes are the most.
STEP_S, LONGEST_S = 20, 600

# What tide-macos has not got, of what the originals' machines have.
LACKING = {
    "Keynote", "Numbers", "Pages", "Xcode", "iMovie", "LibreOffice", "Visual Studio Code", "OBS",
    "Anaconda-Navigator", "Obsidian", "Keka",
}  # fmt: skip

# Notes greets who opens it for the first time with a sheet over its window, and tide's desktop takes that for a window
# in front of it. The originals' machines have been used before. Pressing Continue there sets this.
_NOTES_KNOWN = "defaults write com.apple.Notes hasShownWelcomeScreen -bool true"


def sentence(text: str, steps: int) -> list[dict[str, Any]]:
    """``say``: the only sentence, judged as the originals judge, once and at the end."""
    limit_s = min(steps * STEP_S, LONGEST_S)
    return [{"id": "right", "text": text.strip(), "limit_s": limit_s, "judged": "once"}]


def desktop(
    lines: Iterable[str], windows: list[dict], shell: str = "/bin/zsh", *, may_fail: bool = True
) -> tuple[dict[str, Any], Mapping[str, str]]:
    """desktop.yaml with these ``windows``, and prepare.applescript with the original's own ``lines`` that set the
    task up, which run in its ``shell``. Unless they ``may_fail``, as one does that deletes a setting nobody has made,
    a line that fails breaks the episode: without what it makes, a task to delete that would be done from the start.
    The machine's own python3 only asks whether to install the developer tools, so that tide's stands before it."""
    card = {"system": "macos", "windows": windows}
    if any(one["app"] == "Notes" for one in windows):
        lines = [_NOTES_KNOWN, *lines]
    said = [
        f'do shell script "{_escaped(f"PATH={PYTHON}:$PATH {shell} -c {shlex.quote(line.strip())}")}"\n'
        for line in lines
        if line.strip()
    ]
    if may_fail:
        said = [f"try\n\t{line}end try\n" for line in said]
    if not said:
        return card, {}
    remark = "-- The original's own commands.\n"
    return card | {"prepare": "prepare.applescript"}, {
        "prepare.applescript": remark + "".join(said)
    }


def _escaped(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"')


def window(app: str, **more: Any) -> dict[str, Any]:
    if app == "Google Chrome":
        more = {"arguments": ["--no-first-run", "--no-default-browser-check"], **more}
    if app == "Finder":  # which runs already, and opens no window when it is only called
        more = {"open": "~/", **more}
    return {"app": app, **more}


_OPENS = re.compile(
    r"""\s*(?:open -a (?:'([^']+)'|"([^"]+)"|(\w+))(?: (https?://\S+))?"""
    r"""|osascript -e 'tell application "([\w ]+)" to activate')\s*"""
)


def opened(line: str) -> tuple[str | None, str | None]:
    """The application whose window ``line`` brings up, when that is all it does, and the page it opens there."""
    found = _OPENS.fullmatch(line)
    return (found[1] or found[2] or found[3] or found[5], found[4]) if found else (None, None)
