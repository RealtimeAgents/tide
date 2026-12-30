"""A task: a folder laid out as Harbor's tasks are, with everything that belongs to it. Its name is the
folder's.

    youtube/
      task.toml        [metadata.tide]: what is said to the agent and when (TaskCard)
      instruction.md   the same sentences, one on each line; a single one may stand here alone
      environment/
        desktop.yaml   what stands on the desktop when it begins (desktop.py)
        desktop.en.yaml   optional: the one for a user who speaks English, in place of that
        files/         the documents that desktop has
        macos/, linux/, windows/   optional: a desktop.yaml each, with what stands on that system alone
      tests/
        grade.py       reads the programs' state and judges it: one subclass of grade.Grade;
                       tasks that share one name its file in task.toml (TaskCard.grade)
        plays.py       optional: scripted plays, and how each must end (plays/check.py)
        test.sh        Harbor asks for it, and it stays empty: tide judges
      speech/en/       optional: the sounds of the sentences in English, for tide run --speech
                       (direct/speech.py)
      notes/           optional: the author's own, such as why it is as it is; no part of the task

It is played on every machine that has what its desktop asks for (``problems``): by a product on any of them
or a person on a Mac (direct/harbor.py), by a connected agent, a script or a person on Linux
(folder_task.py). Only what desktop.yaml names is copied to the guest. tests/ stays on tide's computer.
"""

from __future__ import annotations

import hashlib
import importlib.util
import inspect
import os
import re
import sys
import tomllib
from collections.abc import Collection, Container, Iterable
from dataclasses import dataclass
from difflib import get_close_matches
from pathlib import Path
from typing import Annotated, Any, Literal, get_args

from harbor.models.task.config import NetworkMode
from harbor.models.task.config import TaskConfig as HarborConfig
from harbor.models.task.task import Task as HarborTask
from pydantic import (
    BeforeValidator,
    Field,
    StrictBool,
    ValidationError,
    field_validator,
    model_validator,
)

from tide.sandbox.machine import Equipment
from tide.sandbox.places import HERE, has_sandbox, place_named
from tide.tasks.conversation import JUDGE_S, Line, Words
from tide.tasks.desktop import Desktop, load_desktop, mistakes
from tide.tasks.grade import Grade, Stage
from tide.tasks.task_format import ForAgents, Language, TideTaskConfig
from tide.tasks.user import load_user

# What Harbor asks of every task's folder, and what to know of it.
ASKED_FOR = {
    "task.toml": "",
    "instruction.md": "",
    "environment": ": put a desktop.yaml in it, which may be empty, as Git keeps no empty folder",
    "tests/test.sh": ", which Harbor asks for: an empty file will do",
}


System = Literal["macos", "linux", "windows"]


class TaskError(ValueError):
    """The folder is no task; the message says what is wrong with it."""


# A sentence in another language: its words, or with ``spoken`` a table as in ``say``.
Translation = Annotated[
    Words, BeforeValidator(lambda given: {"text": given} if isinstance(given, str) else given)
]


class TaskCard(ForAgents):
    say: list[Line] = Field(min_length=1)
    # The systems it is made for. Without it, all that have what its desktop asks for.
    systems: tuple[System, ...] | None = Field(default=None, min_length=1)
    language: Language | None = None  # of ``say`` and instruction.md
    # Every sentence by its id, for each other language that the user can speak.
    translations: dict[Language, dict[str, Translation]] = Field(default_factory=dict)
    # Whether nobody can do it without hearing what the desktop plays. An agent that does not hear
    # (interface/agent_card.py) is then refused, and not given a 0. One that does hears every task.
    needs_sound: StrictBool = False
    # What may pass off the clock in one episode, such as advertisements, before tide gives up.
    off_clock_s: float = Field(default=0, ge=0, allow_inf_nan=False)
    grade: str = "tests/grade.py"  # from the task's folder
    # Settings of the simulated user that this task needs (user.py), such as {waits_s = 3}.
    user: dict[str, Any] = Field(default_factory=dict)

    @field_validator("user")
    @classmethod
    def _describes_a_user(cls, user: dict) -> dict:
        load_user(user)
        return user

    @model_validator(mode="after")
    def _sentences_have_their_place(self) -> TaskCard:
        if len(set(self.systems or ())) != len(self.systems or ()):
            raise ValueError("systems names a system twice")
        if len({line.judged for line in self.say}) > 1 and any(
            line.judged == "once" for line in self.say[:-1]
        ):
            raise ValueError("only the last sentence can be judged once, or every one")
        if any(
            line.judged == "once" and self.say[at + 1].cuts_in
            for at, line in enumerate(self.say[:-1])
        ):
            raise ValueError("nobody cuts in on a sentence that is judged once")
        if self.say and self.say[0].cuts_in:
            raise ValueError("the first sentence has none to cut in on")
        return self

    @property
    def longest_s(self) -> float:
        """The longest an episode can take, from the first sentence on."""
        waits = sum(
            line.for_s + line.patience_s
            for line in self.say
            if (line.when or line.unless) and not line.cuts_in
        )
        # One that is judged once with another behind it is looked at while the episode goes on.
        judging = JUDGE_S * sum(line.judged == "once" for line in self.say[:-1])
        said = sum(line.limit_s + line.hold_s for line in self.say)
        return waits + judging + said + self.off_clock_s


