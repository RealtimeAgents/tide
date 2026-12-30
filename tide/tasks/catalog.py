"""Task catalogs: the directories of task packages, with their suite manifests, that installed
packages register with tide.

A package registers a TaskCatalog as a Python entry point in the CATALOG_GROUP group
("name = module:CATALOG"). tide reads every <root>/<family>/*/task.toml of every catalog, checks
its [metadata.tide] (task_format.py), and loads the task with the adapter it names
(adapters.py). A task's id is its package directory's name, one task to an id across catalogs.
A catalog may also register the leaderboard of its benchmark (evaluation/leaderboard.py).
"""

from __future__ import annotations

import dataclasses
import tomllib
from dataclasses import dataclass
from functools import cache
from importlib.metadata import entry_points
from pathlib import Path
from typing import TYPE_CHECKING

from pydantic import ValidationError

from tide.sandbox.lane import LANE_PORTS, LANE_STRIDE
from tide.sandbox.places import HERE
from tide.tasks.adapters import (
    ADAPTER_GROUP,
    TaskAdapter,
    TaskSource,
    adapter,
    registered_adapters,
    unique_entry_points,
)
from tide.tasks.contract import Task
from tide.tasks.folder_task import folder_source
from tide.tasks.task_format import TASK_CONFIG, TideTaskConfig

if TYPE_CHECKING:  # it reads the registered catalogs
    from tide.evaluation.leaderboard import Leaderboard

# The entry point group a package of tasks registers under.
CATALOG_GROUP = "tide.task_catalogs"


@dataclass(frozen=True)
class TaskCatalog:
    name: str
    root: Path  # holds <family>/<task id>/task.toml
    families: tuple[str, ...]
    suites: Path  # the suite manifests, <suite id>.yaml (suites.py)
    release_tag: str  # the git tag of a released version: a format string of {version}
    default_suite: str | None = None  # the suite a run takes when it names none
    # The same bench for a finished product, which lives on a desktop: a folder of task folders (dataset.py).
    desktop: Path | None = None
    # Its rules hold a dict and a function: they stay out of the catalog's hash, which keys the
    # cache of its task sources (_sources).
    leaderboard: Leaderboard | None = dataclasses.field(default=None, compare=False)


@cache
def catalogs() -> tuple[TaskCatalog, ...]:
    """The registered task catalogs."""
    registered = unique_entry_points(entry_points(group=CATALOG_GROUP), "task catalog")
    return tuple(registered[name].load() for name in sorted(registered))


def task_sources() -> dict[str, TaskSource]:
    """Every task package of the registered catalogs, by task id."""
    return _sources(catalogs())


@cache
def _sources(task_catalogs: tuple[TaskCatalog, ...]) -> dict[str, TaskSource]:
    sources: dict[str, TaskSource] = {}
    for task_catalog in task_catalogs:
        for family in task_catalog.families:
            for path in sorted((task_catalog.root / family).glob(f"*/{TASK_CONFIG}")):
                source = read_source(path)
                if source.task_id in sources:
                    raise ValueError(
                        f"{path}: task {source.task_id!r} is also "
                        f"{sources[source.task_id].directory / TASK_CONFIG}"
                    )
                sources[source.task_id] = source
    _task_ports(sources)  # raises for two base ports that meet on some pair of lanes
    return sources


def task_ports() -> dict[int, str]:
    """The base ports the registered tasks use, each with whose it is, for take_lane."""
    return _task_ports(task_sources())


