"""A record of each finished episode of Realtime-Bench, made when it ends and sent to whoever keeps its leaderboard:
its id and hashes of what came of it, nothing of what was done. A package that is handed in later can then be held
against it (``tide verify``): what was changed since does not fit, and what was played and not handed in shows.

Where to, and of which benches, is in config.json of the public repository (published.py), so that it can change
without a new tide. TIDE_REGISTER=0 switches all of it off, and TIDE_REGISTER=URL names another address, which takes
every bench. docs/package.md says what is sent and what stands at the address.
"""

from __future__ import annotations

import asyncio
import fcntl
import hashlib
import json
import os
from collections.abc import Callable, Iterator
from contextlib import suppress
from importlib.metadata import version
from pathlib import Path
from uuid import uuid4

import requests
from harbor.models.job.plugin import BaseJobPlugin

from tide.evaluation import published
from tide.evaluation.package import episode_record, opened, read_json, records_in
from tide.tasks.dataset import bench_of_task

PLUGIN = "tide.evaluation.register:Register"
SETTING = "TIDE_REGISTER"
_ANSWER_S = 5  # not waited for longer: what is not sent goes later
# What a server answers to a record that it will never take.
_REFUSED = (400, 413, 422)
_COMPARED = {
    "result_hash": "result",
    "task_fingerprint": "task",
    "adapter_hash": "adapter",
}


# ---- where to ------------------------------------------------------------------------------------


def _where() -> tuple[str | None, Callable[[str], bool]]:
    """Where episodes are registered, None when nowhere; and whether those of a bench are."""
    if given := os.environ.get(SETTING):
        return None if given == "0" else given, bool  # an address of one's own takes them all
    ours = published.read()
    return ours.register_url, ours.has


def address(bench: str | None) -> str | None:
    """Where the episodes of ``bench`` are registered; None when nowhere. About those of none nobody is asked."""
    if not bench:
        return None
    to, takes = _where()
    return to if takes(bench) else None


def _own() -> Path:
    """The folder of what this computer keeps for it."""
    return Path.home() / ".cache/tide/register"


# ---- making and sending a record -----------------------------------------------------------------


def note(trial: Path, to: str) -> None:
    """Make the record of the episode in ``trial``, which has ended, to be sent there."""
    record = episode_record(trial)
    if record is None:  # it ended before Harbor had a result of it
        return
    record |= {"tide_version": version("realtime-tide"), "machine_id": _machine()}
    # Put there whole: another job may be sending what lies there.
    made = _folder("making") / f"{record['id']}.json"
    made.write_text(json.dumps(record))
    made.rename(_folder(_waiting(to)) / made.name)


def send(to: str) -> None:
    """Send the records that wait, the oldest first; those that do not get there wait on. One sends at a time on
    this computer: whoever comes meanwhile leaves its own to that one, or to the next."""
    waiting = _own() / _waiting(to)
    if not waiting.is_dir():
        return
    with (_own() / "sending").open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return
        # Looked at anew each time, for what came meanwhile.
        while file := min(
            waiting.glob("*.json"), key=lambda one: one.stat().st_mtime, default=None
        ):
            try:
                answer = requests.post(to, json=json.loads(file.read_text()), timeout=_ANSWER_S)
            except requests.RequestException:
                return
            # This record, now and always: it must not keep the others.
            if answer.status_code in _REFUSED:
                file.rename(_folder("refused") / file.name)
                continue
            # 409: there is another record of this episode, which stays.
            if not answer.ok and answer.status_code != requests.codes.conflict:
                return
            file.unlink(missing_ok=True)


def _waiting(to: str) -> str:
    """Where what goes there waits: no other address gets it. Ours may move, and what waits then goes along."""
    if not os.environ.get(SETTING):
        return "waiting"
    return f"waiting-{hashlib.sha256(to.encode()).hexdigest()[:12]}"


