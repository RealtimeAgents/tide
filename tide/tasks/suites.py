"""Versioned suite manifests: loading, validation, and semantic fingerprinting.

A suite manifest, ``<suite id>.yaml`` among a registered task catalog's suites (catalog.py),
selects an ordered subset of the registered tasks in groups. A group's ``public_category`` is a
presentation grouping and its ``execution_kind`` the family directory its tasks' packages are in,
so a suite can regroup its public taxonomy without touching a task.

A run that names no suite takes the one a registered catalog declares its default; any other
requires explicit selection.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import tomllib
from collections import Counter
from collections.abc import Container, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, StrictInt, ValidationError, model_validator

from tide.sandbox.places import HERE
from tide.tasks import catalog
from tide.tasks.adapters import TaskAdapter, TaskSource
from tide.tasks.catalog import TaskCatalog
from tide.tasks.dataset import bench_in
from tide.tasks.folder import folders_in, refuse_elsewhere
from tide.tasks.folder_task import folder_source
from tide.tasks.task_format import TASK_CONFIG, NonEmpty, NonEmptyList

# A released benchmark version is MAJOR.MINOR and is tagged in git as its catalog's release_tag.
# Older versions are reproduced from their tag; a checkout carries only its own version of every
# suite.
VERSION_PATTERN = r"[0-9]+\.[0-9]+"
# Appended to the declared version when task content no longer matches the locked suite_hash.
UNRELEASED = "+dev"


def parse_suite(selector):
    """Split ``NAME`` or ``NAME@MAJOR.MINOR`` into the suite id and the pinned version (or None)."""
    match = (
        re.fullmatch(rf"([A-Za-z0-9][A-Za-z0-9_.-]*)(?:@({VERSION_PATTERN}))?", selector)
        if isinstance(selector, str)
        else None
    )
    if match is None:
        raise ValueError(f"Invalid suite {selector!r}; use NAME or NAME@MAJOR.MINOR")
    return match.group(1), match.group(2)


def bench_of(suite: str | None) -> str | None:
    """What ``--bench`` and the results call ``suite``, with the release it pins: a package's default suite by the
    package's name, realtime-bench, and another by its own. None for none, as task folders have."""
    if suite is None:
        return None
    name, at, version = suite.partition("@")
    packages = {one.default_suite: one.name for one in catalog.catalogs() if one.default_suite}
    return f"{packages.get(name, name)}{at}{version}"


def suite_of(bench: str | None) -> str | None:
    """The suite that is called ``bench``: bench_of the other way round."""
    if bench is None:
        return None
    name, at, version = bench.partition("@")
    suites = {one.name: one.default_suite for one in catalog.catalogs() if one.default_suite}
    return f"{suites.get(name, name)}{at}{version}"


def default_suite() -> str:
    """The suite a run takes when it names none: the one default suite the registered catalogs
    declare (catalog.py TaskCatalog.default_suite)."""
    if not catalog.catalogs():
        raise ValueError(
            "No package of tasks is installed: give a task's folder, --task path/to/task, or a name that `tide list` has"
        )
    declared = [entry.default_suite for entry in catalog.catalogs() if entry.default_suite]
    if len(declared) != 1:
        raise ValueError(
            f"Name a bench: {len(declared)} installed packages of tasks bring the default one, not one"
        )
    return declared[0]


# Where a bench that an adapter wrote is looked for by its name (docs/benchmarks/README.md).
WRITTEN = Path("temp")


@dataclass(frozen=True)
class Bench:
    """A set of tasks that ``--bench`` names: the ``suite`` of a package that is installed, or ``folders``
    of tasks."""

    name: str
    suite: str | None = None
    folders: tuple[Path, ...] = ()


def find_bench(name: str, *, for_a_product: bool = False) -> Bench:
    """The bench called ``name``. A package that brings tasks is one, such as realtime-bench, by its own
    name or a suite's, with @MAJOR.MINOR for the release it must have. So is a folder of tasks, by its path
    or its name in WRITTEN. A finished product gets the tasks that the package has for its desktop."""
    for place in (Path(name), WRITTEN / name):
        if folders := folders_in(place):
            return Bench(place.name, folders=tuple(folders))
    called, at, version = name.partition("@")
    for entry in catalog.catalogs():
        desktop = bench_in(entry.desktop) if entry.desktop else None
        if desktop and called in (desktop.name, *([entry.name] if for_a_product else [])):
            if version and version != (has := desktop.version()):
                raise ValueError(f"{name} was asked for, and in {desktop.folder} is {has}")
            return Bench(desktop.name, folders=tuple(folders_in(desktop.folder)))
        if entry.name == called and entry.default_suite:
            called = entry.default_suite
        if (entry.suites / f"{called}.yaml").is_file():
            return Bench(entry.name, suite=f"{called}{at}{version}")
    raise ValueError(f"No bench is called {name}. {the_benches()}")


