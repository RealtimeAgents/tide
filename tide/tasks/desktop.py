"""What stands on the desktop when a task begins: its desktop.yaml.

    system: macos                     # optional: the only one it is for, macos, linux or windows, where nothing
                                      # below says so
    like: everyday                    # optional: a desktop of tide's this one adds to (tide/desktops), or
                                      # by its path, such as ../shared, a folder with a desktop.yaml
    prepare: prepare.applescript      # optional: runs first, such as to write notes and appointments;
                                      # on Linux and Windows a shell script
    files:                            # copied into the guest first
      files/shopping.txt: ~/Documents/shopping.txt
    windows:                          # the front one first
      - {app: Safari, open: "https://example.org", title: Example, at: [40, 60, 1240, 860]}
      - {app: TextEdit, open: ~/Documents/shopping.txt, at: [1120, 140, 700, 700]}
      - {app: Finder, open: ~/Downloads, minimised: true}
    running:                          # started without a window
      - {app: Google Chrome, arguments: [--no-startup-window]}
    serve:                            # a page of the task's own, in Chrome (serve.py)
      command: [python3, server.py]
      begin: /episode
    computer:                         # a virtual machine of the task's own, from a disk image with a Linux
      image: osworld                  # desktop, in place of tide's (sandbox/linux_vm.py)
      made_by: uv run adapters/osworld/image.py

The page of ``serve`` fills the screen in front of all, unless one of the windows is written
``{app: Google Chrome, open: page}``: then it stands there, with that window's ``at``, ``name`` and
``minimised``.

``app`` is the application's name as its system shows it: Finder, or on Linux and Windows what the menu of its
applications says, such as Thunar File Manager or File Explorer. Google Chrome is called that on all. ``at``
is left, top, width and height in points of the guest's 1920x1080 desktop. Every agent finds the same desktop:
one that does not stand as written breaks the episode.

A folder in ``files`` brings all that is in it.

A task for several systems has here what stands on every one of them, and in a folder for each, macos/,
linux/ or windows/, a desktop.yaml with what that one adds: no system is the one that is meant when nothing
is said. The paths in it start from there, such as ../files/shopping.txt.

When the user speaks another language, desktop.LANGUAGE.yaml beside it, such as desktop.en.yaml, stands in
for it where there is one.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from tide.sandbox.apptainer import ImageSpec, recipe
from tide.tasks.serve import Serve

DESKTOPS = Path(__file__).parents[1] / "desktops"  # NAME/SYSTEM/desktop.yaml
PAGE = "page"  # what the window opens that shows the page of ``serve``


class Window(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    app: str = Field(min_length=1)
    name: str | None = None  # what grade.py calls it
    open: str | None = None  # a document or a folder in the guest, an address, or PAGE
    # AppleScript that opens the window, for one that no document stands for; in place of ``open``. On a
    # Mac only: elsewhere ``arguments`` do it.
    script: str | None = None
    arguments: tuple[str, ...] = ()  # for the application's start
    environment: dict[str, str] = Field(default_factory=dict)
    title: str | None = None  # what its title must contain before the desktop is ready
    at: tuple[int, int, int, int] | None = None
    minimised: bool = False


class Running(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    app: str = Field(min_length=1)
    arguments: tuple[str, ...] = ()


class Computer(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    image: str = Field(pattern=r"^[\w-]+$")
    made_by: str = Field(min_length=1)  # the command, for whoever has no such image yet


class DesktopCard(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    system: Literal["linux", "macos", "windows"] | None = None
    like: str | None = None
    prepare: str | None = None
    files: dict[str, str] = Field(default_factory=dict)
    windows: list[Window] = Field(default_factory=list)
    running: list[Running] = Field(default_factory=list)
    serve: Serve | None = None
    computer: Computer | None = None


@dataclass(frozen=True)
class Desktop:
    files: dict[str, Path] = field(default_factory=dict)  # in the guest: on this computer
    windows: tuple[Window, ...] = ()  # the front one first
    running: tuple[Running, ...] = ()
    prepare: tuple[Path, ...] = ()
    serve: tuple[Serve, Path] | None = None  # and the folder its command starts in
    system: str | None = None  # the only one it is for
    computer: Computer | None = None

    @property
    def image(self) -> ImageSpec | None:
        """The Linux image its server runs in, beside the machine that shows it."""
        if self.serve is None or self.serve[0].image is None:
            return None
        return recipe(self.serve[1] / self.serve[0].image)

    @property
    def applications(self) -> set[str]:
        """What a machine must have on it to show it."""
        chrome = {"Google Chrome"} if self.serve else set()
        return {one.app for one in (*self.windows, *self.running)} | chrome

    def windows_with(self, page: Window) -> tuple[Window, ...]:
        """The windows with the ``page`` of ``serve``: at the place written for it, or else in front as
        it is given, with its address, its start and where it stands on this system."""
        if all(one.open != PAGE for one in self.windows):
            return (page, *self.windows)
        shown = {"open": page.open, "arguments": page.arguments}
        return tuple(
            one.model_copy(update=shown | {"name": one.name or page.name, "at": one.at or page.at})
            if one.open == PAGE
            else one
            for one in self.windows
        )


@dataclass(frozen=True)
class VisibleWindow:
    """A window on the screen."""

    name: str | None  # as desktop.yaml calls it; None for one that was not there at the start
    app: str
    title: str
    at: tuple[int, int, int, int]


def mistakes(error: ValidationError) -> str:
    """What is wrong with a file of a task, each with its place, such as ``say.0.limit_s``."""
    return "; ".join(
        f"{'.'.join(map(str, one['loc']))}: "
        + ("there is no such field" if one["type"] == "extra_forbidden" else one["msg"])
        for one in error.errors()
    )


def load_desktop(
    folder: Path,
    system: str = "macos",
    language: str | None = None,
    *,
    _before: tuple[Path, ...] = (),
) -> Desktop:
    """The desktop in ``folder`` for ``system`` and a user who speaks ``language``: what desktop.yaml says for
    every system, in front of it what SYSTEM/desktop.yaml adds, and behind both what one of them is like,
    which is looked up in the same way. Empty when there is none of them."""
    if (folder := folder.resolve()) in _before:
        raise ValueError(f"{folder}: this desktop is like itself")
    common, own = _file_for(folder, language), _file_for(folder / system, language)
    if own and common and common.name != own.name == "desktop.yaml":
        # It must not become another language unnoticed.
        raise ValueError(f"{own.parent} has no {common.name}, and {common.parent} has")
    cards = [(_read(file), file) for file in (common, own) if file is not None]
    likes = [(card.like, file) for card, file in cards if card.like is not None]
    if len(likes) > 1:
        raise ValueError(f"like stands in both {likes[0][1]} and {likes[1][1]}: say it in one")
    desktop = Desktop()
    for like, file in likes:
        desktop = _liked(like, file, system, language, (*_before, folder))
    for card, file in cards:
        desktop = _over(desktop, card, file)
    file = cards[-1][1] if cards else folder / "desktop.yaml"
    if desktop.computer is not None and desktop.serve is not None:
        raise ValueError(f"{file}: only tide's own machines show a page (serve), not the computer")
    if pages := sum(one.open == PAGE for one in desktop.windows):
        if desktop.serve is None:
            raise ValueError(f"{file}: a window has open: page, and there is no serve to bring one")
        if pages > 1:
            raise ValueError(f"{file}: {pages} windows have open: page; the page has one window")
    try:
        desktop.image  # noqa: B018 (that it is there)
    except ValueError as error:
        raise ValueError(f"{file}: {error}") from None
    return desktop


def _file_for(folder: Path, language: str | None) -> Path | None:
    """The desktop.yaml in ``folder``, or the one it has for ``language``."""
    names = [f"desktop.{language}.yaml"] if language else []
    return next((folder / one for one in (*names, "desktop.yaml") if (folder / one).exists()), None)


def _read(file: Path) -> DesktopCard:
    try:
        return DesktopCard.model_validate(yaml.safe_load(file.read_text("utf-8")) or {})
    except ValidationError as error:
        raise ValueError(f"{file}: {mistakes(error)}") from None
    except (yaml.YAMLError, OSError, ValueError) as error:
        raise ValueError(f"{file}: {error}") from None


def _liked(
    like: str, file: Path, system: str, language: str | None, before: tuple[Path, ...]
) -> Desktop:
    """The desktop that the one in ``file`` is like: tide's of that name, or the one in that folder."""
    named = re.fullmatch(r"[\w-]+", like)
    folder = DESKTOPS / like if named else (file.parent / like).resolve()
    if not any((place / "desktop.yaml").is_file() for place in (folder, folder / system)):
        has = ", ".join(
            sorted(path.parents[1].name for path in DESKTOPS.glob(f"*/{system}/*.yaml"))
        )
        known = f"; tide has {has or 'none'} for {system}" if named else ""
        raise ValueError(f"{file}: no desktop {like}{known}")
    return load_desktop(folder, system, language, _before=before)


def _over(behind: Desktop, card: DesktopCard, file: Path) -> Desktop:
    """``behind`` with what the ``card`` in ``file`` puts in front of it."""
    folder, files = file.parent, {}
    for source, target in card.files.items():
        path = folder / source
        if path.is_dir():  # all that is in it, at the same places below the target
            inside = sorted(one for one in path.rglob("*") if one.is_file())
            files |= {
                f"{target.rstrip('/')}/{one.relative_to(path).as_posix()}": one.resolve()
                for one in inside
            }
        elif path.is_file():
            files[target] = path.resolve()
        else:
            raise ValueError(f"{file}: no file {source}")
    prepare = ()
    if card.prepare is not None:
        prepare = ((folder / card.prepare).resolve(),)
        if not prepare[0].is_file():
            raise ValueError(f"{file}: no file {card.prepare}")
    return Desktop(
        behind.files | files,
        (*card.windows, *behind.windows),
        (*behind.running, *card.running),
        (*behind.prepare, *prepare),
        behind.serve if card.serve is None else (card.serve, folder),
        card.system or behind.system,
        card.computer or behind.computer,
    )
