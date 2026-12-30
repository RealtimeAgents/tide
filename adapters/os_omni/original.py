"""OS-Omni's own files, for both of its adapters: the web track (this folder) and the Linux track (os_omni_linux)."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from kit import Content, Git, TaskFolder

HERE = Path(__file__).parent
CODE = Git("https://github.com/OS-Copilot/OS-Omni", "7dbf4b63a8bc1ea6c68f154caceb3ace5aa5ade1")
# People took 67 steps on average, and an agent may take 300. This leaves 25 seconds for each of the 67.
LIMIT_S = 1800


@dataclass(frozen=True)
class Machine:
    """The Linux machine as its authors have it on Hugging Face: a disk in two layers, 14 GB packed."""

    url: str
    sha256: str
    disk: str  # the uppermost layer, which names the one below it

    def fetch(self, folder: Path) -> Path:
        """That layer. It is downloaded to ``folder`` and unpacked there, to 29 GB more. Whoever has the
        archive, or the folder it unpacks to, names it in OS_OMNI_IMAGE, and it is left as it is."""
        machine = Path(os.environ.get("OS_OMNI_IMAGE") or self._download(folder)).resolve()
        if machine.is_file():
            machine = self._unpack(machine, folder)
        return machine / self.disk

    def _download(self, folder: Path) -> Path:
        archive = folder / "image.tar.zst"
        print("Downloading OS-Omni's Linux image, 14 GB, once", file=sys.stderr)
        # It goes on where an earlier try stopped.
        again = ["-C", "-", "--retry", "20"]
        subprocess.run(["curl", "-fL", *again, "-o", str(archive), self.url], check=True)
        return archive

    def _unpack(self, archive: Path, folder: Path) -> Path:
        print("Unpacking it, for some minutes", file=sys.stderr)
        with archive.open("rb") as file:
            if hashlib.file_digest(file, "sha256").hexdigest() != self.sha256:
                raise ValueError(
                    f"{archive} is not the image that is meant: remove it and try again"
                )
        subprocess.run(["tar", "--zstd", "-xf", str(archive), "-C", str(folder)], check=True)
        return folder / "Ubuntu-x86"


MACHINE = Machine(
    "https://huggingface.co/datasets/Cloudriver/OS-Omni-VM/resolve/main/linux/v3/"
    "os-omni-linux-ubuntu-x86-vm-20260831-v3.tar.zst",
    "8444f2e7396c3a0d64e989e4ee81906a3cf548b0ec3facdac364a012474381be",
    "Ubuntu-cl3-compact-000001.vmdk",
)


def specs(bench: Path, track: str) -> dict[str, dict]:
    """The tasks of ``track`` as they wrote them, by the names of their files."""
    files = sorted((bench / "tasks/v1" / track).glob("*.yaml"))
    return {file.stem: yaml.safe_load(file.read_text("utf-8")) for file in files}


def folder(
    bench: Path,
    track: str,
    name: str,
    spec: dict,
    *,
    grade: Path,
    desktop: Mapping[str, Any],
    case: Mapping[str, Any],
    environment: Mapping[str, Content] | None = None,
    tests: Mapping[str, Content] | None = None,
    told: str = "",
) -> TaskFolder:
    """One of their tasks. ``case`` is what the track's own ``grade`` needs to know beside the task itself, and
    ``told`` what their agents are told beside it."""
    parts = ("task_id", "instruction", "init", "evaluation", "metadata")
    case = {**case, **{part: spec[part] for part in parts}}
    return TaskFolder(
        name=re.sub(r"[^a-z0-9]+", "-", name.lower()),
        say=[
            {
                "id": "done",
                "text": " ".join(f"{spec['instruction']} {told}".split()),
                "limit_s": LIMIT_S,
                "judged": "once",
            }
        ],
        grade=grade,
        desktop=desktop,
        environment=environment or {},
        tests={
            "case.json": json.dumps(case, ensure_ascii=False, indent=1),
            "theirs.py": HERE / "theirs.py",
            "osomni": _code(bench),
            **(tests or {}),
        },
        origin={"id": spec["task_id"], "track": track, "real_time": False},
    )


def _code(bench: Path) -> Path:
    """Their set-ups and checks for Linux, with what these import, and their way to run a check."""
    there = bench.with_name(f"{bench.name}-for-linux")
    if not there.exists():
        making = there.with_name(f"{there.name}.{os.getpid()}")
        others = shutil.ignore_patterns("android", "ios", "windows")
        linux = bench / "platforms/linux"
        for package in ("core/evaluation", "core/init", "evaluators"):
            shutil.copytree(bench / package, making / package, ignore=others)
        for file in (
            *bench.glob("core/__init__.py"),
            *bench.glob("initializers/__init__.py"),
            *bench.glob("initializers/linux/*.py"),
            *bench.glob("platforms/**/__init__.py"),
            *linux.glob("office_*/*.py"),
            linux / "guest/runtime_server.py",
            linux / "runners/evaluation.py",
            linux / "runtime_env/controller.py",
        ):
            copy = making / file.relative_to(bench)
            copy.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(file, copy)
        making.rename(there)
    return there
