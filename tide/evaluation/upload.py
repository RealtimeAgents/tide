"""``tide upload``: hands a package (package.py) in to whoever keeps the leaderboard. It looks first whether the
package is one that they can take, so that nobody waits for an upload that is then refused.

Where to, and of which benches, stands in config.json of the public repository (published.py); TIDE_UPLOAD_URL names
another address. There:

    POST /                   {size, sha256, package, model, suite, harness}  -> {id, received, chunk_size}
    PUT  /ID?offset=N        a piece                                         -> {received}
    GET  /ID                                                                 -> {received}
    POST /ID/complete                                                        -> {id, url}

An archive that was sent in part goes on where it stopped. ``url`` is the page on which its maker says who they are;
from a server without one it is not there, and they write a mail. Who has a token for the server sets TIDE_UPLOAD_TOKEN.
"""

from __future__ import annotations

import hashlib
import os
import sys
import webbrowser
from collections import Counter
from collections.abc import Callable, Iterator
from pathlib import Path

import requests

from tide.clock import SystemClock
from tide.evaluation import published
from tide.evaluation.harbor.scores import RUNS
from tide.evaluation.package import PackageError, opened, summary_of, verify

MAIL = "realtime-agents@utlists.utexas.edu"
_TRIES, _WAIT_S = 5, 2  # twice as long after each
_ANSWER_S = 300
_CLOCK = SystemClock()


class NotUploaded(RuntimeError):
    """The package was not handed in; the message says why."""


# ---- whether it can be handed in -----------------------------------------------------------------


def looked_through(archive: Path) -> tuple[dict, list[str]]:
    """The summary of the package in ``archive``, and which of its episodes broke. NotUploaded when it cannot be
    handed in."""
    if archive.is_dir():
        whole = archive.resolve()
        raise NotUploaded(f"{archive} is a folder. Hand in the archive of it: {whole}.tar.gz")
    try:
        with opened(archive) as folder:
            if wrong := verify(folder):
                raise NotUploaded("It does not fit together:\n  " + "\n  ".join(wrong))
            summary = summary_of(folder)
            if wrong := [*_unsaid(summary), *_tasks_lacking(summary)]:
                raise NotUploaded("\n".join(wrong))
            broke = [
                f"runs/{one['run']}/{one['task']}" for one in summary["episodes"] if "error" in one
            ]
            return summary, broke
    except PackageError as error:
        raise NotUploaded(str(error)) from None


def _unsaid(summary: dict) -> Iterator[str]:
    if not summary["agent"].get("models"):
        yield (
            "The agent names no model: say under `models`, in its agent.yaml or product.yaml, which it runs on, "
            "and play again"
        )


def _tasks_lacking(summary: dict) -> Iterator[str]:
    """What the package lacks of RUNS episodes of every task of its bench."""
    bench, tasks = (summary["setup"].get(name) for name in ("bench", "bench_tasks"))
    if bench is None:
        yield (
            "Its tasks say of no bench that they are it, and the leaderboard takes whole benches: tide run --bench "
            "realtime-bench"
        )
        return
    if "+" in bench:
        yield (
            f"It was played with {bench}: + stands for changes, and only the tasks as they were published can be "
            "handed in"
        )
    played = Counter(episode["task"] for episode in summary["episodes"])
    if short := [f"{task}: {played[task]} of {RUNS} runs" for task in tasks if played[task] < RUNS]:
        yield f"Every task needs {RUNS} runs. Play what is missing, and pack all the jobs together:"
        yield from (f"  {line}" for line in short)


# ---- the way there -------------------------------------------------------------------------------


def send(archive: Path, summary: dict, to: str, say: Callable[[str], None] = print) -> dict:
    """Send ``archive`` to the server at ``to``; its last answer."""
    size = archive.stat().st_size
    with archive.open("rb") as file:
        digest = hashlib.file_digest(file, "sha256").hexdigest()
        # By the names that the server keeps them under.
        about = {
            "size": size,
            "sha256": digest,
            "package": archive.name,
            "model": ", ".join(model["model"] for model in summary["agent"]["models"]),
            "suite": summary["setup"].get("bench"),
            "harness": summary["setup"].get("tide"),
        }
        begun = _ask("POST", to, json=about)
        there, received = f"{to}/{begun['id']}", begun["received"]
        while received < size:
            say(f"{received / size:4.0%} of {size / 1e6:.0f} MB")
            file.seek(received)
            piece = file.read(begun["chunk_size"])
            try:
                received = _ask("PUT", f"{there}?offset={received}", data=piece)["received"]
            except NotUploaded:  # the piece may be there, and only the answer was lost
                stored = _ask("GET", there)["received"]
                if stored == received:
                    raise
                received = stored
    return _ask("POST", f"{there}/complete")


def _ask(method: str, url: str, **what) -> dict:
    token = os.environ.get("TIDE_UPLOAD_TOKEN")
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    for left in reversed(range(_TRIES)):
        try:
            answer = requests.request(method, url, headers=headers, timeout=_ANSWER_S, **what)
        except requests.RequestException as error:
            why = str(error)
        else:
            if answer.ok:
                return answer.json()
            if answer.status_code == requests.codes.unauthorized:
                raise NotUploaded(
                    f"The server asks for a token. Write to {MAIL} for one, and set it as TIDE_UPLOAD_TOKEN"
                )
            why = f"HTTP {answer.status_code} {answer.text[:300]}"
            if answer.status_code < 500 or method == "PUT":  # what was stored of a piece GET tells
                break
        if left:
            _CLOCK.sleep(_WAIT_S * 2 ** (_TRIES - 1 - left))
    raise NotUploaded(f"{url}: {why}")


def hand_in(archive: Path, say: Callable[[str], None] = print) -> None:
    """All of ``tide upload``."""
    summary, broke = looked_through(archive)
    ours, bench = published.read(), summary["setup"]["bench"]
    if ours.benches and not ours.has(bench):  # where that is not known, the server says it
        raise NotUploaded(
            f"It is a package of {bench}. Our leaderboard takes Realtime-Bench: tide run --bench realtime-bench"
        )
    if broke:
        say(
            f"These broke, and count as not passed: {', '.join(broke)}. `tide resume JOB` plays them again; pack "
            "and upload once more then."
        )
    if (to := os.environ.get("TIDE_UPLOAD_URL") or ours.upload_url) is None:
        raise NotUploaded(
            f"There is no address to upload to yet. Write to {MAIL} with the package, or a link to it"
        )
    answer = send(archive, summary, to.rstrip("/"), say)
    say(f"Uploaded, as {answer['id']}.")
    if page := answer.get("url"):
        say(f"It is handed in once you have said who you are, on this page:\n  {page}")
        if (
            sys.platform == "darwin"
            or os.environ.get("DISPLAY")
            or os.environ.get("WAYLAND_DISPLAY")
        ):
            webbrowser.open(page)
    else:
        say(
            f"Now write to {MAIL} with this number: your name, your LinkedIn or X, and a note on your agent, so that "
            "we can reach you and name you. Your organization, if you like."
        )
