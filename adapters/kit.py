"""What every adapter is made of: where the original comes from, and the task folders it becomes.

An adapter is a folder here with an adapter.py that has two things:

    SOURCES = (Git("https://github.com/someone/bench", "<commit>"),)

    def tasks(bench: Path) -> Iterator[TaskFolder]:     # one folder for each of SOURCES, in their order
        yield TaskFolder(name="...", say=[...], grade=..., environment={...})

convert.py does the rest: it fetches the sources, writes the folders and has tide load each, so that a
mistake is named there and not in a run. The original's tasks are not in this repository: whoever converts
them downloads them from their authors.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import toml
import yaml

CACHE = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "tide/adapters"
# A file: its text, or where it lies; a folder is copied with all that is in it. What takes time to make, such as
# speech, is a function that returns one of them, called only when the task is written.
Content = str | Path | Callable[[], Path]


@dataclass(frozen=True)
class Git:
    """A Git repository at one commit, GitHub's or a dataset's of Hugging Face. ``paths`` are the folders
    to fetch of one that is too large to have whole."""

    url: str
    commit: str
    paths: tuple[str, ...] = ()

    def fetch(self) -> Path:
        """Its files on this computer, downloaded at the first use."""
        name = self.url.rstrip("/").rsplit("/", 1)[-1].removesuffix(".git")
        there = CACHE / f"{name}-{self.commit[:12]}"
        if there.exists():
            return there
        making = there.with_name(f"{there.name}.{os.getpid()}")
        making.mkdir(parents=True)
        try:
            self._git(making, "init", "-q")
            self._git(making, "remote", "add", "origin", self.url)
            if self.paths:
                self._git(making, "sparse-checkout", "set", *self.paths)
            few = ["--filter=blob:none"] if self.paths else []
            self._git(making, "fetch", "-q", "--depth", "1", *few, "origin", self.commit)
            self._git(making, "checkout", "-q", "FETCH_HEAD")
            making.rename(there)
        finally:
            shutil.rmtree(making, ignore_errors=True)
        return there

    @staticmethod
    def _git(folder: Path, *what: str) -> None:
        subprocess.run(["git", "-C", str(folder), *what], check=True)


@dataclass(frozen=True)
class TaskFolder:
    """One task, as docs/write_a_task.md describes its files."""

    name: str
    say: Sequence[Mapping[str, Any]]  # the sentences, each with its text
    grade: Content  # tests/grade.py
    desktop: Mapping[str, Any]  # environment/desktop.yaml
    environment: Mapping[str, Content] = field(default_factory=dict)  # what else is beside that
    tests: Mapping[str, Content] = field(default_factory=dict)  # beside grade.py, such as plays.py
    language: str = "en"
    translations: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)
    tide: Mapping[str, Any] = field(default_factory=dict)  # other fields of [metadata.tide]
    default: bool = True  # whether it is written without --all, for a task apart from the others
    # Whether it takes hearing. Few agents have it, so convert.py writes it only with --sound, or where it is
    # named; tide refuses one whose card does not say that it hears.
    sound: bool = False
    origin: Mapping[str, Any] = field(
        default_factory=dict
    )  # the original's id, difficulty and such

    def write(self, output: Path) -> Path:
        """Put it into ``output``, in place of one of its name that an adapter wrote before."""
        folder = output / self.name
        if folder.exists():
            if not (folder / "task.toml").is_file():
                raise FileExistsError(f"{folder} is no task's folder: choose another --output")
            shutil.rmtree(folder)
        say = [dict(line) for line in self.say]
        # held_page.py's page holds its own state.
        held = {"reload_starts_over": True} if "held_page.py" in self.environment else {}
        hearing = {"needs_sound": True} if self.sound else {}
        tide = {"language": self.language, "say": say, **held, **hearing, **self.tide}
        if self.translations:
            tide["translations"] = {name: dict(words) for name, words in self.translations.items()}
        card = {"metadata": {"tide": tide, "origin": dict(self.origin)}}
        files = {
            "task.toml": toml.dumps(card),
            "instruction.md": "\n".join(line["text"] for line in say) + "\n",
            "environment/desktop.yaml": yaml.safe_dump(
                dict(self.desktop), sort_keys=False, allow_unicode=True
            ),
            **{f"environment/{name}": what for name, what in self.environment.items()},
            "tests/grade.py": self.grade,
            "tests/test.sh": "",
            **{f"tests/{name}": what for name, what in self.tests.items()},
        }
        for name, what in files.items():
            file = folder / name
            file.parent.mkdir(parents=True, exist_ok=True)
            what = what() if callable(what) else what
            if isinstance(what, str):
                file.write_text(what)
            elif what.is_dir():
                shutil.copytree(
                    what, file, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".git")
                )
            else:
                shutil.copy(what, file)
        return folder
