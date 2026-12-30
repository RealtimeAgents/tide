"""The desktop of a task folder in the Linux sandbox: what tasks/stage.py asks of Linux, done in it."""

from __future__ import annotations

import json
import shlex
import subprocess
from collections.abc import Iterator, Sequence
from contextlib import AbstractContextManager, contextmanager, nullcontext
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING

from harbor.models.task.config import NetworkMode

from tide.entity.config import DEFAULT_TASK_SEED
from tide.sandbox.apptainer import CHROME_LOCAL_ONLY, ImageSpec, apptainer, chrome_graphics_flags
from tide.sandbox.desktop import CHROME_PREFERENCES
from tide.sandbox.lane import LANE_PORTS, isolated_task_port
from tide.tasks import stage
from tide.tasks.desktop import Running, Window
from tide.tasks.grade import Stage
from tide.tasks.serve import Place, in_container

if TYPE_CHECKING:
    from tide.sandbox.linux_machine import LinuxMachine
    from tide.tasks.folder import Task

HOME = "/home/user"
IN_GUEST = Path(__file__).with_name("desktop_in_guest.py")

# Every start of Chrome goes through this one: the menu's and the dock's too, by the entry below. Only so
# is the port there again after the agent has quit Chrome. Chrome opens it for no profile at its default
# place; a start that names no profile finds this one there, and hands over to the Chrome that runs.
_CHROME = f"{HOME}/.local/bin/google-chrome"
_START_CHROME = """#!/bin/sh
# Chrome's own sandbox needs user namespaces, which some computers do not give.
unshare -U true 2>/dev/null || set -- "$@" --no-sandbox
exec google-chrome-stable "$@" {switches}
"""
_IN_MENU = f"""[Desktop Entry]
Type=Application
Name=Google Chrome
Icon=google-chrome
Exec={_CHROME} %U
Categories=Network;WebBrowser;
MimeType=text/html;x-scheme-handler/http;x-scheme-handler/https;
"""


def chrome_port() -> int:
    """The debugging port of a folder task's Chrome on this process's lane."""
    return isolated_task_port(LANE_PORTS["CHROME_PORT"])


@contextmanager
def set_stage(
    task: Task, machine: LinuxMachine, *, seed: int = DEFAULT_TASK_SEED
) -> Iterator[Stage]:
    """Make the task's desktop on the started ``machine``, with its server, which gets ``seed``."""
    system = LinuxDesktop(SandboxGuest(machine), chrome_port())
    system.set_up_chrome(task.network)
    with stage.set_stage(task, system, seed=seed) as made:
        yield made


def applications(image: Path) -> frozenset[str]:
    """The applications ``image`` has, by the names that its menu shows and desktop.yaml gives them."""
    if not image.is_file():
        raise ValueError(f"Missing sandbox image {image}; run `tide setup --env linux`")
    listed = subprocess.run(
        [*apptainer(), "exec", "--containall", "--cleanenv", image, "python3", "-", "applications"],
        input=IN_GUEST.read_bytes(),
        capture_output=True,
        timeout=60,
        check=True,
    )
    return frozenset(json.loads(listed.stdout))


class OnThisComputer:
    """The ways between tide and a machine that shares this computer's network, by the names a Mac's
    guest has for them (direct/mac_guest.py)."""

    _lives_s: int | None = None  # after which it ends by itself, and so does what is beside it
    _ended: int | None = None  # 0 once it was deleted

    def forward(self, port: int) -> AbstractContextManager[int]:
        """The port of this computer that leads to ``port`` in the sandbox."""
        return nullcontext(port)

    def lent(self, port: int) -> AbstractContextManager[tuple[str, SimpleNamespace]]:
        """The address in the sandbox of what this computer serves at ``port``, and the way there,
        which stands as long as the sandbox."""
        return nullcontext((f"http://localhost:{port}", SimpleNamespace(poll=lambda: self._ended)))

    def ahead_s(self) -> float:
        """It has this computer's clock."""
        return 0.0

    def beside(self, image: ImageSpec) -> AbstractContextManager[Place]:
        """A place for a server that runs in ``image``: a container of its own on this computer."""
        return in_container(image, self, lives_s=self._lives_s)


