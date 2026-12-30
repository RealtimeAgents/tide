"""The images that guests with Windows start from. Each is made once and stays switched off.

The first, IMAGE, is Microsoft's evaluation of Windows 11 Enterprise with Google Chrome and what tide needs
there, and the applications that were asked for. Every product to be tested gets one of its own, which holds
only what the product's installation changed on that. An episode changes nothing on either (guest.py). What
an image has on it, and what it was made from, stands in a file beside its disk (identity).
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
import tempfile
import time
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, suppress
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from urllib.parse import unquote
from uuid import uuid4

import requests

from tide.direct.guest import GuestError
from tide.direct.image import check_has, check_made_from
from tide.direct.product import Product
from tide.direct.software import Software
from tide.direct.ssh import public_key
from tide.direct.windows.desktop import CHROME_SWITCHES
from tide.direct.windows.guest import WindowsGuest, windows_machine
from tide.sandbox.machine import Equipment
from tide.sandbox.virtual_machine import problem, with_tools
from tide.tasks.folder import Task, problems

IMAGE = "tide-windows"
DISK = "64G"  # its size as Windows sees it; the file is as large as what is on it
# Each is a file with its SHA-256. Microsoft's disk is 7 GB.
WINDOWS = (
    (
        "https://software-static.download.prss.microsoft.com/dbazure/888969d5-f34g-4e03-ac9d-1f9786c66749/"
        "26200.6584.250915-1905.25h2_ge_release_svc_refresh_CLIENTENTERPRISEEVAL_OEMRET_x64FRE_en-us.iso"
    ),
    "a61adeab895ef5a4db436e0a7011c92a2ff17bb0357f58b13bbc4062e535e7b9",
)
EVALUATION = timedelta(days=90)  # after which it switches itself off every hour
GIT = (
    "https://github.com/git-for-windows/git/releases/download/v2.56.1.windows.2/Git-2.56.1.2-64-bit.exe",
    "4666c08263a3d9e2b2631cc27a4b4b4fac67ce9815470b8fe10219dc09bd8b1f",
)
# Git's own SSH comes from this package, but for the server, and its libraries from the other, but for one.
SSH_SERVER = (
    "https://repo.msys2.org/msys/x86_64/openssh-10.6p2-4-x86_64.pkg.tar.zst",
    "2cc4c9ad8e83ebda62dfd5f47fe420384e11c0fabec11f887e990cfcef3f4366",
)
SSH_LIBRARY = (
    "https://repo.msys2.org/msys/x86_64/heimdal-libs-7.8.0-9-x86_64.pkg.tar.zst",
    "3eec1380997532749af3c25e3ae527260fe31319bd0e6841167c0bcca66e5c25",
)
SSH_FILES = {
    SSH_SERVER: (
        "usr/bin/sshd.exe",
        "usr/lib/ssh/sshd-auth.exe",
        "usr/lib/ssh/sshd-session.exe",
    ),
    SSH_LIBRARY: ("usr/bin/msys-kafs-0.dll",),
}
# The guest fetches the rest by itself. Python, the Codex CLI and ffmpeg are those of a Mac (../image.py).
PYTHON = (
    (
        "https://github.com/astral-sh/python-build-standalone/releases/download/20261215/"
        "cpython-3.12.16%2B20261215-x86_64-pc-windows-msvc-install_only_stripped.tar.gz"
    ),
    "51ce1061f62891598a63d3adefd55d4e6381ac82f2d2dbc7fe352511789831da",
)
CODEX = (
    (
        "https://github.com/openai/codex/releases/download/rust-v0.180.0/"
        "codex-package-x86_64-pc-windows-msvc.tar.gz"
    ),
    "d2a45511115ca306fe7827d55e202af3ac25a200962a6ac4cdbb35a621dcfa8b",
)
FFMPEG = (
    "https://github.com/eugeneware/ffmpeg-static/releases/download/b6.1.1/ffmpeg-win32-x64.gz",
    "8883a3dffbd0a16cf4ef95206ea05283f78908dbfb118f73c83f4951dcc06d77",
)
CHROME = (
    (
        "https://dl.google.com/release2/chrome/heozedttcijaqlsmbnaqw5ksja_159.0.8154.113/"
        "159.0.8154.113_chrome_installer_uncompressed.exe"
    ),
    "4e16a0e8bc94b24c0218ddc69caf5cb1c053026f4d4249a242e65dc3e965137c",
)
# Microsoft's runtime of C++, which many programs need and a new Windows lacks.
RUNTIME = (
    (
        "https://download.visualstudio.microsoft.com/download/pr/78d061c5-9ef3-42ab-98ed-3309d1095dc4/"
        "9C02C9ED120F671B900E6B9471D890E3B2414117A7E53F4AE2E855466FA2B7C9/VC_redist.x64.exe"
    ),
    "9c02c9ed120f671b900e6b9471d890e3b2414117a7e53f4ae2e855466fa2b7c9",
)

_DISC = Path(__file__).with_name("disc")
_PROVISION = Path(__file__).with_name("provision.sh")


def images_folder() -> Path:
    """Where the images are, in the directory tide runs in."""
    return Path.cwd() / ".cache" / "windows"


def disk_of(image: str) -> Path:
    return images_folder() / f"{image}.qcow2"


def _identity_file(image: str) -> Path:
    return images_folder() / f"{image}.json"


def identity(image: str) -> dict:
    """What ``image`` has on it: the version of ``windows`` and of the ``applications``, by the names the Start
    menu has for them, the ``apps`` that were installed for tasks and the ``product``, each of these two with its
    name, version and digest; and of the IMAGE beneath it what that was ``made_of``, ``made_on`` which day, and
    its ``id``. Empty when there is no such image."""
    file = _identity_file(image)
    return json.loads(file.read_text()) if file.is_file() else {}


def _provision() -> bytes:
    """The shell script that sets a new Windows up: provision.sh, with what it fetches."""
    values = {
        "RUNTIME": RUNTIME, "PYTHON": PYTHON, "FFMPEG": FFMPEG, "CODEX": CODEX, "CHROME": CHROME
    }  # fmt: skip
    given = [f"{name}=({url} {sha256})\n" for name, (url, sha256) in values.items()]
    given.append(f"CHROME_SWITCHES='{' '.join(CHROME_SWITCHES)}'\n")
    return "".join(given).encode() + _PROVISION.read_bytes()


def _made_of() -> str:
    """The hash of all that IMAGE is made from."""
    digest = hashlib.sha256(json.dumps([WINDOWS, GIT, *SSH_FILES.items()]).encode() + _provision())
    for file in sorted(path for path in _DISC.rglob("*") if path.is_file()):
        digest.update(str(file.relative_to(_DISC)).encode() + file.read_bytes())
    return digest.hexdigest()


# ---- before an episode -------------------------------------------------------------------------------
def _check_base() -> dict:
    """What IMAGE has on it. ValueError unless it is there, of this tide, and can still be used."""
    there, anew = identity(IMAGE), "make it with tide setup --env windows"
    if not there:
        raise ValueError(f"There is no image {IMAGE}; {anew}")
    if there["made_of"] != _made_of():
        raise ValueError(f"{IMAGE} was made by another tide than this one; {anew} --rebuild-base")
    if _today() >= date.fromisoformat(there["made_on"]) + EVALUATION:
        raise ValueError(
            f"{IMAGE} is of {there['made_on']}, and Microsoft's evaluation of Windows lasts "
            f"{EVALUATION.days} days; {anew} --rebuild-base"
        )
    return there


def check_image(image: str, product: Product) -> None:
    """ValueError unless this computer can start ``image``, and it was made from ``product`` and IMAGE as they are
    now."""
    if why := problem():
        raise ValueError(why)
    base, there = _check_base(), identity(image)
    anew = f"make it with tide setup --env windows --agent {product.folder}"
    if not there:
        raise ValueError(f"There is no image {image}; {anew}")
    check_made_from(image, there["product"], product, anew)
    if there["id"] != base["id"]:
        raise ValueError(f"{image} was made from an earlier {IMAGE}; {anew} --rebuild")


def check_applications(image: str, tasks: Iterable[Task]) -> None:
    """ValueError unless ``image`` has every application on it that the desktops of ``tasks`` name."""
    there = Equipment(image, "windows", frozenset(identity(image)["applications"]))
    if lacks := [why for task in tasks for why in problems(task, there)]:
        adds = " (tide setup --env windows --rebuild-base --app FOLDER adds an application)"
        raise ValueError("\n".join(why + adds for why in lacks))


def _today() -> date:
    return datetime.now(UTC).date()


# ---- making them -------------------------------------------------------------------------------------
def ensure_image(
    apps: list[Software], *, rebuild: bool = False, say: Callable[[str], None] = print
) -> None:
    """Make IMAGE, with ``apps`` on it. One that is there stays, unless ``rebuild``; ValueError when it is of
    no more use or lacks one of ``apps``, or when this computer runs no virtual machine."""
    if why := problem():
        raise ValueError(why)
    if identity(IMAGE) and not rebuild:
        check_has("This computer", IMAGE, _check_base(), apps)
        return
    say("Microsoft's evaluation of Windows 11 Enterprise (7 GB, once)")
    windows, own = fetched(*WINDOWS), _make_disc()

    def begin(disk: Path) -> None:
        with_tools(["qemu-img", "create", "-q", "-f", "qcow2", disk.name, DISK], disk.parent)
        say("Installing Windows")
        _install_windows(disk, windows, own)
        say("Its first start")

    def fill(guest: WindowsGuest) -> None:
        say("Setting Windows up")
        guest.run("bash -s", stdin=_provision(), timeout=1800)
        for app in apps:
            _install(guest, app, say)
            guest.run(f"rm -rf {app.place(guest)}")

    made_of = {"made_of": _made_of(), "made_on": _today().isoformat(), "id": uuid4().hex}
    made_of["apps"] = [app.identity() for app in apps]
    _make(IMAGE, begin, fill, made_of)
    say(f"Image {IMAGE} is ready")


def make_product_image(
    image: str, product: Product, *, rebuild: bool = False, say: Callable[[str], None] = print
) -> None:
    """Make ``image`` from IMAGE with the product on it; ValueError when it is there already, unless
    ``rebuild``."""
    if identity(image) and not rebuild:
        raise ValueError(f"There is an image {image} already; --rebuild makes it anew")
    base = _check_base()

    def begin(disk: Path) -> None:
        beneath = ["-b", disk_of(IMAGE).name, "-F", "qcow2"]
        with_tools(["qemu-img", "create", "-q", "-f", "qcow2", *beneath, disk.name], disk.parent)

    def fill(guest: WindowsGuest) -> None:
        _install(guest, product, say)

    kept = {name: base.get(name) for name in ("made_of", "made_on", "id", "apps")}
    _make(image, begin, fill, {"product": product.identity(), **kept})
    say(f"Image {image} is ready")


def _install(guest: WindowsGuest, software: Software, say: Callable[[str], None]) -> None:
    say(f"Installing {software.card.name} {software.card.version}")
    software.bring(guest)
    if software.run_script(guest, "install.sh", {}, log=sys.stdout.buffer, timeout=1800):
        raise GuestError(f"{software.file('install.sh')} failed")


def _make(
    image: str,
    begin: Callable[[Path], None],
    fill: Callable[[WindowsGuest], None],
    made_of: dict,
) -> None:
    """Let ``begin`` make a disk with Windows, start that for ``fill`` and switch it off. Only then does it get
    the name ``image`` and take the place of one that has it; nothing is left of it when anything fails, but
    for a picture of its screen."""
    disk = disk_of(f"{image}.new")
    disk.unlink(missing_ok=True)  # of a setup that was killed
    guest = WindowsGuest()
    try:
        begin(disk)
        with _seen(guest.picture, image):
            # The first start of a new Windows takes eight minutes, and three times as long on a busy computer.
            guest.boot(disk, keeps=True, timeout=3600)
            fill(guest)
            guest.settle()
            version = guest.run(
                "cmd //c ver"
            ).stdout.decode()  # Microsoft Windows [Version 10.0.26200.6584]
            found = {
                "windows": version.partition("Version ")[2].strip("] \r\n"),
                "applications": json.loads(guest.ask("applications", timeout=180)),
            }
            guest.shut_down()
        # Without the file beside it there is no image, so none is ever taken for another.
        _identity_file(image).unlink(missing_ok=True)
        disk.replace(disk_of(image))
        _identity_file(image).write_text(json.dumps(found | made_of, indent=1))
    except BaseException:
        guest.delete()
        disk.unlink(missing_ok=True)
        raise


@contextmanager
def _seen(take: Callable[[Path], None], image: str) -> Iterator[None]:
    """When making ``image`` fails here, ``take`` a picture of the screen, which often says why."""
    try:
        yield
    except GuestError as error:
        picture = images_folder() / f"{image}.png"
        with suppress(Exception):
            take(picture)
            error = GuestError(f"{error}\nWhat its screen showed: {picture}")
        raise error from None


def _install_windows(disk: Path, windows: Path, own: Path) -> None:
    """Start the machine from Microsoft's disk, which finds tide's beside it (disc/), and wait until that has
    put Windows on the empty ``disk`` and switched the machine off."""
    machine = windows_machine()
    try:
        machine.start(disk, discs=(windows, own), keeps=True)
        with _seen(machine.picture, IMAGE):
            for _ in range(
                60
            ):  # Microsoft's disk starts only when a key is pressed, for a few seconds
                machine.press("ret")
                time.sleep(0.5)
            machine.wait_until_off(3600)
    finally:
        machine.stop()


def _make_disc() -> Path:
    """tide's own disc, which stands beside Microsoft's: ``disc/`` with Git, the SSH server and this
    computer's key."""
    folder = images_folder()
    with tempfile.TemporaryDirectory(dir=folder) as work:
        disc = Path(work) / "disc"
        shutil.copytree(_DISC, disc)
        for file in disc.glob("tide/*.cmd"):
            file.write_bytes(file.read_bytes().replace(b"\n", b"\r\n"))
        for file in disc.glob("tide/*.reg"):  # as regedit writes them
            file.write_text(file.read_text(), "utf-16", newline="\r\n")
        (disc / "tide/authorized_keys").write_text(f"{public_key()}\n")
        shutil.copyfile(fetched(*GIT), disc / "tide/git.exe")
        server = disc / "tide/sshd"
        server.mkdir()
        for package, files in SSH_FILES.items():
            unpack = ["tar", "--zstd", "-C", str(server), "-xf", str(fetched(*package))]
            with_tools([*unpack, *files], folder)
        made = folder / "tide.iso"
        write = ["xorriso", "-as", "mkisofs", "-quiet", "-J", "-joliet-long", "-R", "-V", "TIDE"]
        with_tools([*write, "-o", str(made), str(disc)], folder)
    return made