def benches_here() -> list[tuple[str, str, int]]:
    """The benches that ``--bench`` finds by their names: each with its release and how many tasks it has."""
    packages = [entry for entry in catalog.catalogs() if entry.default_suite]
    suites = [(entry.name, read_suite(entry.default_suite)) for entry in packages]
    found = [(name, suite.version, suite.expected_total) for name, suite in suites]
    written = Counter(path.parents[1].name for path in WRITTEN.glob("*/*/task.toml"))
    return found + [(name, "", written[name]) for name in sorted(written)]


def the_benches() -> str:
    """Which benches there are, and how to get others, for a person."""
    names = [name for name, _, _ in benches_here()]
    has = f"Here are: {', '.join(names)}" if names else "Here is none"
    return f"{has}. A folder of tasks is one too; adapters/ writes those of others (docs/benchmarks/README.md)"


def _manifest(suite_id: str) -> tuple[TaskCatalog, Path]:
    """The registered catalog with the manifest ``suite_id``, and the manifest's path; one suite
    to a name across catalogs."""
    found = None
    for task_catalog in catalog.catalogs():
        path = task_catalog.suites / f"{suite_id}.yaml"
        if path.is_file():
            if found is not None:
                raise ValueError(f"{path}: suite {suite_id!r} is also {found[1]}")
            found = task_catalog, path
    if found is None:
        folders = ", ".join(str(task_catalog.suites) for task_catalog in catalog.catalogs())
        raise SuiteManifestError(f"Suite not found: {suite_id}.yaml in {folders}")
    return found


class SuiteManifestError(ValueError):
    """A suite manifest is missing, malformed, or inconsistent with the registered tasks."""


class SuiteCategory(BaseModel):
    """One ordered task group sharing public and execution metadata."""

    model_config = ConfigDict(frozen=True)

    public_category: NonEmpty
    execution_kind: NonEmpty
    task_ids: NonEmptyList


class SuiteFile(BaseModel):
    """What a suite manifest says, checked without the tasks it names. A field that is not here is
    ignored."""

    model_config = ConfigDict(frozen=True)

    suite_id: NonEmpty
    version: Annotated[str, Field(strict=True, pattern=rf"^{VERSION_PATTERN}$")]
    # The fingerprint of the released content; the suite is unreleased without it.
    suite_hash: Annotated[str, Field(strict=True, pattern=r"^[0-9a-f]{64}$")] | None = None
    # How many tasks ``categories`` lists, in all and in each public category.
    expected_total: StrictInt
    expected_counts: dict[NonEmpty, StrictInt]
    categories: Annotated[list[SuiteCategory], Field(min_length=1)]

    @property
    def tasks(self) -> dict[str, str]:
        """The public category of each task, in order."""
        return {
            task_id: group.public_category
            for group in self.categories
            for task_id in group.task_ids
        }

    @model_validator(mode="after")
    def _check_tasks(self) -> Self:
        listed = Counter(task_id for group in self.categories for task_id in group.task_ids)
        if repeated := [task_id for task_id, times in listed.items() if times > 1]:
            raise ValueError(f"duplicate task ids: {repeated}")
        counts = dict(Counter(self.tasks.values()))
        if self.expected_counts != counts:
            raise ValueError(f"expected_counts is {self.expected_counts}, categories has {counts}")
        if self.expected_total != len(listed):
            raise ValueError(f"expected_total is {self.expected_total}, not {len(listed)}")
        return self


def read_suite(selector: str) -> SuiteFile:
    """Read the manifest of ``NAME[@VERSION]``; a pin must match the version it declares."""
    suite_id, _ = parse_suite(selector)
    _, path = _manifest(suite_id)
    try:
        suite = SuiteFile.model_validate(yaml.safe_load(path.read_text("utf-8")))
    except (OSError, yaml.YAMLError, ValidationError) as exc:
        raise SuiteManifestError(f"Suite manifest {path}: {exc}") from exc
    if suite.suite_id != suite_id:
        raise SuiteManifestError(
            f"Suite manifest {path} declares {suite.suite_id!r}, expected {suite_id!r}"
        )
    _check_pin(selector, suite.version)
    return suite


def _check_pin(selector: str, version: str) -> None:
    """Refuse ``version`` when ``selector`` pins another."""
    suite_id, pinned = parse_suite(selector)
    if pinned not in (None, version):
        task_catalog, _ = _manifest(suite_id)
        raise SuiteManifestError(
            f"{suite_id}@{pinned} was requested, but this checkout has {suite_id}@{version}; "
            f"check out git tag {task_catalog.release_tag.format(version=pinned)}"
        )


