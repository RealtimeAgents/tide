"""OS-Omni (arXiv 2611.34232): its tasks in web applications that its authors made for it, such as a bank, a
mailbox, a spreadsheet. The applications are only in the disk image of its Linux machine. They are taken out of
it and run in tide's own sandbox, without that machine."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tarfile
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from kit import CACHE, TaskFolder
from os_omni import original

HERE = Path(__file__).parent
HOME = "/home/user"
# Their check reads what the agent did from the log of their own runner, which tide does not write.
NEEDS_THEIR_LOG = {
    "opennavigation_route_review_2_1",
    "openslide_qa70_review_199367",
    "opentwitter_community_handoff_snap1",
}


@dataclass(frozen=True)
class Application:
    page: str  # what its shortcut on the desktop opens
    folders: tuple[str, ...]  # what it needs of the image, below the home folder
    # The profile of Chrome whose storage it begins with: the usual one, or the one of its launcher. None for a
    # launcher that was never used in the image.
    profile: str | None = "google-chrome"
    server: str = ""  # the program there that starts its server


def _files(name: str, page: str = "public/index.html", *more: str) -> Application:
    folder = f"Applications/{name}_web"
    return Application(f"file://{HOME}/{folder}/{page}", (folder, *more))


def _launched(name: str, *, used: bool = True) -> Application:
    folder = f"OpenApps/source/apps/{name}"
    page = f"file://{HOME}/{folder}/public/index.html"
    return Application(page, (folder,), profile=f"osomni-openapps/launch-{name}" if used else None)


def _served(name: str, address: str, *more: str) -> Application:
    folder = f"Applications/{name}_web"
    return Application(address, (folder, *more), server=f"{HOME}/{folder}/start-{name}-web.sh")


NODE = "OpenApps/node-v22.12.0-linux-x64"
NODE_PROGRAMS = (f"{NODE}/bin", f"{NODE}/lib")
PYTHON_PACKAGES = ".local/lib/python3.10/site-packages"  # tide's sandbox has that Python, too
# OpenDriver's set-up looks for it among the fonts of the machine. The others of its name there are damaged.
FONT = {"/usr/share/fonts/Roboto/Roboto-Regular-14.ttf": ".local/share/fonts/Roboto-Regular.ttf"}
# By the first word of a task's name.
APPLICATIONS = {
    "openbank": _files("openbank"),
    "openblender": _files("openblender", "public/index.html", "Desktop/Blender/02_recent_projects"),
    "opencode": _files("opencode"),
    "opendoc": _files("opendoc"),
    "opendriver": _served(
        "opendriver",
        "http://127.0.0.1:4320/",
        "Applications/opendriver",
        *FONT.values(),
        *NODE_PROGRAMS,
    ),
    "openfinance": _files("openfinance"),
    "openfood": _launched("openfood"),
    "openmail": _files("openmail"),
    "opennavigation": _served(
        "opennavigation",
        "http://127.0.0.1:4321/",
        "OpenApps/opennavigation",
        PYTHON_PACKAGES,
        *NODE_PROGRAMS,
    ),
    "opennote": _launched("openrednote"),
    "openphoto": _served("openphotoedit", "http://127.0.0.1:8765/public/index.html"),
    "openphotoedit": _served("openphotoedit", "http://127.0.0.1:8765/public/index.html"),
    "opensheet": _files("opensheet"),
    # Its set-up starts a server of its own there.
    "openshop": Application("http://127.0.0.1:4310/", ("Applications/openshop_web",)),
    "openslide": _files("openslide"),
    "opentrip": _files("opentrip", "OpenTrip.html", "Desktop/OpenTrip.desktop"),
    "opentwitter": _launched("opentwitter", used=False),
    "openwireshark": _files("openwireshark"),
    "openzotero": _files("openzotero"),
}
# What stands on their desktop for all of them; their set-ups look whether it is there.
DESKTOP = (
    "Desktop/webpage",
    "Desktop/attachment",
    "Applications/webpage_shortcuts",
    "OpenApps/bin",
)
# In those folders and of no use to a page: the program that shows it in a window of its own, 300 MB each
# time, and what no server of theirs imports.
NOT_COPIED = ("electron", "electron-winstaller", "numpy", "numpy.libs", "PIL", "Pillow.libs")


class Applications:
    """The applications out of the image of the Linux machine."""

    def fetch(self) -> Path:
        """The home folder with them. At the first use the image is downloaded and unpacked; what stays is
        about 1 GB."""
        there = CACHE / f"os-omni-{original.MACHINE.sha256[:12]}"
        if there.exists():
            return there
        making = there.with_name(f"{there.name}.making")
        making.mkdir(parents=True, exist_ok=True)
        disk = original.MACHINE.fetch(making)
        home = making / "home"
        shutil.rmtree(home, ignore_errors=True)
        wanted = {*DESKTOP, *(one for app in APPLICATIONS.values() for one in app.folders)}
        wanted |= {_storage(app.profile) for app in APPLICATIONS.values() if app.profile}
        places = {f"{HOME}/{one}": one for one in sorted(wanted - {*FONT.values()})} | FONT
        # A program of its own, which uv gives the packages that read such a disk.
        copy = ["uv", "run", "--script", str(HERE / "copy_from_disk.py")]
        subprocess.run(
            [*copy, str(disk), str(home), *NOT_COPIED],
            input=json.dumps(places),
            text=True,
            check=True,
        )
        home.rename(there)
        shutil.rmtree(making)
        return there


SOURCES = (original.CODE, Applications())
# tide's Chrome has one profile, with a name of its own that ~/.config/google-chrome leads to
# (tide/sandbox/linux_desktop.py). The launchers' profiles lead to it, too, so that their checks find there
# what the pages stored. One set-up only asks whether Visual Studio Code is installed, and nothing uses it.
PREPARE = """\
mkdir -p ~/.config/osomni-openapps ~/Downloads ~/.local/bin
for name in openfood openrednote opentwitter; do ln -s ../google-chrome ~/.config/osomni-openapps/launch-$name; done
tar --keep-directory-symlink -xf /tmp/home.tar -C ~  # through the link
[ ! -d ~/{node} ] || ln -s ~/{node}/bin/* ~/.local/bin/
command -v code >/dev/null || ln -s /bin/false ~/.local/bin/code
{server}
"""


def tasks(bench: Path, home: Path) -> Iterator[TaskFolder]:
    for name, spec in original.specs(bench, "web").items():
        if name in NEEDS_THEIR_LOG:
            continue
        word = name.partition("_")[0]
        pictures = (
            "initializers/linux/assets"  # which only the set-ups of OpenPhotoEdit read, 10 MB
        )
        app = APPLICATIONS[word]
        yield original.folder(
            bench,
            "web",
            name,
            spec,
            grade=HERE / "grade.py",
            case={"page": app.page, "server": app.server},
            desktop={
                "files": {"home.tar": "/tmp/home.tar"},
                "prepare": "prepare.sh",
                "windows": [{"app": "Google Chrome", "open": app.page, "at": [0, 27, 1920, 1053]}],
            },
            environment={
                "home.tar": _packed(home, word),
                "prepare.sh": PREPARE.format(node=NODE, server=app.server),
            },
            tests={f"osomni/{pictures}": bench / pictures} if word.startswith("openphoto") else {},
        )


def _storage(profile: str) -> str:
    """Where that profile of Chrome keeps what pages store."""
    return f".config/{profile}/Default/Local Storage/leveldb"


def _packed(home: Path, name: str) -> Path:
    """What the application needs in one archive, which its tasks share."""
    packed, app = home.with_name(f"{home.name}-{name}.tar"), APPLICATIONS[name]
    if not packed.exists():
        making = packed.with_suffix(f".{os.getpid()}")
        with tarfile.open(making, "w") as archive:
            for folder in (*DESKTOP, *app.folders):
                archive.add(home / folder, folder)
            if app.profile:
                archive.add(home / _storage(app.profile), _storage("google-chrome"))
        making.rename(packed)
    return packed