@dataclass(frozen=True)
class Task:
    folder: Path
    card: TaskCard
    desktop: Desktop
    grade: type[Grade]
    network: NetworkMode  # network_mode of [environment], Harbor's own field
    language: str | None  # what the user speaks; None when task.toml does not say
    # Of a computer of its own (desktop.yaml), also Harbor's own fields.
    memory_mb: int = 4096
    cpus: int | float = 4

    @property
    def name(self) -> str:
        return self.folder.name


# The tasks that come with tide, for --task by their names. A checkout of tide has them, an installed package not.
EXAMPLES = Path(__file__).parents[2] / "examples/tasks"


def by_name(given: str) -> str:
    """``given``, which --task names, or the folder of the task that comes with tide under that name. A folder of
    this name in the current one goes first."""
    folder = EXAMPLES / given
    named = given == folder.name and not Path(given).exists() and (folder / "task.toml").is_file()
    return str(folder) if named else given


def folders_in(path: Path | str) -> list[Path]:
    """The task folders ``path`` names: it is one, or it holds them, or holds folders of them, such as one for each
    kind. Empty for a path that is no folder of tasks, such as the name of a registered task."""
    path = Path(path)
    if (path / "task.toml").is_file():
        return [path]
    found = {file.parent for file in path.glob("*/task.toml")}
    found |= {file.parent for file in path.glob("*/*/task.toml") if file.parents[1] not in found}
    return sorted(found)


def load_tasks(
    folders: Iterable[Path], system: str = "macos", language: str | None = None
) -> list[Task]:
    """The tasks in ``folders``, as load_task has each. TaskError with a line for every wrong one."""
    tasks, wrong = [], []
    for folder in folders:
        try:
            tasks.append(load_task(folder, system, language))
        except TaskError as error:
            wrong.append(str(error))
    if wrong:
        raise TaskError("\n".join(wrong))
    names = [task.name for task in tasks]
    if len(set(names)) != len(names):
        raise ValueError(f"Two tasks share a name: {', '.join(sorted(names))}")
    return tasks


def fingerprint(folder: Path | str) -> str:
    """The hash of all that the task in ``folder`` is made of. Two results are of the same task when theirs
    are the same. A task that names a file beside its folder, such as a grade that several share, is made
    of whatever lies there too, but for other tasks' folders. A test (test_*) changes nothing and is
    left out, as the author's notes/ are. Harbor's own hash stops at the folder."""
    folder = Path(folder).resolve()
    places = [folder]
    texts = [folder / "task.toml", *(folder / "environment").glob("**/desktop*.yaml")]
    if any(_leads_out(file, folder) for file in texts):
        others = [path for path in folder.parent.iterdir() if (path / "task.toml").is_file()]
        # What says which bench they are has a hash of them itself (dataset.py).
        others.append(folder.parent / "dataset.toml")
        beside = {path for path in folder.parent.iterdir() if not _is_of_no_task(path)}
        places += sorted(beside - {*others})
    above = _grade_above(folder)
    if above is not None:
        places += sorted(above.parent.glob("*.py"))  # with its helpers
    digest = hashlib.sha256()
    for place in places:
        for file in sorted(place.rglob("*")) if place.is_dir() else [place]:
            left = (
                "__pycache__" in file.parts
                or file.suffix == ".lock"
                or file.name.startswith("test_")
                or file.is_relative_to(folder / "notes")
            )
            if file.is_file() and not left:
                name = os.path.relpath(file, folder if place == folder else folder.parent)
                digest.update(f"{name}\0".encode() + hashlib.sha256(file.read_bytes()).digest())
    return f"sha256:{digest.hexdigest()}"


# Who made a task, in the words of a trial and of a report on it.
MADE_BY = ("task_name", "task_version", "task_authors")