@dataclass(frozen=True)
class SuiteManifest:
    """Validated, ordered suite selection."""

    suite_id: str
    fingerprint: str
    expected_total: int
    expected_counts: tuple[tuple[str, int], ...]
    categories: tuple[SuiteCategory, ...]
    # The declared release, or ``<release>+dev`` when content differs from its locked suite_hash.
    version: str
    # The tasks of one that is no suite but task folders someone named (folder_suite); its id, its
    # fingerprint and its version are None.
    folders: Mapping[str, TaskSource] | None = None
    place: str = HERE  # where those are played (sandbox/places.py)
    left_out: tuple[str, ...] = ()  # those of the set that cannot be played there

    @property
    def hash(self) -> str:
        """Alias of ``fingerprint``, published as ``bench_hash`` in run metadata."""
        return self.fingerprint

    @property
    def task_ids(self) -> tuple[str, ...]:
        return tuple(task_id for category in self.categories for task_id in category.task_ids)

    def source(self, task_id: str, language: str | None = None) -> TaskSource:
        """The package of one of its tasks, for a user who speaks ``language``; None: the task's own."""
        if task_id not in self.task_ids:
            raise ValueError(f"{task_id} is not in {bench_of(self.suite_id)}; choose --bench")
        if language is None:
            return (catalog.task_sources() if self.folders is None else self.folders)[task_id]
        if self.folders is None:
            raise ValueError(
                f"{task_id} cannot be played in {language}: only a task given by its folder has languages"
            )
        return folder_source(self.folders[task_id].directory, language, self.place)

    def public_category(self, task_id: str) -> str:
        for group in self.categories:
            if task_id in group.task_ids:
                return group.public_category
        raise ValueError(f"Task {task_id!r} is not in suite {self.suite_id!r}")

    def execution_kind(self, task_id: str) -> str:
        for group in self.categories:
            if task_id in group.task_ids:
                return group.execution_kind
        raise ValueError(f"Task {task_id!r} is not in suite {self.suite_id!r}")


def folder_suite(
    folders: Iterable[Path],
    place: str = HERE,
    *,
    optional: Container[str] = (),
    computers: bool = True,
) -> SuiteManifest:
    """The tasks in ``folders`` (folder.py), played at ``place``, in place of a suite's. ValueError when one
    is made for another system than there is; an ``optional`` one is left out instead (refuse_elsewhere)."""
    sources = {}
    for folder in folders:
        source = _folder_source(Path(folder), place)
        if source.task_id in sources:
            raise ValueError(f"Two tasks share a name: {source.task_id}")
        sources[source.task_id] = source
    tasks = [source.adapter.task for source in sources.values()]
    left_out = refuse_elsewhere(tasks, place, optional=optional, computers=computers)
    sources = {name: source for name, source in sources.items() if name not in left_out}
    return SuiteManifest(
        suite_id=None,
        fingerprint=None,
        expected_total=len(sources),
        expected_counts=(),
        categories=tuple(
            SuiteCategory(
                public_category=source.tide.category, execution_kind="folder", task_ids=[task_id]
            )
            for task_id, source in sources.items()
        ),
        version=None,
        folders=sources,
        place=place,
        left_out=tuple(left_out),
    )


def _folder_source(folder: Path, place: str) -> TaskSource:
    file = folder / TASK_CONFIG
    try:
        said = tomllib.loads(file.read_text("utf-8")).get("metadata", {}).get("tide")
    except tomllib.TOMLDecodeError as error:
        raise ValueError(f"{file}: {error}") from None
    if said and "adapter" in said and "say" not in said:
        raise ValueError(
            f"{folder} is a task that a package registers: give its name, --task {folder.resolve().name}"
        )
    return folder_source(folder, place=place)


def named_tasks(
    name: str, suite: str | None = None, place: str = HERE
) -> tuple[SuiteManifest, tuple[str, ...]]:
    """What ``--task NAME`` means: a task's folder or a folder of them, played at ``place``, or else a
    task of ``suite``, by default the catalogs' default one."""
    if folders := folders_in(name):
        chosen = folder_suite(folders, place)
        return chosen, chosen.task_ids
    if Path(name).is_dir() or "/" in name:
        raise ValueError(f"No task in {name}: a task is a folder with a task.toml")
    chosen = load_suite(suite or default_suite())
    chosen.source(name)
    return chosen, (name,)


def _canonical_json(value) -> bytes:
    try:
        text = json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise SuiteManifestError(f"Suite metadata is not canonically serializable: {exc}") from exc
    return text.encode("utf-8")


