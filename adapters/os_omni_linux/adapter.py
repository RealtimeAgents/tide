"""OS-Omni (arXiv 2611.34232), the Linux track: work in GIMP, Blender, LibreOffice, Thunderbird, Wireshark, Zotero
and others, on the authors' own machine (image.py)."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from pathlib import Path

from kit import TaskFolder
from os_omni import original
from osworld.adapter import FILES, PASSWORD, fetched

SOURCES = (original.CODE,)
HERE = Path(__file__).parent
# The authors' machine has 4 GB and 4 processors (Ubuntu.vmx), as tide's have.
COMPUTER = {"image": "os-omni-linux", "made_by": "uv run adapters/os_omni_linux/image.py"}
# How often their set-up asks, once a second, whether LibreOffice is up. They give it 6 times and begin with a machine on
# which it was used before; on this one, which has just started, it took about twenty seconds.
LIBREOFFICE_TRIES = 90


def tasks(bench: Path) -> Iterator[TaskFolder]:
    for name, spec in original.specs(bench, "linux").items():
        if why_not(spec):
            continue
        params = spec["init"]["params"]
        if "startup_wait_seconds" in params:
            params["startup_wait_seconds"] = LIBREOFFICE_TRIES
        # Most documents that the tasks begin with are OSWorld's.
        addresses = sorted(set(re.findall(rf'{FILES}main/[^\s"\\]+', json.dumps(spec["init"]))))
        files = {url: f"{number}{Path(url).suffix}" for number, url in enumerate(addresses)}
        yield original.folder(
            bench,
            "linux",
            name,
            spec,
            grade=HERE / "grade.py",
            case={"files": files},
            told=PASSWORD,  # in the same words (platforms/linux/agent/prompt_builder.py)
            desktop={"computer": COMPUTER},
            tests={
                "one_script.py": HERE.parent / "one_script.py",
                "judge.py": HERE / "judge.py",
                "judge.py.lock": HERE / "judge.py.lock",
                **{f"files/{file}": fetched(url) for url, file in files.items()},
            },
        )


def why_not(spec: dict) -> str | None:
    """Why the task is left out."""
    if spec["init"]["initializer_id"].startswith("initializers.linux.deltachat:"):
        return "its set-up runs deltachat_guest_seed.py, which is neither in the repository nor in the image"
    return None
