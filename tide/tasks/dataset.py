"""Which bench a folder of tasks is. Harbor's dataset.toml in it says so, with a hash of ours beside:

    [dataset]
    name = "realtimeagents/realtime-bench-desktop"
    version = "1.5"

    [metadata.tide]
    hash = "sha256:…"     # of the tasks as they were released; `tide suites` prints today's

What was played says by it which bench it was, whether --bench named that or gave its path, and which tasks the
bench has, so that a package of it can be told to be whole (evaluation/upload.py)."""

from __future__ import annotations

import hashlib
import tomllib
from dataclasses import dataclass
from pathlib import Path

from tide.tasks.folder import TaskError, fingerprint, folders_in, is_made_for

FILE = "dataset.toml"
CHANGED = (
    "+dev"  # after the version, as suites.py has it: its tasks are not those that were released
)


@dataclass(frozen=True)
class FolderBench:
    folder: Path
    name: str  # without the organization
    released: str
    locked: str | None

    def hash(self) -> str:
        digest = hashlib.sha256()
        for task in folders_in(self.folder):
            digest.update(f"{task.name}\0{fingerprint(task)}\n".encode())
        return f"sha256:{digest.hexdigest()}"

    def version(self) -> str:
        return self.released + (CHANGED if self.hash() != self.locked else "")


def bench_in(folder: Path) -> FolderBench | None:
    """The bench that the tasks in ``folder`` are; None when it does not say one. ValueError for a file that cannot
    be read."""
    file = folder / FILE
    if not file.is_file():
        return None
    try:
        said = tomllib.loads(file.read_text("utf-8"))
        name, version = said["dataset"]["name"], said["dataset"]["version"]
        locked = said.get("metadata", {}).get("tide", {}).get("hash")
        if not (isinstance(name, str) and isinstance(version, str)):
            raise TypeError("they are texts, in quotation marks")
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise ValueError(
            f"{file}: {error!r}; it needs a name and a version under [dataset]"
        ) from None
    return FolderBench(folder, name.rpartition("/")[2], version, locked)


def bench_of_task(task: Path) -> FolderBench | None:
    """The bench that the ``task``, a folder, is of; None for one of none."""
    task = task.resolve()
    places = (task.parent, task.parent.parent)  # as folders_in finds them
    return next(filter(None, map(bench_in, places)), None)


def bench_noted(task: Path, system: str) -> dict:
    """What an episode of the ``task``, a folder, says of its bench when it was played on ``system``: its name, its
    version and the tasks it has for that system. Nothing of a task that is of none."""
    if (bench := bench_of_task(task)) is None:
        return {}
    tasks = [one.name for one in folders_in(bench.folder) if _is_one_for(one, system)]
    return {"bench": bench.name, "bench_version": bench.version(), "bench_tasks": tasks}


def _is_one_for(task: Path, system: str) -> bool:
    try:
        return is_made_for(task, system)
    except TaskError:  # somebody is at work on it: that takes nothing from an episode of another
        return False
