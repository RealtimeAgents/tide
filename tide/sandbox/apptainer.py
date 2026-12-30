from __future__ import annotations

# Acceleration
"""Validated sandbox graphics and screen-recording acceleration settings."""

import os as os
import shlex as shlex
from pathlib import Path as Path
from typing import Literal as Literal


GRAPHICS_ENV = "SANDBOX_GRAPHICS_MODE"
RECORDING_ENV = "SCREEN_RECORDING_ENCODER"
_MODES = frozenset({"cpu", "gpu"})


def _mode(name: str, default: str = "cpu") -> str:
    value = os.environ.get(name, default).strip().lower()
    if value not in _MODES:
        raise ValueError(f"{name} must be cpu or gpu, got {value!r}")
    return value


def graphics_mode() -> str:
    """Return ``cpu`` (SwiftShader) or ``gpu`` (NVIDIA Vulkan through ANGLE)."""
    return _mode(GRAPHICS_ENV)


def recording_encoder() -> str:
    """Return ``cpu`` (libx264) or ``gpu`` (NVENC)."""
    return _mode(RECORDING_ENV)


def sandbox_needs_gpu() -> bool:
    """Whether the desktop instance needs the host's GPU devices and driver libraries."""
    return graphics_mode() == "gpu" or recording_encoder() == "gpu"


def gpu_backend(dev: Path = Path("/dev")) -> Literal["nvidia", "wsl_d3d12"]:
    """How the host's GPU reaches the sandbox: ``wsl_d3d12`` on WSL2, whose GPU is ``dev``/dxg
    and which Mesa's d3d12 driver renders on; ``nvidia`` elsewhere, Apptainer's --nv."""
    return "wsl_d3d12" if (dev / "dxg").exists() else "nvidia"


# Mesa's d3d12 driver takes the first adapter WSL lists, on a host with an integrated GPU that
# one rather than the NVIDIA card; this variable names the adapter to take.
D3D12_ADAPTER_ENV = "MESA_D3D12_DEFAULT_ADAPTER_NAME"


def gpu_app_environment(backend: Literal["nvidia", "wsl_d3d12"]) -> dict[str, str]:
    """The variables a desktop application in the sandbox renders on the GPU of ``backend`` with.
    They go on the application's own command: Container.command passes none on."""
    if backend == "nvidia":
        return {}
    return {
        "GALLIUM_DRIVER": "d3d12",
        D3D12_ADAPTER_ENV: os.environ.get(D3D12_ADAPTER_ENV, "NVIDIA"),
        # libd3d12 and libdxcore, which the instance binds read-only from the host (Container.start).
        "LD_LIBRARY_PATH": "/usr/lib/wsl/lib",
    }


def visible_gpus() -> dict[str, str]:
    """The host's choice among its NVIDIA GPUs, for what runs in the sandbox."""
    chosen = os.environ.get("CUDA_VISIBLE_DEVICES")
    return {} if chosen is None else {"CUDA_VISIBLE_DEVICES": chosen}


# Chrome in the sandbox resolves no name but this host's own: the sandbox shares the host's
# network, and a page's link to the outside would open a live site, whose page never
# settles long enough for a frame's interactables to bind to it (interface/look.py).
CHROME_LOCAL_ONLY = "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1"


def chrome_graphics_flags(*, explicit_cpu: bool = True) -> str:
    """Return shell-safe Chrome flags for the selected renderer.

    GPU mode disables the software rasterizer so a missing/inaccessible device fails visibly
    instead of silently producing results under a different renderer.
    """
    if graphics_mode() == "gpu" and gpu_backend() == "wsl_d3d12":
        # The Vulkan flags below need NVIDIA's Vulkan driver, which WSL2 does not give the
        # sandbox (it has no --nv there, Container.start); a browser on WSL2 renders on the CPU.
        raise RuntimeError(
            f"A browser task cannot use the GPU on WSL2 (/dev/dxg); set {GRAPHICS_ENV}=cpu"
        )
    if graphics_mode() == "cpu":
        if not explicit_cpu:
            # Ordinary web tasks keep Chrome's default renderer. Browser-game callers request
            # the explicit SwiftShader baseline because they require WebGL.
            return ""
        flags = (
            "--use-gl=angle",
            "--use-angle=swiftshader",
            "--enable-unsafe-swiftshader",
            "--ignore-gpu-blocklist",
        )
    else:
        flags = (
            "--use-gl=angle",
            "--use-angle=vulkan",
            "--enable-features=Vulkan",
            "--ignore-gpu-blocklist",
            "--enable-gpu-rasterization",
            "--disable-software-rasterizer",
        )
    return " ".join(shlex.quote(flag) for flag in flags)