_PIECE = 64 << 20
_AT_ONCE = 16  # Microsoft's server gives each connection little


def fetched(url: str, sha256: str) -> Path:
    """The file at ``url``, fetched the first time. GuestError when that fails."""
    file = images_folder() / "downloads" / unquote(url.rpartition("/")[2])
    if file.is_file():
        return file
    file.parent.mkdir(parents=True, exist_ok=True)
    part = file.with_name(f"{file.name}.part")

    def fetch(first: int, attempts: int = 5) -> None:
        try:
            piece = {"Range": f"bytes={first}-{first + _PIECE - 1}"}
            with requests.get(url, headers=piece, stream=True, timeout=60) as answer:
                answer.raise_for_status()
                with part.open("r+b") as whole:
                    whole.seek(first)
                    for some in answer.iter_content(1 << 20):
                        whole.write(some)
        except requests.RequestException:
            if attempts == 1:
                raise
            fetch(first, attempts - 1)

    try:
        about = requests.head(url, allow_redirects=True, timeout=60)
        about.raise_for_status()
        size = int(about.headers["Content-Length"])
        with part.open("wb") as whole:
            whole.truncate(size)
        with ThreadPoolExecutor(_AT_ONCE) as connections:
            list(connections.map(fetch, range(0, size, _PIECE)))
    except requests.RequestException as error:
        raise GuestError(f"{url} could not be fetched: {error}") from None
    with part.open("rb") as whole:
        if hashlib.file_digest(whole, "sha256").hexdigest() != sha256:
            raise GuestError(f"{url} is not the file it was")
    part.replace(file)
    return file
