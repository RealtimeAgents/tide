"""Make the computer that the tasks of OS-Omni's Linux track are played on: the authors' own Ubuntu, with what tide
needs to reach it. Once, on Linux with KVM:

    uv run adapters/os_omni_linux/image.py      # --rebuild makes it anew

It downloads the authors' machine (14 GB), or takes the one that OS_OMNI_IMAGE names, and turns its VMware disk into
one for QEMU as their docs/linux_headless.md says. What is added goes into a second disk on top. Both lie in
.cache/machines of the folder it is run in, where tide looks for them.

The machine is OSWorld's Ubuntu with more applications: its user, password and guest server are the same, so
OSWorld's own step does the rest.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # as convert.py has it
from os_omni.original import MACHINE
from osworld.image import make, wanted

from tide.sandbox.linux_vm import disk_of, images_folder
from tide.sandbox.virtual_machine import problem, with_tools

IMAGE = "os-omni-linux"


def main() -> None:
    if not wanted(IMAGE, __doc__):
        return
    if why := problem():
        sys.exit(why)
    make(IMAGE, _original(), MACHINE.sha256)


def _original() -> Path:
    """The authors' disk, its two layers in one, fetched and converted the first time."""
    there = disk_of(f"{IMAGE}-original")
    if there.exists():
        return there
    making = images_folder() / f"{IMAGE}.making"
    making.mkdir(parents=True, exist_ok=True)
    disk = MACHINE.fetch(making)
    print("Converting it", flush=True)
    part = making / there.name
    with_tools(
        ["qemu-img", "convert", "-f", "vmdk", "-O", "qcow2", str(disk), part.name],
        making,
        disk.parent,
    )
    part.chmod(0o444)
    part.rename(there)
    shutil.rmtree(making)
    return there


if __name__ == "__main__":
    main()