def recording_codec_flags() -> str:
    """Return shell-safe ffmpeg encoder arguments for the selected recording device."""
    flags = (
        ("-c:v", "libx264", "-preset", "ultrafast")
        if recording_encoder() == "cpu"
        else ("-c:v", "h264_nvenc", "-preset", "p1", "-tune", "ll")
    )
    return " ".join(shlex.quote(flag) for flag in flags)


# Apptainer
"""Apptainer image builds, isolated instance filesystems, and command/file transport."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
import fcntl as fcntl
import hashlib as hashlib
import json as json
import logging as logging
from pathlib import Path as Path
import platform as platform
import re as re
import shutil as shutil
import subprocess as subprocess
import sys as sys
import tempfile as tempfile
import time as time

from tide.evaluation.records.run_records import write_json

# The directory that holds the installed tide package, a checkout or site-packages. The sandbox
# image builds in it, where sandbox.def's %files name its sources tide/sandbox/....
PACKAGE_PARENT = Path(__file__).resolve().parents[2]
# Google publishes no arm64 Chrome; sandbox.def pins the amd64 base image and Chrome package.
ARM64_SANDBOX_BASE = (
    "debian:bookworm@sha256:2c037a04925515fdd6ea85ea14a682d0e79931f5e9f5d07b6dbfc6ba12f9e858"
)
# Optional mirror for the pinned Chrome .deb once Google drops it from its package pool.
CHROME_MIRROR_ENV = "TIDE_CHROME_DEB_URL"


def image_folder() -> Path:
    """Where the images are, in the directory tide runs in."""
    return Path.cwd() / ".cache" / "apptainer"


def state_folder() -> Path:
    """Where this computer builds images and its containers keep their files, in the directory tide
    runs in, which other computers may share."""
    return Path.cwd() / "temp" / "apptainer" / platform.node()


def require_runtime() -> None:
    if shutil.which("apptainer") is None:
        raise RuntimeError(
            "Apptainer is unavailable. Load your cluster Apptainer module or install Apptainer, then retry."
        )


def options_from_environment() -> list[str]:
    """The variables of this process that Apptainer would take as options for a container: APPTAINER_BIND,
    which some clusters set for everybody, puts more folders of this computer into each, and
    APPTAINERENV_... passes --cleanenv. Not those that say where it keeps its files."""
    names = ("APPTAINER", "SINGULARITY")
    places = {f"{name}_{place}" for name in names for place in ("CACHEDIR", "CONFIGDIR", "TMPDIR")}
    return [name for name in sorted(os.environ) if name.startswith(names) and name not in places]


def apptainer() -> list[str]:
    """How a command that runs a container begins: it has no options but those that follow."""
    others = options_from_environment()
    return [*(["env"] if others else []), *(f"--unset={name}" for name in others), "apptainer"]


@dataclass(frozen=True)
class ImageSpec:
    """One Apptainer image: the sandbox, or one a task adapter declares (tasks/adapters.py)."""

    name: str  # the SIF is <name>.sif in image_folder(); unique among all images
    definition: Path
    context: Path  # the directory it builds in, which the definition's %files paths start from
    sources: tuple[Path, ...]  # the files and directories whose content it embeds
    env: str = ""  # the variable that may name a prebuilt SIF instead
    # The image it builds on, SANDBOX for a sandbox an adapter derives (TaskAdapter.sandbox_image):
    # its definition starts "Bootstrap: localimage" and "From: {{ SANDBOX_SIF }}", which
    # build_image fills with the base's SIF. None for an image built from scratch.
    base: ImageSpec | None = None


SANDBOX = ImageSpec(
    name="sandbox",
    definition=PACKAGE_PARENT / "tide/sandbox/images/sandbox.def",
    context=PACKAGE_PARENT,
    sources=(
        PACKAGE_PARENT / "tide/sandbox/guest_server",
        PACKAGE_PARENT / "tide/entity/actions.py",
        PACKAGE_PARENT / "tide/sandbox/images" / "scripts",
        PACKAGE_PARENT / "tide/sandbox/images" / "worldclock",
    ),
    env="SANDBOX_IMAGE",
)


def recipe(definition: Path) -> ImageSpec:
    """The image of a ``definition`` that a task brings, whose %files start from the folder it lies in.
    ValueError when that or one of these is not there."""
    definition = definition.resolve()
    if not definition.is_file():
        raise ValueError(f"No image definition {definition}")
    text = definition.read_text("utf-8")
    copied = re.findall(r"^%files[ \t]*\n((?:[^%\n].*\n|\n)*)", text, re.MULTILINE)
    lines = [line.split("#")[0].split() for part in copied for line in part.splitlines()]
    sources = tuple((definition.parent / line[0]).resolve() for line in lines if line)
    if missing := [str(source) for source in sources if not source.exists()]:
        raise ValueError(f"{definition} copies {missing[0]}, which is not there")
    # Named by what is in it: tasks of different people may give one name to two, and the many
    # folders of a converted benchmark may have the same one, which is then built once.
    unnamed = ImageSpec(definition.stem, definition, definition.parent, sources)
    return replace(unnamed, name=f"{unnamed.name}-{source_fingerprint(unnamed)[:8]}")


def image_path(spec: ImageSpec = SANDBOX) -> Path:
    override = os.environ.get(spec.env)
    if override:
        return Path(override).expanduser().resolve()
    return image_folder() / f"{spec.name}.sif"


def source_fingerprint(spec: ImageSpec, processor: str | None = None) -> str:
    """Fingerprint the sources embedded in one image, independently of any cached SIF. A derived
    image's covers its base's, so a change to the base rebuilds it too. ``processor`` is the kind it is
    built for, this computer's unless another builds it."""
    processor = processor or platform.machine()
    sources = {spec.definition}
    for source in spec.sources:
        if source.is_dir():
            sources.update(
                p for p in source.rglob("*") if p.is_file() and "__pycache__" not in p.parts
            )
        else:
            sources.add(source)
    digest = hashlib.sha256(processor.encode())
    if spec.base is not None:
        digest.update(source_fingerprint(spec.base, processor).encode())
    for source in sorted(sources):
        digest.update(os.path.relpath(source, spec.context).encode())
        digest.update(source.read_bytes())
    return digest.hexdigest()


