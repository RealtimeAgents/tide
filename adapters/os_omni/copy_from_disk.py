# /// script
# requires-python = ">=3.12"
# dependencies = ["dissect.extfs==3.15", "dissect.hypervisor==3.21", "dissect.volume==3.18"]
# ///
"""Copy files out of a virtual machine's disk, without starting it and without root:

    uv run --script copy_from_disk.py DISK.vmdk TARGET NAME_TO_SKIP...

Its input is a JSON object with the paths there and where each goes below TARGET. A program of its own, as only
it needs these packages: uv fetches them when it first runs, and tide's own environment stays without them.
"""

import json
import os
import stat
import sys
from pathlib import Path

from dissect.extfs import ExtFS
from dissect.hypervisor.disk.vmdk import VMDK
from dissect.volume.disk import Disk


def copy(node, target, skip):
    """The file or the folder ``node``, its links as they are."""
    target.parent.mkdir(parents=True, exist_ok=True)
    if node.filetype == stat.S_IFDIR:
        target.mkdir(exist_ok=True)
        for one in node.iterdir():
            if one.filename not in {".", "..", *skip}:
                copy(one, target / one.filename, skip)
    elif node.filetype == stat.S_IFLNK:
        target.symlink_to(node.link)
    elif node.filetype == stat.S_IFREG:
        target.write_bytes(node.open().read())
        os.chmod(target, stat.S_IMODE(node.inode.i_mode) | 0o600)


disk, target, *skip = sys.argv[1:]
largest = max(Disk(VMDK(Path(disk))).partitions, key=lambda partition: partition.size)
files = ExtFS(largest.open())
for path, place in json.load(sys.stdin).items():
    copy(files.get(path), Path(target, place), skip)