def made_by(folder: Path | str) -> dict:
    """What the task in ``folder`` says of that in Harbor's own table [task] of its task.toml, by the names of
    MADE_BY: its name as "org/name", its version and its authors, each with a name and perhaps an email. A trial
    keeps it, as the task may be another by the time somebody reads the report. What is not said is not there."""
    text = (Path(folder) / "task.toml").read_text(encoding="utf-8")
    if (table := HarborConfig.model_validate_toml(text).task) is None:
        return {}
    authors = [author.model_dump(exclude_none=True) for author in table.authors]
    said = dict(zip(MADE_BY, (table.name, table.version, authors), strict=True))
    return {name: value for name, value in said.items() if value}


def _is_of_no_task(path: Path) -> bool:
    """Whether what lies beside tasks is of none: hidden, as .git is, or what tide itself writes into the folder that it
    is run in. Every job changes that."""
    if path.name.startswith(".") or path.name == "temp":
        return True
    kept = ("lock.json", "*/lock.json", "*/runs/1")  # a job, a folder of jobs, one of packages
    return path.is_dir() and any(next(path.glob(name), None) is not None for name in kept)


def _grade_above(folder: Path) -> Path | None:
    """The task's grade when it lies above the folder that the task's ``folder`` is in, as one that several kinds of
    tasks share."""
    try:
        said = tomllib.loads((folder / "task.toml").read_text("utf-8"))["metadata"]["tide"]["grade"]
        grade = (folder / said).resolve()
    except (tomllib.TOMLDecodeError, KeyError, TypeError):
        return None  # it has its own, or is none that can be read
    return None if grade.is_relative_to(folder.parent) else grade


def _leads_out(file: Path, folder: Path) -> bool:
    """Whether a path in ``file`` leaves the task's ``folder``, in which it is."""
    depth = len(file.relative_to(folder).parts) - 1
    return any(len(up) > 3 * depth for up in re.findall(r"(?:\.\./)+", file.read_text("utf-8")))


def problems(task: Task, machine: Equipment) -> list[str]:
    """Why ``task`` cannot be played on ``machine``, a line each; empty when it can. A task states no
    needs: they follow from what its desktop.yaml names."""
    desktop = task.desktop
    scripts = [script for script in desktop.prepare if script.suffix == ".applescript"]
    lacks = []
    if missing := sorted(desktop.applications - machine.applications):
        lacks.append(f"it has no {', '.join(missing)}")
    if machine.system != "macos" and (scripts or any(one.script for one in desktop.windows)):
        lacks.append("the task's desktop is made with AppleScript, which only macOS runs")
    systems = task.card.systems or (desktop.system or machine.system,)
    if machine.system not in systems:
        lacks.append(f"the task is for {' and '.join(systems)} alone")
    if desktop.computer is not None and machine.computer != desktop.computer.image:
        lacks.append("the task has a computer of its own, a virtual machine on Linux")
    has_internet = machine.system in ("macos", "windows") or machine.computer
    if has_internet and task.network == NetworkMode.NO_NETWORK:
        lacks.append("it reaches the internet, which the task forbids (network_mode)")
    return [f"{task.name} cannot be played on {machine.name}: {why}" for why in lacks]


def refuse_elsewhere(
    tasks: Collection[Task],
    place: str,
    *,
    computers: bool = True,
    optional: Container[str] = (),
) -> list[str]:
    """ValueError when one of ``tasks`` is made for another system than there is at ``place``
    (sandbox/places.py), with a line for each. Those whose names are ``optional``, as nobody asked for them one by
    one, are returned instead, unless none is left. It needs no machine and no image; what else a machine must
    have, ``problems`` tells. Without ``computers`` none can be played on a computer of its own."""
    there = place_named(place)
    lacks, refused, left_out, playable = [], [], {}, 0
    for task in tasks:
        own = task.desktop.computer.image if task.desktop.computer and computers else None
        machine = Equipment(
            there.called, there.system, task.desktop.applications, own if place == HERE else None
        )
        if not (why := problems(task, machine)):
            playable += 1
        elif task.name in optional:
            left_out[task.name] = why
        else:
            lacks += why
            refused.append(task)
    if not lacks and not playable:
        lacks, refused = [line for why in left_out.values() for line in why], tasks
    if lacks:
        ways = _elsewhere(refused, there.system)
        raise ValueError("\n".join([*lacks, *([f"Play these {ways}"] if ways else [])]))
    return list(left_out)