_APT_UNITS = {"B": 1, "kB": 1e3, "MB": 1e6, "GB": 1e9}
_APT_SIZE = r"([\d.]+) (B|kB|MB|GB)"


def _apt_bytes(value: str, unit: str) -> float:
    return float(value) * _APT_UNITS[unit]


def _duration(seconds: float) -> str:
    minutes, seconds = divmod(int(seconds), 60)
    return f"{minutes}m{seconds:02d}s" if minutes else f"{seconds}s"


class _BuildProgress:
    """Estimate image-build progress from apptainer/apt/pip output.

    apt downloads dominate a cold sandbox build, so the bar tracks downloaded bytes against apt's
    ``Need to get`` total, then dpkg unpack/configure steps against ``newly installed``.
    """

    def __init__(self, kind: str):
        self.kind = kind
        self.start = time.monotonic()
        self.phase = "starting"
        self.done = self.total = 0.0
        self.unit = ""
        self.phase_start = self.start
        self.downloading = False
        self.installs = 0

    def _enter(self, phase: str, total: float = 0.0, unit: str = "") -> None:
        self.phase, self.total, self.unit = phase, total, unit
        self.done = 0.0
        self.phase_start = time.monotonic()

    def feed(self, line: str) -> None:
        if line.startswith("INFO:    Fetching OCI image"):
            self._enter("fetching base image")
        elif line.startswith("INFO:    Running post scriptlet"):
            self._enter("running build script")
        elif line.startswith("INFO:    Creating SIF file"):
            self._enter("writing SIF file")
        elif match := re.match(r"Need to get " + _APT_SIZE, line):
            self._enter("downloading packages", _apt_bytes(*match.groups()), "bytes")
            self.downloading = True
        elif self.downloading and (match := re.match(r"Get:\d+ .*\[" + _APT_SIZE + r"\]$", line)):
            self.done = min(self.total, self.done + _apt_bytes(*match.groups()))
        elif self.downloading and line.startswith("Fetched "):
            # dpkg unpacks every package, then configures each one: two steps per package.
            self.downloading = False
            self._enter("installing packages", 2 * self.installs, "dpkg steps")
        elif match := re.match(r"\d+ upgraded, (\d+) newly installed", line):
            self.installs = int(match.group(1))
        elif line.startswith(("Unpacking ", "Setting up ")) and self.phase == "installing packages":
            self.done = min(self.total, self.done + 1)
        elif line.startswith("Collecting "):
            if self.phase != "installing Python packages":
                self._enter("installing Python packages")
            self.done += 1

    def render(self, width: int = 24) -> str:
        now = time.monotonic()
        text = f"[{self.kind} image] {self.phase}"
        if self.total:
            fraction = self.done / self.total
            filled = int(fraction * width)
            text += f" [{'#' * filled}{'.' * (width - filled)}] {fraction:4.0%}"
            if self.unit == "bytes":
                text += f" {self.done / 1e6:.0f}/{self.total / 1e6:.0f} MB"
            else:
                text += f" {self.done:.0f}/{self.total:.0f} {self.unit}"
            elapsed = now - self.phase_start
            if 0 < fraction < 1 and elapsed > 5:
                if self.unit == "bytes":
                    text += f" {self.done / elapsed / 1e3:.0f} kB/s"
                text += f" ETA {_duration(elapsed * (1 - fraction) / fraction)}"
        elif self.done:
            text += f" ({self.done:.0f})"
        return f"{text} | elapsed {_duration(now - self.start)}"