def _folder(name: str) -> Path:
    folder = _own() / name
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _machine() -> str:
    """A number of this computer's own, made up when it is first asked for."""
    file = _own() / "machine"
    if not file.is_file():
        # Put there whole, and by one alone: two jobs may ask for it first at the same time.
        made = _folder("making") / f"machine-{uuid4()}"
        made.write_text(str(uuid4()))
        with suppress(FileExistsError):
            os.link(made, file)
        made.unlink()
    return file.read_text()


def _bench_of(trial) -> str | None:
    """The bench of the episode with Harbor's configuration ``trial``, if it can go into a package: a product plays
    it, or an agent that connects, and no person."""
    given = trial.agent.kwargs
    if not (given.get("product") or given.get("agent_card")):
        return None
    if installed := given.get("bench"):
        return installed
    bench = trial.task.path and bench_of_task(Path(trial.task.path))
    return bench.name if bench else None


class Register(BaseJobPlugin):
    """The Harbor job plugin that does so. It wraps the step that runs a
    trial with its retries: Harbor's own hook at a trial's end comes before it takes the keys out of the files."""

    to: str | None = None

    async def on_job_start(self, job):
        benches = set(filter(None, map(_bench_of, job._trial_configs)))
        if not benches:
            return
        to, takes = await asyncio.to_thread(_where)
        if to is None or not (benches := sorted(filter(takes, benches))):
            return
        self.to = to
        print(
            f"Each finished episode of {', '.join(benches)} is registered at {to}: its id and hashes, nothing of what was done. "
            f"{SETTING}=0 switches it off.",
            flush=True,
        )
        queue = job._trial_queue
        run = queue._execute_trial_with_retries

        async def run_and_register(trial_config):
            if _bench_of(trial_config) not in benches:
                return await run(trial_config)
            trial = job.job_dir / trial_config.trial_name
            try:
                result = await run(trial_config)
            except asyncio.CancelledError:
                _noted(
                    trial, to
                )  # and sent with the next: whoever stops a job does not wait for it
                raise
            if result is not None and _noted(trial, to):
                await asyncio.to_thread(_sent, to)
            return result

        queue._execute_trial_with_retries = run_and_register

    async def on_job_end(self, job_result):
        if self.to is not None:  # once more, for what did not get there
            await asyncio.to_thread(_sent, self.to)


def _sent(to: str) -> None:
    try:
        send(to)
    except Exception as error:  # noqa: BLE001 - nor may this
        print(f"The records of finished episodes wait: {error!r}", flush=True)


def _noted(trial: Path, to: str) -> bool:
    try:
        note(trial, to)
    except Exception as error:  # noqa: BLE001 - whatever goes wrong here must not cost the episode
        print(f"{trial.name} is not registered: {error!r}", flush=True)
        return False
    return True


# ---- holding a package against it ----------------------------------------------------------------


def bench_of(package: Path) -> str | None:
    """The bench of the episodes in the ``package``."""
    with opened(Path(package)) as folder:
        return (read_json(folder / "summary.json").get("setup") or {}).get("bench")


def held_against(package: Path, to: str) -> tuple[list[str], str]:
    """What of the ``package`` is not as it was registered at ``to``, a line each; and a line on how many of its
    episodes were. ConnectionError when nobody answers there."""
    wrong, missing, records = [], [], list(records_in(package))
    for place, record in records:
        if (kept := _kept(to, record["id"])) is None:
            missing.append(place)
        wrong += [f"{place}: {why}" for why in _unlike(record, kept or {})]
    known = (
        f"{len(records) - len(missing)} of {len(records)} episodes were registered when they ended"
    )
    return wrong, known + (f"; not {', '.join(missing)}" if missing else "")


def _kept(to: str, episode: str) -> dict | None:
    try:
        answer = requests.get(f"{to.rstrip('/')}/{episode}", timeout=_ANSWER_S)
        if answer.status_code == requests.codes.not_found:
            return None
        answer.raise_for_status()
        return answer.json()
    except requests.RequestException as error:
        raise ConnectionError(f"{to} does not say what was registered: {error}") from None


def _unlike(record: dict, kept: dict) -> Iterator[str]:
    for field, what in _COMPARED.items():
        if field in kept and kept[field] != record.get(field):
            yield f"not the {what} that was registered when it ended"