def is_made_for(folder: Path, system: str) -> bool:
    """Whether the task in ``folder`` can be played on some machine of ``system``."""
    task = load_task(folder, system)
    own = task.desktop.computer.image if task.desktop.computer and system == "linux" else None
    return not problems(task, Equipment(system, system, task.desktop.applications, own))


def _elsewhere(tasks: Iterable[Task], system: str) -> str:
    """Where some of the ``tasks`` can be played that cannot be on ``system``, and by which option; "" when
    nowhere."""
    ways = {
        "macos": "on a Mac: --env mac:HOST",
        "linux": "on Linux: --env linux",
        "windows": "on Windows: --env windows",
    }

    def takes(system: str, task: Task) -> bool:
        try:
            return is_made_for(task.folder, system)
        except TaskError:  # such as a desktop it is like, which there is not for that system
            return False

    made_for = [
        way
        for one, way in ways.items()
        if one != system and any(takes(one, task) for task in tasks)
    ]
    if made_for and not has_sandbox():  # tide is on a Mac, where the others are none of its places
        return "with tide on a computer with Linux"
    return ", or ".join(made_for)


def load_task(folder: Path | str, system: str = "macos", language: str | None = None) -> Task:
    """The task in ``folder``, for a machine of ``system`` (desktop.py load_desktop) and a user who
    speaks ``language``: its sentences and its desktop are those of that one. None: the task's own."""
    folder = Path(folder).resolve()
    file = folder / "task.toml"
    for name, why in ASKED_FOR.items():
        if not (folder / name).exists():
            raise TaskError(f"{folder} has no {name}{why}")
    for name in ("task.json", "verify.py"):  # evaluation/harbor/integration.py
        if (folder / "tests" / name).exists():
            raise TaskError(
                f"{folder}/tests/{name}: tide puts a file of this name there, so give yours another"
            )
    try:
        laid_out = HarborTask(folder)
    except tomllib.TOMLDecodeError as error:
        raise TaskError(f"{file}: {error}") from None
    except (OSError, ValueError) as error:
        raise TaskError(f"{folder}: {error}") from None
    ours = laid_out.config.metadata.get("tide", {})
    if "say" not in ours:
        raise TaskError(f"{file}: [metadata.tide] has no `say`, what the user says")
    if "adapter" in ours:  # tide run plays it as well, by fields of its own (task_format.py)
        others = TideTaskConfig.model_fields.keys() - TaskCard.model_fields.keys()
        ours = {name: value for name, value in ours.items() if name not in others}
    try:
        card = TaskCard.model_validate(ours)
    except ValidationError as error:
        raise TaskError(f"{file}: {mistakes(error)}") from None
    card = _with_texts(card, folder / "instruction.md", laid_out.instruction.strip())
    language = language or card.language
    card = _said_in(language, card, file)
    graded = (folder / card.grade).resolve()
    grade = _grade_of(graded)
    ids = [line.id for line in card.say]
    if len(set(ids)) != len(ids):
        raise TaskError(f"{file}: two sentences share an id: {ids}")
    asked = {name for line in card.say for name in (line.when, line.unless) if name}
    if numbers := sorted(asked & {line.id for line in card.say if line.goals}):
        raise TaskError(f"{file}: {numbers[0]} is a number, as it has goals, and no condition")
    named = {*ids, *asked}
    if taken := sorted(named & {*dir(Grade)}):
        raise TaskError(f"{file}: a condition cannot be called {taken[0]}, a method of every grade")
    missing = {name for name in named if not callable(getattr(grade, name, None))}
    if missing := sorted(missing | grade.__abstractmethods__):
        raise TaskError(
            f"{grade.__name__} in {graded} lacks {', '.join(missing)}: it has a method look, and one for "
            "every id, when and unless of task.toml"
        )
    for name in sorted(named):
        # As tide calls it, on a grade that is made: one that belongs to the class takes the state alone.
        bound = isinstance(inspect.getattr_static(grade, name), (staticmethod, classmethod))
        try:
            inspect.signature(getattr(grade, name)).bind(*[None] * (1 if bound else 2))
        except TypeError:
            raise TaskError(
                f"{grade.__name__}.{name} in {graded} takes `self` and the state that look returned"
            ) from None
    try:
        inspect.signature(grade).bind(Stage())
    except TypeError:
        raise TaskError(
            f"{grade.__name__} in {graded} is made with `stage` and nothing else"
        ) from None
    if misspelt := _misspelt(grade, named):
        raise TaskError(f"{grade.__name__} in {graded} has {misspelt}")
    if card.systems:
        _check_systems(folder, card.systems)
    try:
        desktop = load_desktop(folder / "environment", system, language)
    except ValueError as error:
        raise TaskError(str(error)) from None
    grade.language = language  # of this load alone: _grade_of makes the class anew each time
    asked = laid_out.config.environment
    given = {name: getattr(asked, name) for name in ("memory_mb", "cpus", "docker_image")}
    size = {name: value for name, value in given.items() if value is not None}
    if size and (desktop.computer is None or "docker_image" in size):
        raise TaskError(
            f"{file}: {', '.join(size)} of [environment] does nothing here: memory_mb and cpus are for a task "
            "with a computer of its own"
        )
    return Task(folder, card, desktop, grade, asked.network_mode, language, **size)