def _normalized_source(path: Path) -> bytes:
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise SuiteManifestError(f"Could not read execution source {path}: {exc}") from exc
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        # Task assets can legitimately be binary. Hash them byte-for-byte while retaining newline
        # normalization for textual execution sources across operating systems.
        return data
    return text.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")


def _files(path: Path) -> list[Path]:
    """``path`` itself, or the files below the directory ``path`` but hidden files and caches."""
    if not path.is_dir():
        return [path]
    return [
        file
        for file in sorted(path.rglob("*"))
        if file.is_file()
        and not any(
            part.startswith(".") or part == "__pycache__" for part in file.relative_to(path).parts
        )
        and file.suffix != ".pyc"
    ]


def _package_base(task_adapter: TaskAdapter) -> Path:
    """The directory holding the adapter's top-level package: its sources are named from there,
    so that where the package is installed is not part of the fingerprint."""
    package = sys.modules[type(task_adapter).__module__.partition(".")[0]]
    # __path__, not __file__: a namespace package (PEP 420) has no __file__.
    return Path(package.__path__[0]).resolve().parent


def _semantic_fingerprint(manifest: dict, sources: list[TaskSource]) -> str:
    """The hash of the normalized manifest, the selected tasks' [metadata] and package files,
    and the execution sources of their adapters (adapters.py), source bytes newline-normalized
    so that it is the same on every operating system. Sources are read as files: loading a suite
    imports the task adapters but must never initialize a model or provider adapter."""
    digest = hashlib.sha256()

    def add(kind: str, name: str, content: bytes) -> None:
        # Length delimiters make this unambiguous even when names/content contain separators.
        for part in (kind.encode(), name.encode(), content):
            digest.update(len(part).to_bytes(8, "big"))
            digest.update(part)

    add("manifest", "normalized", _canonical_json(manifest))
    for source in sources:
        # The whole [metadata] as written, [metadata.tide] with it.
        definition = tomllib.loads((source.directory / TASK_CONFIG).read_text(encoding="utf-8"))
        add("task", source.task_id, _canonical_json(definition["metadata"]))
    # A task package's files, a game's vendored HTML, JS and assets included, are executable
    # task content: changing one changes suite_hash and invalidates stale resumable results.
    for source in sources:
        for path in _files(source.directory):
            name = f"{source.task_id}/{path.relative_to(source.directory).as_posix()}"
            add("task_file", name, _normalized_source(path))
    adapters = {source.tide.adapter: catalog.task_adapter(source) for source in sources}
    named = {}
    for task_adapter in adapters.values():
        base = _package_base(task_adapter)
        for root in task_adapter.execution_sources():
            for path in _files(root):
                named[path.resolve().relative_to(base).as_posix()] = path
    for name in sorted(named):
        add("source", name, _normalized_source(named[name]))
    return digest.hexdigest()


def load_suite(selector: str) -> SuiteManifest:
    """Load the manifest ``selector`` names and validate it against the registered tasks.

    Category and task ordering is taken from the YAML. Multiple category records may use the same
    public category with different execution kinds. ``selector`` may pin a release as
    ``NAME@MAJOR.MINOR``; unreleased content then fails to load.
    """
    suite = read_suite(selector)
    registered = catalog.task_sources()
    if unknown := sorted(set(suite.tasks) - set(registered)):
        raise SuiteManifestError(f"Suite {suite.suite_id!r} has unknown task ids: {unknown}")
    for group in suite.categories:
        for task_id in group.task_ids:
            # A catalog keeps a task's package in <root>/<family>/<task id>/.
            family = registered[task_id].directory.parent.name
            if family != group.execution_kind:
                raise SuiteManifestError(
                    f"Suite {suite.suite_id!r}: execution_kind {group.execution_kind!r} lists task "
                    f"{task_id!r}, whose package is in {family!r}"
                )

    # The hash has them in the order the categories come, not in that of the file's own field.
    expected_counts = tuple(Counter(suite.tasks.values()).items())
    normalized_manifest = {
        "suite_id": suite.suite_id,
        "expected_total": suite.expected_total,
        "expected_counts": expected_counts,
        "categories": [group.model_dump() for group in suite.categories],
    }
    fingerprint = _semantic_fingerprint(
        normalized_manifest, [registered[task_id] for task_id in suite.tasks]
    )

    # The version and its lock are release labels, not content, so they stay out of the fingerprint.
    version = suite.version
    if fingerprint != suite.suite_hash:
        version += UNRELEASED
    _check_pin(selector, version)

    return SuiteManifest(
        suite_id=suite.suite_id,
        fingerprint=fingerprint,
        expected_total=suite.expected_total,
        expected_counts=expected_counts,
        categories=tuple(suite.categories),
        version=version,
    )
