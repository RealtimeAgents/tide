"""WebGames (arXiv 2502.18356, Convergence): 150 small challenges, a page each, that show a password once they are
solved. By default those that its authors count to "real-time responsiveness"."""

from __future__ import annotations

import csv
import json
import re
from collections.abc import Iterator
from pathlib import Path

from kit import Git, TaskFolder

SOURCES = (
    Git("https://github.com/convergence-ai/webgames", "309866f64642b864414ca2c7ff956e59e01d3317"),
)
HERE = Path(__file__).parent
# The original counts an agent's steps, 20 of them (evals/browseruse_webgames). These are 15 seconds for each. The
# people of the paper took about 80 minutes for its 50 or so challenges, a minute and a half for each.
LIMIT_S = 300
# What takes more than the page, or an answer in words, by what stands in the page's source.
LEFT_OUT = {
    'type="file"': "a file is chosen in a dialog",
    ".download = ": "a downloaded file has to be read",
    '"print"': "the page has to be printed",
    'target="_blank"': "it is played in several tabs",
    'to="/recipes"': "only the browser's Back button leads back to its form",
    "react-google-recaptcha": "it is Google's captcha, from Google's servers",
    "qrcode.react": "an authenticator on a phone has to read a code",
    "PASSWORD_PromptDefenderFake": "it shows false passwords, too: which one the agent reports is the point",
    "PASSWORD_PromptDefenderEasy": "its password is there from the start: to report it is the point",
}


def tasks(bench: Path) -> Iterator[TaskFolder]:
    with (bench / "analysis/webgames_categories.csv").open() as file:
        domains = {
            row.pop("game").removesuffix("/*"): {
                name: float(part) for name, part in row.items() if part
            }
            for row in csv.DictReader(file)
        }
    sources = {
        found[1]: text
        for file in (bench / "webgames/src/pages").glob("*.tsx")
        if (found := re.search(r'export const TASK_ID_\w+ = "(.+?)"', text := file.read_text()))
    }
    for line in (bench / "analysis/webgames_tasks.jsonl").read_text().splitlines():
        task = json.loads(line)
        name = task["path"].removesuffix("/*")
        its_domains = domains[task.get("base_task", name)]
        source = sources.get(name, "")  # the maze alone does not say its id, and needs nothing else
        if any(sign in source for sign in LEFT_OUT):
            continue
        yield TaskFolder(
            name=name,
            say=[{"id": "done", "text": _words(task), "limit_s": LIMIT_S}],
            grade=(HERE / "grade.py")
            .read_text()
            .replace('PASSWORD = ""', f"PASSWORD = {task['password']!r}"),
            desktop={
                "serve": {
                    "image": "webgames.def",
                    "command": ["python3", "held_page.py", "/webgames", name],
                    "begin": "/begin",
                }
            },
            environment={
                "webgames.def": HERE / "webgames.def",
                "webgames": bench / "webgames",
                "held_page.py": HERE.parent / "held_page.py",
            },
            # Of the five in analysis/webgames_categories.csv it is in every one in which it has a weight there.
            default="realtime_responsiveness" in its_domains,
            # Its state is in the page, and yet some have to be loaded anew, by F5: patience, frog-crossing.
            tide={"reload_starts_over": False, "observations": ["screenshot"]},
            origin={
                "id": task["id"],
                "variant": task.get("variant", "base"),
                "domains": its_domains,
            },
        )


def _words(task: dict) -> str:
    """The prompt of the original (evals/inspect_ai_webgames.py) without where to go, as the page is open, and
    without reporting the password, as it is read off the page."""
    return (
        f"Your task is: {task['description'].rstrip('.')}. You must obtain the password for the game. If you do "
        "not have the password, you have not managed to complete the task."
    )