def _run_build(command: list[str], *, kind: str, cwd: Path, env: dict[str, str]) -> None:
    """Run ``apptainer build`` with its output in a log file and a progress line on stderr."""
    image_folder().mkdir(parents=True, exist_ok=True)
    log_path = image_folder() / f"{kind}.build.log"
    progress = _BuildProgress(kind)
    interactive = sys.stderr.isatty()
    print(
        f"Building {kind} image (first build may take 30+ minutes); log: {log_path}",
        file=sys.stderr,
        flush=True,
    )
    last_render = 0.0
    with log_path.open("w") as log, subprocess.Popen(
        command, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, errors="replace", bufsize=1,
    ) as process:
        assert process.stdout is not None
        for line in process.stdout:
            log.write(line)
            progress.feed(line.rstrip("\n"))
            now = time.monotonic()
            # A terminal gets a live bar; logs get a status line every 30 seconds.
            if interactive and now - last_render >= 0.5:
                print(f"\r\033[K{progress.render()}", end="", file=sys.stderr, flush=True)
                last_render = now
            elif not interactive and now - last_render >= 30:
                print(progress.render(), file=sys.stderr, flush=True)
                last_render = now
        returncode = process.wait()
    if interactive:
        print("\r\033[K", end="", file=sys.stderr, flush=True)
    if returncode:
        tail = log_path.read_text(errors="replace").splitlines()[-40:]
        print("\n".join(tail), file=sys.stderr, flush=True)
        raise subprocess.CalledProcessError(returncode, command)
    elapsed = _duration(time.monotonic() - progress.start)
    print(f"[{kind} image] built in {elapsed}", file=sys.stderr, flush=True)