def _task_ports(sources: dict[str, TaskSource]) -> dict[int, str]:
    """Whose each base port is that the adapters of ``sources`` declare and that their browser
    games name, by port. They and tide's own lie on distinct residues modulo the lane stride: the
    lanes share the host's network, LANE_STRIDE ports apart, so two base ports that agree modulo
    it meet on some pair of lanes. Only the adapters the tasks name are loaded, so reading one
    package's tasks imports no other's adapter."""
    claimed: dict[int, tuple[int, str]] = {}  # residue -> the port and whose it is

    def claim(port: int, whose: str, where: str = "") -> None:
        residue = port % LANE_STRIDE
        if residue in claimed:
            other, owner = claimed[residue]
            raise ValueError(
                f"{where}{whose} {port} meets {owner} {other} modulo {LANE_STRIDE}: the lanes "
                f"share the host's ports {LANE_STRIDE} apart"
            )
        claimed[residue] = (port, whose)

    for name, port in LANE_PORTS.items():
        claim(port, f"tide's lane port {name}")
    # The adapter itself, not one of its tasks: a task its adapter refuses fails when it is built,
    # and must not keep another suite from loading. An unregistered adapter declares nothing.
    registered = registered_adapters()
    for name in sorted({source.tide.adapter for source in sources.values()} & registered.keys()):
        for port in adapter(name).ports():
            claim(port, f"the task adapter {name!r}'s port")
    for source in sources.values():
        game = source.tide.browser_game
        if game is None:
            continue
        for field in ("http_port", "dbg_port"):
            claim(
                getattr(game, field),
                f"{source.task_id}'s browser_game {field}",
                f"{source.directory / TASK_CONFIG}: ",
            )
    own = LANE_PORTS.values()
    return {port: whose for port, whose in claimed.values() if port not in own}


def read_source(path: Path, place: str = HERE) -> TaskSource:
    """The task package whose task.toml is ``path``, its [metadata.tide] checked; one given by its folder
    is played at ``place``."""
    metadata = tomllib.loads(path.read_text(encoding="utf-8")).get("metadata", {})
    if "tide" not in metadata:
        raise ValueError(f"{path}: no [metadata.tide] table")
    if "say" in metadata["tide"] and "adapter" not in metadata["tide"]:
        return folder_source(path.parent, place=place)
    try:
        config = TideTaskConfig.model_validate(metadata["tide"])
    except ValidationError as exc:
        raise ValueError(f"{path}: [metadata.tide] {exc}") from exc
    return TaskSource(
        task_id=path.parent.name,
        directory=path.parent,
        tide=config,
        metadata={key: value for key, value in metadata.items() if key != "tide"},
    )


def task_adapter(source: TaskSource) -> TaskAdapter:
    """The task's own adapter, or the one it names, which must take its category."""
    if source.adapter is not None:
        return source.adapter
    path = source.directory / TASK_CONFIG
    name = source.tide.adapter
    registered = registered_adapters()
    if name not in registered:
        raise ValueError(
            f"{path}: no task adapter {name!r} is registered (registered: {sorted(registered)}). "
            "A package registers one in its pyproject.toml "
            f'[project.entry-points."{ADAPTER_GROUP}"], which takes effect once the package is '
            "reinstalled (uv sync)"
        )
    implementation = adapter(name)
    if source.tide.category not in implementation.categories:
        raise ValueError(
            f"{path}: the task adapter {name!r} takes {sorted(implementation.categories)}, "
            f"not the category {source.tide.category!r}"
        )
    return implementation


def adapter_of(task_id: str) -> TaskAdapter:
    """The adapter of the registered task ``task_id``."""
    return task_adapter(task_sources()[task_id])


def load_task(source: TaskSource) -> Task:
    """The task ``source`` defines, as its adapter builds it, with what [metadata.tide] says of
    it and its adapter's capabilities."""
    implementation = task_adapter(source)
    task = implementation.load_task(source)
    task.category = source.tide.category
    task.keys = None if source.tide.keys is None else tuple(source.tide.keys)
    task.key_down_up = source.tide.key_down_up
    interactables = source.tide.interactables
    task.interactables = (
        None if interactables is None else interactables.model_dump(exclude_none=True)
    )
    task.capabilities = implementation.capabilities
    return task


def all_tasks() -> dict[str, Task]:
    """Every task of the registered catalogs, by task id."""
    return {task_id: load_task(source) for task_id, source in task_sources().items()}