class SandboxGuest(OnThisComputer):
    """The sandbox by the names a Mac's guest has, for a grade and the task's server."""

    def __init__(self, machine: LinuxMachine):
        self._machine = machine

    def run(
        self, line: str, *, stdin: bytes | None = None, timeout: float = 60, check: bool = True
    ) -> subprocess.CompletedProcess[bytes]:
        """Run a shell line as the desktop's user. RuntimeError when it fails or takes longer than
        ``timeout``. Without ``check`` both are for the caller to judge, by the exit code and
        subprocess.TimeoutExpired, and only a sandbox that is gone is a RuntimeError."""
        # 255 is Apptainer's own exit code, for an instance that does not run.
        whole = f"(\n{line}\n); code=$?; exit $((code == 255 ? 254 : code))"
        try:
            done = self._machine.run_bytes(["bash", "-c", whole], input=stdin, timeout=timeout)
        except subprocess.TimeoutExpired:
            if not check:
                raise
            raise RuntimeError(f"The sandbox did not finish within {timeout:g} s: {line}") from None
        if done.returncode == 255 or (check and done.returncode):
            said = (done.stderr or done.stdout).decode(errors="replace").strip()
            raise RuntimeError(f"The sandbox: {said or f'exit code {done.returncode}'}")
        return done

    def read(self, path: str) -> bytes:
        """What the file at ``path`` holds."""
        return self.run(f"cat {stage.quoted(path)}").stdout

    def put(self, source: Path | str, target: str) -> None:
        """Copy a file of this computer to ``target``."""
        place = stage.quoted(target)
        self.run(f'mkdir -p "$(dirname {place})" && cat > {place}', stdin=Path(source).read_bytes())


class LinuxDesktop(stage.System):
    page = Window(app="Google Chrome", name="page", at=(0, 27, 1920, 1053))  # all below the panel

    def __init__(self, guest: OnThisComputer, chrome_port: int):
        """``guest`` has the commands and files of the sandbox, too. The port is the one for its lane."""
        self.machine, self.chrome_port = guest, chrome_port

    def set_up_chrome(self, network: NetworkMode) -> None:
        """Before Chrome's first start. Without the public network it reaches this computer alone."""
        switches = [
            f"--remote-debugging-port={self.chrome_port}",
            f"--user-data-dir={HOME}/.config/google-chrome-tide",
            "--no-first-run",
            "--no-default-browser-check",
            # A page that speaks first would be silent until somebody clicked on it.
            "--autoplay-policy=no-user-gesture-required",
            # No bubbles by themselves: about the image's Chrome, which never updates, and translating. And a
            # page shows at once when it is loaded, not half a second after it has begun (paint holding).
            "--disable-features=OutdatedBuildDetector,Translate,PaintHolding",
        ]
        if network != NetworkMode.PUBLIC:
            switches.append(CHROME_LOCAL_ONLY)
        # Said outright also for the processor: a Chrome that looks for a graphics card first starts its
        # drawing anew without one, and a page with WebGL that was quicker loses its picture for good.
        graphics = chrome_graphics_flags()
        switches = f"{shlex.join(switches)} {graphics}"
        self._write(_CHROME, _START_CHROME.format(switches=switches))
        self._write(f"{HOME}/.local/share/applications/google-chrome.desktop", _IN_MENU)
        self._write(f"{HOME}/.config/google-chrome-tide/Default/Preferences", CHROME_PREFERENCES)
        self.machine.run(
            f"chmod +x {_CHROME}; mkdir -p ~/.config/google-chrome-tide; "
            "ln -sfn google-chrome-tide ~/.config/google-chrome"
        )

    def _write(self, path: str, text: str) -> None:
        self.machine.run(f"mkdir -p {Path(path).parent} && cat > {path}", stdin=text.encode())

    def prepare(self, script: Path) -> None:
        self.machine.run("bash -es", stdin=script.read_bytes(), timeout=120)

    def start(self, application: Running) -> None:
        self._ask("start", application)

    def open(self, windows: Sequence[Window]) -> tuple[list[int], list[dict]]:
        opened = self._ask("open", *reversed(windows))
        return opened[::-1], self.windows()

    def windows(self) -> list[dict]:
        return self._ask("windows")

    def still_open(self, ids: list[int]) -> set[int]:
        return {window["id"] for window in self.windows()} & set(ids)

    def _ask(self, what: str, *about: Running | Window) -> list:
        """What desktop_in_guest.py prints when it is asked ``what``."""
        words = [one.model_dump_json().replace("~/", f"{HOME}/") for one in about]
        done = self.machine.run(
            shlex.join(["python3", "-", what, *words]),
            stdin=IN_GUEST.read_bytes(),
            timeout=60 + 30 * len(about),
        )
        return json.loads(done.stdout)
