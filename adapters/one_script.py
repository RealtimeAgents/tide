"""For a grade whose check runs as a script of uv's, in an environment of its own. uv makes one for each place that a
script lies in, and every task has a copy of the script: thousands of files for each. shared() gives all of them one
place. An adapter copies this file beside its grade.py."""

import hashlib
import shutil
import tempfile
from pathlib import Path

PLACE = Path.home() / ".cache/tide/adapters/scripts"


def shared(script: Path) -> Path:
    """The ``script`` with its lock, there. It is started in the task's folder and finds its files by that."""
    files = script, script.with_name(f"{script.name}.lock")
    digest = hashlib.sha256(b"".join(file.read_bytes() for file in files)).hexdigest()
    there = PLACE / digest[:16]
    if not there.exists():
        PLACE.mkdir(parents=True, exist_ok=True)
        making = Path(tempfile.mkdtemp(dir=PLACE))
        for file in files:
            shutil.copy(file, making)
        try:
            making.rename(there)
        except OSError:  # another episode was quicker
            shutil.rmtree(making)
    return there / script.name
