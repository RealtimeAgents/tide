"""Make the computer that OSWorld's tasks are played on: the authors' own Ubuntu, with what tide needs to reach
it. Once, on Linux with KVM:

    uv run adapters/osworld/image.py      # --rebuild makes it anew

It downloads the authors' disk (12 GB), which stays as it is, and puts what is added into a second one on top.
Both lie in .cache/machines of the folder it is run in, where tide looks for them.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shlex
import shutil
import sys
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

import requests

from tide.clock import SystemClock
from tide.direct.guest import GuestError
from tide.direct.ssh import public_key
from tide.sandbox.linux_desktop import IN_GUEST
from tide.sandbox.linux_vm import OverSsh, disk_of, identity_file, images_folder
from tide.sandbox.virtual_machine import VirtualMachine, problem, with_tools

IMAGE = "osworld"


@dataclass(frozen=True)
class Disk:
    """A disk that the authors publish, in a zip."""

    url: str
    sha256: str
    size: str  # of the download


# At the last commit there, of 2025-08-18. The authors state the same hash (docs/guest-image-status.md).
DISK = Disk(
    "https://huggingface.co/datasets/xlangai/ubuntu_osworld/resolve/"
    "a5d9c3eaae98eebf6e3a0beb84e7e47cf72ae133/Ubuntu.qcow2.zip",
    "b795b6cd4c69b252c1b4f10150a347795555032501b60fd031751ed09b896712",
    "12 GB",
)
SERVER_PORT = 5000  # of the server that the authors have in it
# Packages of one day, so that every image gets the same. The machine's own list of them stays as it is.
PACKAGES = "https://snapshot.ubuntu.com/ubuntu/20261215T000000Z"
ADDED = "openssh-server xdotool"
KEYS = "/etc/ssh/tide_keys"


def _setup(key: str) -> str:
    """What root does there, once, so that tide gets in with ``key``. It is told the time, for a machine whose
    clock stands at another day: the certificate of PACKAGES would not be valid to it."""
    return f"""
set -e
date -u -s "@$1"
export DEBIAN_FRONTEND=noninteractive
work=$(mktemp -d)
for suite in jammy jammy-updates jammy-security; do
    echo "deb [arch=amd64] {PACKAGES} $suite main universe"
