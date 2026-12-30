"""Something to install on the guest: a folder with its card, its install.sh and what that needs.

The applications tasks use are such folders (apps/, card app.yaml); so are the products to be tested,
which have more scripts (product.py). install.sh runs once, while an image is made, as the guest's
user and in the folder, and leaves the software so that it starts without asking anything. macOS
permissions are given by tide, as the card says.

What differs on another system than macOS lies in a folder of the system's name, such as ``windows/``,
whose files stand in place of those beside it. The other system's install.sh is always in there.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import TYPE_CHECKING, Literal
from uuid import uuid4

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from tide.direct.accounts import variables
from tide.sandbox.places import ELSEWHERE

if TYPE_CHECKING:
    from typing import IO

    from tide.direct.guest import Guest

APPS = Path(__file__).parent / "apps"

# "speech-recognition": macOS's own; "automation": to script other applications, which macOS asks about
# once for each of them; "folders": the user's Desktop, Documents and Downloads.
Permission = Literal[
    "accessibility",
    "screen",
    "microphone",
    "speech-recognition",
    "input",
    "automation",
    "calendars",
    "reminders",
    "folders",
]


class SoftwareCard(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    version: str
    source: str | None = None
    # What gets the permissions once install.sh has run: application bundles or bare executables.
    applications: tuple[str, ...] = ()
    permissions: tuple[Permission, ...] = ()


class Software:
    card_type = SoftwareCard
    card_file = "app.yaml"
    installed_from = "**/*"  # the files of the folder that make what is on the image
    system = "macos"

    def __init__(self, folder: Path):
        self.folder = folder
        file = self.file(self.card_file)
        try:
            self.card = self.card_type.model_validate(yaml.safe_load(file.read_text("utf-8")))
        except (yaml.YAMLError, ValidationError) as error:
            raise ValueError(f"{file}: {error}") from None

    def file(self, name: str) -> Path:
        return self.folder / name

    def identity(self) -> dict[str, str]:
        """What an image keeps of it. The digest changes with what the software is installed from and
        with what the card says of that, not with what a card has beside it, such as models."""
        card = self.card.model_dump_json(include=set(SoftwareCard.model_fields))
        digest = hashlib.sha256(card.encode())
        others = ELSEWHERE.keys() - {self.system}  # whose folders are not for this one
        for file in sorted(self.folder.glob(self.installed_from)):
            if file.relative_to(self.folder).parts[0] in others:
                continue
            if file.is_file() and file.name != self.card_file:
                digest.update(hashlib.sha256(file.read_bytes()).digest())
        return {
            "name": self.card.name,
            "version": self.card.version,
            "digest": digest.hexdigest(),
        }

    def place(self, guest: Guest) -> str:
        """Where its folder lies on the guest while a script runs."""
        return f"{guest.folder}/app"

    def bring(self, guest: Guest, copy: Path | None = None) -> None:
        """Put its folder there, or the ``copy`` of it."""
        guest.put(copy or self.folder, self.place(guest))

    def run_script(
        self, guest: Guest, name: str, values: dict[str, str], *, log: IO[bytes], timeout: float
    ) -> int:
        """Run one of the scripts in the guest and return its exit code; 0 for one it lacks."""
        if not self.file(name).is_file():
            return 0
        # A file for each run: a product that listens while it works has two at a time.
        file = f"{guest.folder}/variables-{uuid4().hex}"
        given = variables({"TIDE_PYTHON": guest.python, **values})
        guest.run(f"umask 077; cat >{file}", stdin=given)
        command = f". {file} && rm -f {file} && cd {self.place(guest)} && exec sh ./{name}"
        return guest.run(command, log=log, timeout=timeout, check=False).returncode


class SoftwareElsewhere(Software):
    """Software on one of ELSEWHERE, with the files of its folder for that in place of those beside it."""

    def __init__(self, folder: Path, system: str):
        self.system, self._own = system, folder / system
        super().__init__(folder)

    def file(self, name: str) -> Path:
        own = self._own / name
        return own if own.is_file() else super().file(name)

    def bring(self, guest: Guest, copy: Path | None = None) -> None:
        super().bring(guest, copy)
        guest.put(self._own, self.place(guest))


def find_folder(name: str, card_file: str, own: Path, kind: str) -> Path:
    """The folder ``name`` is, or the one of that name that comes with tide, in ``own``."""
    for folder in (Path(name).expanduser(), own / name):
        if (folder / card_file).is_file():
            return folder.resolve()
    known = ", ".join(sorted(path.parent.name for path in own.glob(f"*/{card_file}")))
    raise ValueError(f"No {kind} {name!r}: give its folder or one of {known}")


def load_app(name: str, system: str = "macos") -> Software:
    """The application ``name``, its folder or one that comes with tide, for a machine of ``system``."""
    folder = find_folder(name, Software.card_file, APPS, "application")
    if system == "macos":
        return Software(folder)
    if not (installs := folder / system / "install.sh").is_file():
        raise ValueError(
            f"{folder.name} cannot be installed {ELSEWHERE[system]}: it has no {installs}"
        )
    return SoftwareElsewhere(folder, system)


def own_apps() -> list[Software]:
    return [Software(path.parent) for path in sorted(APPS.glob("*/app.yaml"))]
