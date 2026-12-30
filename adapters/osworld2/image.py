"""Make the computer that the tasks of OSWorld 2.1 are played on: the authors' own Ubuntu, with what tide needs to
reach it. Once, on Linux with KVM:

    uv run adapters/osworld2/image.py      # --rebuild makes it anew

It downloads the authors' disk (15 GB), which stays as it is, and puts what is added into a second one on top.
Both lie in .cache/machines of the folder it is run in, where tide looks for them.

Its Ubuntu, user and guest server are those of the first OSWorld, so that one's own step does the rest.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # as convert.py has it
from osworld.image import Disk, make, original, wanted

from tide.sandbox.linux_vm import images_folder
from tide.sandbox.virtual_machine import problem

IMAGE = "osworld2"
# As benchmark_releases/osworld-v2.1.json of the authors names it.
DISK = Disk(
    "https://huggingface.co/datasets/xlangai/v2-image/resolve/"
    "6e16459a2feb5a8f1ed65babcfe7a2a6205d049d/osworld-v2-ubuntu-x86.qcow2.zip",
    "14b08aa7ba6c023ecb91d46de8df5de32af4d1d6bd75ea925519caf9677fc8b3",
    "15 GB",
)
PASSWORD = "osworld-public-evaluation"
SIZE = "100G"  # what the largest task asks for (volume_size); the authors make a disk for each


def main() -> None:
    if not wanted(IMAGE, __doc__):
        return
    if why := problem():
        sys.exit(why)
    images_folder().mkdir(parents=True, exist_ok=True)
    make(IMAGE, original(IMAGE, DISK), DISK.sha256, password=PASSWORD, size=SIZE)


if __name__ == "__main__":
    main()