def _check_systems(folder: Path, systems: tuple[str, ...]) -> None:
    """That the task has a folder for each of its ``systems`` or, being the same on all, for none."""
    there = {system for system in get_args(System) if (folder / "environment" / system).is_dir()}
    if more := sorted(there.difference(systems)):
        raise TaskError(
            f"{folder}/environment/{more[0]} is for a system that `systems` does not name"
        )
    if there and (lacks := sorted({*systems} - there)):
        raise TaskError(
            f"{folder}: `systems` names {lacks[0]}, and there is no environment/{lacks[0]}"
        )


def _with_texts(card: TaskCard, file: Path, instruction: str) -> TaskCard:
    """``card`` with the text of its sentence, where it leaves that to ``file``, whose words are
    ``instruction``. Sentences that stand in both must be the same."""
    texts = [line.text for line in card.say]
    said = [instruction] if len(texts) == 1 else instruction.split("\n")
    if texts == [""]:
        texts = said
    if instruction == "\n".join(texts).strip():  # also when one of them has several lines
        said = texts
    if texts != said or "" in texts:
        raise TaskError(
            f"{file} must hold the text of every sentence of task.toml, one on each line"
        )
    say = [
        line.model_copy(update={"text": text}) for line, text in zip(card.say, texts, strict=True)
    ]
    return card.model_copy(update={"say": say})


def _said_in(language: str | None, card: TaskCard, file: Path) -> TaskCard:
    """``card``, of the task.toml ``file``, with its sentences in ``language``."""
    ids, own, others = [line.id for line in card.say], card.language, card.translations
    if others and own in (None, *others):
        raise TaskError(
            f"{file}: translations need `language`, the one that `say` is in, and are for others alone"
        )
    for name, words in others.items():
        wrong = [f"lacks {one}" for one in ids if one not in words]
        wrong += [f"has {one}, which is no sentence's id" for one in words if one not in ids]
        if wrong:
            raise TaskError(f"{file}: translations.{name} {', '.join(wrong)}")
    if language == own:
        return card
    if language not in others:
        has = ", ".join(filter(None, (own, *others))) or "no language"
        raise TaskError(
            f"{file.parent.name} cannot be played in {language}: its task.toml has {has}"
        )
    # With its own ``spoken`` or none: the first language's would be read out in this one.
    say = [line.model_copy(update=dict(others[language][line.id])) for line in card.say]
    return card.model_copy(update={"say": say})


def _misspelt(grade: type[Grade], conditions: Collection[str]) -> str | None:
    """A method that is nearly one tide calls, such as ``fault``, and would never be called."""
    for name in sorted({*dir(grade)} - {*dir(Grade), *conditions}):
        if not name.startswith("_") and (meant := get_close_matches(name, dir(Grade), 1, 0.85)):
            return f"`{name}`, which no sentence names; `{meant[0]}`? A helper's name begins with _"
    return None


# The modules that grades imported from their own tasks' folders.
_helpers: set[str] = set()


def _grade_of(file: Path) -> type[Grade]:
    if not file.is_file():
        raise TaskError(f"{file}: No such file")
    # Another task may have a helper of the same name, and Python would give this one that.
    while _helpers:
        sys.modules.pop(_helpers.pop(), None)
    before, own = set(sys.modules), file.resolve().parents[1]
    spec = importlib.util.spec_from_file_location("tide_task_grade", file)
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except Exception as error:
        raise TaskError(f"{file}: {type(error).__name__}: {error}") from error
    finally:
        for name in set(sys.modules) - before:
            at = getattr(sys.modules[name], "__file__", None)
            if at and Path(at).resolve().is_relative_to(own):
                _helpers.add(name)
    grades = [
        kind
        for _, kind in inspect.getmembers(module, inspect.isclass)
        if issubclass(kind, Grade) and kind.__module__ == module.__name__
    ]
    if len(grades) != 1:
        raise TaskError(f"{file} has {len(grades)} subclasses of Grade; a task has one")
    return grades[0]
