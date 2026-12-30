"""The programs of the command line with which MacAgentBench's own checks read Notes and Reminders. The original has them
on its machine; here a task brings them. They are fetched from their authors at the first conversion."""

from __future__ import annotations

import hashlib
import io
import os
import shutil
import subprocess
import tarfile
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

from kit import CACHE, Git

# The versions of the spring in which the benchmark was made. From 0.5.1 on memo keeps its answers for five minutes.
MEMO = Git("https://github.com/antoniorodr/memo", "a93cbdf2ff4c3acf5104662195f4acb9310a1ac4")
REMINDCTL = "https://github.com/steipete/remindctl/releases/download/v0.1.1/remindctl-macos.zip"
REMINDCTL_SHA256 = "9514244e694035c80cd20ba916026577b0c44b5c0e53572f843c91f5c82532bf"
# macnotesapp, and what it and memo import. --no-deps leaves out what only macnotesapp's command line needs.
PACKAGES = (
    "macnotesapp==0.8.2", "py-applescript==1.0.3", "pyobjc-core==13.1", "pyobjc-framework-Cocoa==13.1",
    "pyobjc-framework-ScriptingBridge==13.1", "pyobjc-framework-AppleScriptKit==13.1",
    "pyobjc-framework-AppleScriptObjC==13.1", "click==8.5.1", "html2text==2025.4.15", "mistune==3.4.0",
    "chardet==5.2.0",
)  # fmt: skip
PYTHON = (
    "--python-platform",
    "aarch64-apple-darwin",
    "--python-version",
    "3.12",
)  # tide-macos has it
# One that fails says so to mac_checks.py: to the checks an error and "no such note" look the same.
STARTS = """#!/bin/sh
here=$(dirname "$0")
{line} "$@" || {{ code=$?; echo >>"${{UNANSWERED:-/dev/null}}"; exit $code; }}
"""
LINES = {
    "memo": "PYTHONPATH=$here/python python3 -c 'from memo.memo import cli; cli()'",
    "remindctl": "perl -e 'alarm shift; exec @ARGV' 10 $here/bin/remindctl",
}


@dataclass(frozen=True)
class Tools:
    """A source as kit.Git is one: fetch() gives one file, an archive of a folder with memo, remindctl and python/."""

    def fetch(self) -> Path:
        made_of = (MEMO, REMINDCTL_SHA256, PACKAGES, STARTS, LINES)
        digest = hashlib.sha256(repr(made_of).encode()).hexdigest()
        there = CACHE / f"macagentbench-tools-{digest[:12]}.tar.xz"
        if there.exists():
            return there
        making = there.with_name(f"{there.name}.{os.getpid()}")
        python = making / "python"
        python.mkdir(parents=True)
        (making / "bin").mkdir()  # remindctl looks at its own name, so that it needs a folder
        try:
            line = ["uv", "pip", "install", "-q", "--no-deps", "--target", str(python), *PYTHON]
            subprocess.run([*line, *PACKAGES], check=True)
            for name in ("memo", "memo_helpers"):
                shutil.copytree(MEMO.fetch() / "src" / name, python / name)
            with urllib.request.urlopen(REMINDCTL) as answer:
                packed = answer.read()
            if hashlib.sha256(packed).hexdigest() != REMINDCTL_SHA256:
                raise ValueError(f"{REMINDCTL} is not the file it was")
            with zipfile.ZipFile(io.BytesIO(packed)) as files:
                (making / "bin/remindctl").write_bytes(files.read("remindctl"))
            for name, line in LINES.items():
                (making / name).write_text(STARTS.format(line=line))
            for name in (*LINES, "bin/remindctl"):
                (making / name).chmod(0o755)
            archive = making / "tools.tar.xz"
            with tarfile.open(archive, "w:xz") as pack:
                for name in (*LINES, "bin", "python"):
                    pack.add(making / name, name)
            archive.rename(there)
        finally:
            shutil.rmtree(making, ignore_errors=True)
        return there