def build_image(spec: ImageSpec = SANDBOX, *, anew: bool = False) -> Path:
    """Build atomically under a process-shared lock; invalidate on source changes. ``anew`` builds also
    without one; the image there is stays until the new one is finished."""
    require_runtime()
    kind = spec.name
    image = image_path(spec).resolve()
    fingerprint = source_fingerprint(spec)
    image.parent.mkdir(parents=True, exist_ok=True)
    state = state_folder()
    state.mkdir(parents=True, exist_ok=True)
    stamp = image.with_suffix(".sources.sha256")
    with image.with_suffix(".lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        # Explicit images can be built on another machine and copied to this host, but a
        # sandbox must carry the pinned-build labels so its browser version is on record.
        if image.is_file() and not stamp.exists() and os.environ.get(spec.env):
            if spec == SANDBOX and "browser" not in image_provenance(image):
                raise RuntimeError(
                    f"{image} has no {PROVENANCE_LABEL_PREFIX}browser label; rebuild it from "
                    "tide/sandbox/images/sandbox.def"
                )
            return image
        if not anew and image.is_file() and stamp.is_file() and stamp.read_text() == fingerprint:
            return image
        with tempfile.TemporaryDirectory(
            prefix="build-", dir=state, ignore_cleanup_errors=True
        ) as work:
            output = Path(work) / "image.sif"
            args = ["apptainer", "build", "--fakeroot"]
            if spec.base is not None:
                # A derived image builds from its base's SIF, made current first.
                args += ["--build-arg", f"SANDBOX_SIF={build_image(spec.base)}"]
            if spec == SANDBOX and platform.machine() in {"aarch64", "arm64"}:
                args += ["--build-arg", f"BASE_IMAGE={ARM64_SANDBOX_BASE}"]
            if spec == SANDBOX and os.environ.get(CHROME_MIRROR_ENV):
                # The pinned SHA-256 still applies, so a mirror cannot change the browser.
                args += ["--build-arg", f"CHROME_DEB_URL={os.environ[CHROME_MIRROR_ENV]}"]
            build_env = dict(os.environ)
            build_env.setdefault("APPTAINER_TMPDIR", work)
            build_env.setdefault("APPTAINER_CACHEDIR", str(image_folder() / "cache"))
            _run_build(
                [*args, str(output), str(spec.definition)],
                kind=kind,
                cwd=spec.context,
                env=build_env,
            )
            # The build state and the image may be on different filesystems.
            staged = image.with_suffix(".sif.partial")
            try:
                shutil.copyfile(output, staged)
                staged.replace(image)
            finally:
                staged.unlink(missing_ok=True)
            # Publish provenance with the image, before best-effort cleanup on network storage.
            stamp.write_text(fingerprint)
        if Path(work).exists():
            logging.warning("Image built successfully; temporary build files remain at %s", work)
    return image


@dataclass(frozen=True)
class Container:
    """One Apptainer instance. It shares this computer's network, unless it is started with one of its
    own, and its home, /tmp and /run are in a folder of its own while it runs."""

    name: str
    folder: Path  # holds the folders of this computer's containers (state_folder)
    display: str | None = None  # the X display its commands see

    @property
    def files(self) -> Path:
        return self.folder / self.name

    def _listed(self) -> dict | None:
        """What Apptainer says of it; None unless it runs."""
        result = subprocess.run(
            ["apptainer", "instance", "list", "--json", self.name],
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        )
        instances = json.loads(result.stdout).get("instances", [])
        return next((row for row in instances if row["instance"] == self.name), None)

    def is_running(self) -> bool:
        return self._listed() is not None

    @property
    def pid(self) -> int:
        """Of its first process, while it runs."""
        return self._listed()["pid"]

    def command(self, args: Sequence[str], *, detached: bool = False) -> list[str]:
        """The command line that runs ``args`` in it as the invoking host UID, to which all mutable
        task paths belong; ``detached`` leaves them running in the background and returns at once.
        ``args`` see the image's variables and these alone, never this process's, which may hold an
        agent's keys; nor do they see the ones start gave the instance."""
        if detached:
            args = ["sh", "-c", "nohup " + shlex.join(args) + " </dev/null >/dev/null 2>&1 &"]
        runtime_dir = f"/run/user/{os.getuid()}"
        environment = {
            "LANG": "C.UTF-8",
            # The desktop's own D-Bus session, where images/scripts/entrypoint.sh starts it.
            "XDG_RUNTIME_DIR": runtime_dir,
            "DBUS_SESSION_BUS_ADDRESS": f"unix:path={runtime_dir}/bus",
            **({} if self.display is None else {"DISPLAY": self.display}),
            **visible_gpus(),
        }
        return [
            *apptainer(),
            "exec",
            "--cleanenv",
            *(part for key, value in environment.items() for part in ("--env", f"{key}={value}")),
            "--pwd",
            "/home/user",
            f"instance://{self.name}",
            *args,
        ]

    def run(
        self, args: Sequence[str], *, timeout: float = 120, input: str | None = None
    ) -> subprocess.CompletedProcess[str]:
        """Run ``args`` in it and return their output, whatever their exit code."""
        return subprocess.run(
            self.command(args),
            capture_output=True,
            text=True,
            timeout=timeout,
            input=input,
            check=False,
        )

    def put(self, source: str | Path, destination: str) -> None:
        """Copy a host file, or a directory's content, to ``destination`` in it, through its private
        /tmp; no host home or repo bind is needed."""
        with tempfile.TemporaryDirectory(prefix="transfer-", dir=self.files / "tmp") as work:
            target = Path(work) / "payload"
            inside = f"/tmp/{Path(work).name}/payload"
            if Path(source).is_dir():
                shutil.copytree(source, target)
                inside += "/."
            else:
                shutil.copy2(source, target)
            copied = self.run(["cp", "-r", inside, destination])
        if copied.returncode:
            raise RuntimeError(f"could not copy {source} to {destination}: {copied.stderr.strip()}")

    def copy_out(self, source: str, destination: str | Path) -> None:
        with open(destination, "wb") as output:
            subprocess.run(self.command(["cat", source]), stdout=output, check=True, timeout=60)

    def stop(self) -> None:
        """End it and discard its files, if it runs."""
        require_runtime()
        if self.is_running():
            subprocess.run(
                ["apptainer", "instance", "stop", "--timeout", "10", self.name],
                check=True,
                timeout=30,
            )
        if self.files.exists():
            shutil.rmtree(self.files)

    def start(
        self,
        image: Path,
        *,
        environment: Mapping[str, str] | None = None,
        sandbox: bool = False,
        gpu: bool = False,
        lives_s: int | None = None,
        options: Sequence[str] = (),
    ) -> None:
        """Start it from ``image`` with nothing left of an earlier one. The sandbox's image
        (``sandbox``) brings a home and says when its desktop is up, which this waits for. After
        ``lives_s`` seconds it is stopped, whatever has become of this process. ``options`` are more of
        Apptainer's own, such as OwnNetwork.OPTIONS (own_network.py)."""
        self.stop()
        self.files.mkdir(parents=True)
        for directory in ("home", "tmp", "run"):
            (self.files / directory).mkdir()
        args = [
            *apptainer(),
            "instance",
            "start",
            "--containall",
            "--cleanenv",
            "--home",
            f"{self.files / 'home'}:/home/user",
            "--bind",
            f"{self.files / 'tmp'}:/tmp",
            "--bind",
            f"{self.files / 'run'}:/run",
            "--no-mount",
            "hostfs,bind-paths,cwd",
            *options,
        ]
        if gpu and gpu_backend() == "wsl_d3d12":
            # WSL2's GPU: its device and its user-mode libraries, which gpu_app_environment points
            # Mesa at. --nv would put the host's GL libraries ahead of the image's; built against a
            # newer glibc than the image's (GLIBC_2.38 on an Ubuntu 26.04 host), they keep Xvfb
            # from starting.
            args += ["--bind", "/dev/dxg", "--bind", "/usr/lib/wsl:/usr/lib/wsl:ro"]
        elif gpu:
            # Bind the host NVIDIA devices and matching driver libraries into this instance.  The
            # model itself remains a host process; this only accelerates the isolated desktop.
            args.append("--nv")
        if sandbox:
            # The image's entrypoint locks this file and does not start without it.
            lock = self.files / "network.lock"
            lock.touch()
            args += ["--bind", f"{lock}:/opt/sandbox-network.lock"]
            subprocess.run(
                [
                    *apptainer(),
                    "exec",
                    "--containall",
                    "--cleanenv",
                    "--home",
                    f"{self.files / 'home'}:/home/user",
                    "--pwd",
                    "/home/user",
                    "--no-mount",
                    "hostfs,bind-paths,cwd",
                    str(image),
                    "cp",
                    "-r",
                    "/opt/sandbox-home/.",
                    "/home/user/",
                ],
                check=True,
                timeout=60,
            )
        for key, value in (environment or {}).items():
            args += ["--env", f"{key}={value}"]
        try:
            subprocess.run([*args, str(image), self.name], check=True, timeout=60)
            if lives_s is not None:
                self._stop_after(lives_s)
            if sandbox:
                for _ in range(60):
                    if not self.is_running():
                        raise RuntimeError(
                            "Sandbox exited during startup; inspect Apptainer instance logs."
                        )
                    if self.run(["test", "-f", "/tmp/sandbox-ready"], timeout=10).returncode == 0:
                        break
                    time.sleep(0.5)
                else:
                    raise RuntimeError(
                        "Sandbox did not become ready; inspect Apptainer instance logs."
                    )
        except BaseException:
            self.stop()
            raise

    def _stop_after(self, seconds: int) -> None:
        """Leave a process on this computer that stops it then and discards its files. That one waits
        for this very start, whose first process it knows, and is gone when it ended before."""
        waits = (
            'timeout "$1" tail --pid="$2" -f /dev/null; '
            '[ $? != 124 ] || { apptainer instance stop --timeout 10 "$3"; rm -rf "${4:?}"; }'
        )
        about = [str(seconds), str(self.pid), self.name, str(self.files)]
        nothing = subprocess.DEVNULL
        subprocess.run(
            ["setsid", "--fork", "sh", "-c", waits, "tide", *about],
            stdin=nothing, stdout=nothing, stderr=nothing, check=True,
        )  # fmt: skip


# The task packages start their own service with these two, by the name of the lane's task container
# (sandbox/lane.py Lane.set_task_variables).


def start_instance(name: str, image: Path, *, environment: Mapping[str, str] | None = None) -> None:
    Container(name, state_folder()).start(image, environment=environment)


def exec_command(name: str, args: Sequence[str]) -> list[str]:
    return Container(name, state_folder()).command(args)


PROVENANCE_LABEL_PREFIX = "org.tide."


def image_provenance(image: Path) -> dict:
    """Build-time labels (browser, OS, base digest, package snapshot) recorded in a SIF."""
    result = subprocess.run(
        ["apptainer", "inspect", "--labels", "--json", str(image)],
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    labels = json.loads(result.stdout).get("data", {}).get("attributes", {}).get("labels") or {}
    return {
        key.removeprefix(PROVENANCE_LABEL_PREFIX): value
        for key, value in sorted(labels.items())
        if key.startswith(PROVENANCE_LABEL_PREFIX)
    }


def runtime_identity(images: tuple[ImageSpec, ...]) -> dict:
    """Content identities for SIFs, cached against file metadata between lane checks: the
    sandbox's and those of ``images``, the images the episode's task runs in besides it. An image
    the task does not use, rebuilt meanwhile, leaves the episode's identity alone."""
    identities, provenance = {}, {}
    for spec in (SANDBOX, *images):
        kind = spec.name
        path = image_path(spec)
        if not path.is_file():
            identities[kind] = provenance[kind] = None
            continue
        stat = path.stat()
        signature = [
            str(path.resolve()),
            stat.st_ino,
            stat.st_size,
            stat.st_mtime_ns,
            stat.st_ctime_ns,
        ]
        cache_dir = image_folder() / "identities"
        cache_dir.mkdir(parents=True, exist_ok=True)
        cache = cache_dir / (hashlib.sha256(str(path).encode()).hexdigest() + ".json")
        try:
            record = json.loads(cache.read_text())
        except (OSError, ValueError):
            record = {}
        if record.get("signature") != signature or "provenance" not in record:
            with path.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256")
            record = {
                "signature": signature,
                "sha256": digest.hexdigest(),
                "provenance": image_provenance(path),
            }
            write_json(cache, record)
        identities[kind] = record["sha256"]
        provenance[kind] = record["provenance"]
    return {
        "runtime": "apptainer",
        "network": "host",
        "images": identities,
        "image_provenance": provenance,
    }