done >$work/sources.list
mkdir -p $work/lists/partial
own="-o Dir::Etc::sourcelist=$work/sources.list -o Dir::Etc::sourceparts=- -o Dir::State::lists=$work/lists"
own="$own -o Acquire::Check-Valid-Until=false -o Acquire::Retries=10 -o DPkg::Lock::Timeout=600"
apt-get $own update
apt-get $own install -y --no-install-recommends {ADDED}
apt-get clean
rm -r $work
echo '{key}' >{KEYS}
echo 'AuthorizedKeysFile .ssh/authorized_keys {KEYS}' >/etc/ssh/sshd_config.d/tide.conf
systemctl enable ssh
systemctl restart ssh
# The authors' server ends while there is no desktop yet, and is started again every five seconds. On a computer that
# is busy the desktop takes longer than the five times after which systemd gives up.
mkdir -p /etc/systemd/system/osworld.service.d
printf '[Unit]\\nStartLimitIntervalSec=0\\n' >/etc/systemd/system/osworld.service.d/tide.conf
systemctl daemon-reload
"""


# The root's partition, the last one, and its file system fill the disk.
LARGER = """
part=$(findmnt -no SOURCE /)
disk=/dev/$(lsblk -no PKNAME "$part")
sfdisk --relocate gpt-bak-std "$disk"
echo ', +' | sfdisk --no-reread --force -N "$(cat /sys/class/block/${part##*/}/partition)" "$disk"
partx --update "$disk"
resize2fs "$part"
"""


def main() -> None:
    if not wanted(IMAGE, __doc__):
        return
    if why := problem():
        sys.exit(why)
    images_folder().mkdir(parents=True, exist_ok=True)
    make(IMAGE, original(IMAGE, DISK), DISK.sha256)


def wanted(image: str, about: str) -> bool:
    """Whether the command line asks for ``image`` to be made: one that is there stays, unless with --rebuild."""
    options = argparse.ArgumentParser(
        description=about, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    options.add_argument("--rebuild", action="store_true", help="make it anew if it is there")
    anew = options.parse_args().rebuild
    if anew or not (disk_of(image).exists() and identity_file(image).exists()):
        return True
    print(f"The computer {image} is there already: {disk_of(image)} (--rebuild makes it anew)")
    return False


def make(
    image: str, original: Path, sha256: str, *, password: str = "password", size: str | None = None
) -> None:
    """Make the computer ``image`` from ``original``, a disk in images_folder() with OSWorld's Ubuntu or one that
    was built on it. ``sha256`` is that of what its authors publish, and ``password`` that of its user. ``size`` is
    how large the disk is to be, such as 100G, when that is more: it takes only what is written on it."""
    disk = disk_of(f"{image}.new")
    beneath = ["-b", original.name, "-F", "qcow2"]
    large = [size] if size else []
    with_tools(
        ["qemu-img", "create", "-q", "-f", "qcow2", *beneath, disk.name, *large], disk.parent
    )
    machine = VirtualMachine(image, memory="4G", processors=4, ports=(SERVER_PORT,))
    try:
        print("Starting the authors' Ubuntu", flush=True)
        machine.start(disk, keeps=True)
        server = f"http://127.0.0.1:{machine.ports[SERVER_PORT]}"
        _until(lambda: _tell(server, "true") is not None, machine, "answers nothing")
        print(f"Adding {ADDED}", flush=True)
        # Beside the server, which gives a command two minutes.
        _tell(
            server,
            f"cat >/tmp/setup <<'END'\n{_setup(public_key())}{LARGER if size else ''}echo done\nEND",
        )
        root = f"echo {password} | sudo -S bash /tmp/setup {int(SystemClock().time())}"
        _tell(server, f"nohup sh -c {shlex.quote(root)} >/tmp/setup.log 2>&1 </dev/null &")
        said = _until(lambda: _ended(server), machine, "does not finish")
        if not said.endswith("done"):
            raise GuestError(f"The setup failed: {said[-2000:]}")
        with tempfile.TemporaryDirectory(dir="/tmp") as folder:
            guest = OverSsh(machine.ssh_port, Path(folder))
            for _ in range(
                6
            ):  # its first connection has five seconds, too few for a computer that is busy
                asked = guest.run(["python3", "-", "applications"], input=IN_GUEST.read_text())
                if asked.returncode != 255:
                    break
            if asked.returncode:
                raise GuestError(f"It takes no commands of tide's: {asked.stderr.strip()}")
            guest.run(["rm", "/tmp/setup", "/tmp/setup.log"])
        _tell(server, f"echo {password} | sudo -S poweroff")
        machine.wait_until_off(600)
    except BaseException:
        disk.unlink(missing_ok=True)
        raise
    finally:
        machine.stop()
    # Without the file beside it there is no image, so none is ever taken for another.
    identity_file(image).unlink(missing_ok=True)
    disk.replace(disk_of(image))
    made_of = hashlib.sha256((sha256 + _setup("") + (size or "")).encode()).hexdigest()
    identity = {"id": uuid4().hex, "made_of": made_of, "applications": json.loads(asked.stdout)}
    identity_file(image).write_text(json.dumps(identity, indent=1))
    print(f"The computer {image} is ready: {disk_of(image)}")


def original(image: str, disk: Disk) -> Path:
    """The authors' ``disk`` for the computer ``image``, fetched and unpacked the first time."""
    there = disk_of(f"{image}-original")
    if there.exists():
        return there
    packed = images_folder() / f"{image}-original.zip"
    if not packed.exists():
        _fetch(disk, packed.with_suffix(".zip.part"))
        packed.with_suffix(".zip.part").rename(packed)
    print("Unpacking it", flush=True)
    part = there.with_suffix(".part")
    with zipfile.ZipFile(packed) as files, part.open("wb") as whole:
        (name,) = (one for one in files.namelist() if one.endswith(".qcow2"))
        with files.open(name) as unpacked:
            shutil.copyfileobj(unpacked, whole, 1 << 22)
    part.chmod(0o444)
    part.rename(there)
    packed.unlink()
    return there


def _fetch(disk: Disk, part: Path) -> None:
    """Download the ``disk`` to ``part``, on from where an earlier try ended."""
    print(f"Downloading the authors' disk, {disk.size}, to {part.parent}", flush=True)
    while True:
        had = part.stat().st_size if part.exists() else 0
        with requests.get(
            disk.url, headers={"Range": f"bytes={had}-"}, stream=True, timeout=60
        ) as answer:
            if answer.status_code == 416:  # nothing is left
                break
            answer.raise_for_status()
            with part.open("ab") as file:
                for some in answer.iter_content(1 << 22):
                    file.write(some)
    with part.open("rb") as file:
        if hashlib.file_digest(file, "sha256").hexdigest() != disk.sha256:
            part.unlink()
            sys.exit("What was downloaded is not the disk that the authors published; try again")


def _tell(server: str, line: str) -> str | None:
    """What a shell line prints there; None while nothing answers."""
    try:
        asked = requests.post(
            f"{server}/execute", json={"command": line, "shell": True}, timeout=30
        )
        return asked.json()["output"].strip()
    except (requests.RequestException, KeyError):
        return None


def _ended(server: str) -> str | None:
    """What the setup printed, once it has ended."""
    # Not the shell of this very line, which names setup.log: the setup has the time behind its name.
    return _tell(server, "pgrep -f '/tmp/setu[p] [0-9]' >/dev/null || cat /tmp/setup.log") or None


def _until(true, machine: VirtualMachine, otherwise: str, seconds: float = 900):
    """What ``true`` returns once that is something."""
    clock = SystemClock()
    deadline = clock.monotonic() + seconds
    while not (found := true()):
        machine.check()
        if clock.monotonic() > deadline:
            raise GuestError(f"The computer {otherwise} after {seconds:g} s")
        clock.sleep(2)
    return found


if __name__ == "__main__":
    main()
