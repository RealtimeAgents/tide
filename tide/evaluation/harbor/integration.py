from __future__ import annotations

import json as json
import os as os

# Verifier
"""Grading, which each trial runs as its verifier and the host runs again (verdict.py)."""

from tide.evaluation.harbor import verifier as harbor_verifier

# Agent
"""Harbor bridge to the local runner for an agent named by its card and launched by its
command."""

from typing import Annotated

from harbor.agents.base import BaseAgent as BaseAgent
from tide.evaluation.harbor.viewer import export_episode, populate_context
from tide.evaluation.records.run_records import SUMMARY, read_json
from tide.evaluation.run_options import RunOptions
from tide.tasks.conversation import EpisodeBroken
from tide.tasks.suites import bench_of, default_suite
from harbor.agents.options import AgentOptions as AgentOptions
from pydantic import AfterValidator, Field


class TideAgentOptions(RunOptions, AgentOptions):
    """What the options of ``tide run`` and a job's file give: the run options, the bench and the agent, which is its
    card and its launch command."""

    # None: the tasks are given by their folders (tasks/folder.py), and no bench has them.
    bench: str | None = Field(
        default_factory=lambda: bench_of(default_suite()),
        pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*(@[0-9]+\.[0-9]+)?$",
    )
    # With {address} and {token} of the episode's interface, its {run_dir}, {agent_dir} and {card}
    # (evaluation/launch.py Launch).
    agent_command: str = Field(min_length=1)
    # A YAML file, made absolute here (interface/agent_card.py), which identifies the runs.
    agent_card: Annotated[str, AfterValidator(lambda path: str(Path(path).resolve()))]

    def request(self) -> dict:
        """What a trial asks its environment to run (ApptainerEnvironment.resolve)."""
        return {
            "bench": self.bench,
            "agent_card": self.agent_card,
            "agent_command": self.agent_command,
            # Those given alone: a task folder has defaults of its own (tasks/folder_task.py).
            "options": self.model_dump(
                include=RunOptions.model_fields.keys() & self.model_fields_set
            ),
        }


class TideAgent(BaseAgent):
    options_model = TideAgentOptions

    @staticmethod
    def name():
        return "tide"

    def version(self):
        return tide_version()

    def to_agent_info(self):
        """Who played, by whom Harbor groups results: the agent of the card, and not tide."""
        card = load_agent_card(self.options.agent_card)
        who = {"name": card.name, "version": card.version}
        return super().to_agent_info().model_copy(update=who)

    async def setup(self, environment):
        if not isinstance(environment, ApptainerEnvironment):
            raise TypeError("Use -e tide.evaluation.harbor:ApptainerEnvironment")
        self.logs_dir.mkdir(parents=True, exist_ok=True)

    async def run(self, instruction, environment, context):
        request = await environment.resolve(self.options.request())
        (self.logs_dir / "request.json").write_text(json.dumps(request, indent=2) + "\n")
        context.metadata = {
            "tide": tide_version(),
            "bench": request["task"]["bench"],
            "bench_version": request["task"]["bench_version"],
            "agent_id": request["agent_id"],
            "agent_name": request["agent_name"],
            "options": request["task"]["options"],
            # Of a task folder, whose episodes go into a package (evaluation/package.py).
            **(
                {"agent_card": request["card"]} | played
                if (played := request.get("played"))
                else {}
            ),
        }
        try:
            await environment.run_benchmark(request, self.extra_env)
        finally:
            try:
                await environment.download_dir("/logs/agent", self.logs_dir)
            except FileNotFoundError:
                pass  # Setup/identity validation can fail before a runner log exists.
            self.populate_context_post_run(context)
        # As with a product: such an episode is run once more, and does not count. One of a suite
        # counts as an error, unless the agent could not play here at all.
        counts = self.options.bench is not None and not environment.refused_agent()
        if not counts and (reason := environment.broken()):
            raise EpisodeBroken(reason)

    def populate_context_post_run(self, context):
        populate_context(context, self.logs_dir)


# Environment
"""Apptainer runtime owned by a Harbor trial.

The runner owns GUI instances and their cleanup. Harbor owns the runner's
session, the lane it takes for it, and trial-local files. Administrative/verifier commands
run in a separate invocation of the installed sandbox image. Agent packages are trusted
local code; this adapter is not an untrusted-code execution service.
"""

import asyncio as asyncio
import shutil as shutil
import signal as signal
import subprocess as subprocess
import tempfile as tempfile
from pathlib import Path as Path
from pathlib import PurePosixPath as PurePosixPath

from harbor.environments.base import BaseEnvironment as BaseEnvironment
from harbor.environments.base import ExecResult as ExecResult
from harbor.environments.capabilities import EnvironmentCapabilities as EnvironmentCapabilities
from harbor.environments.capabilities import (
    EnvironmentResourceCapabilities as EnvironmentResourceCapabilities,
)
from tide.evaluation.config import (
    configuration_sha256, harness_fingerprint, harness_version, tide_version,
)  # fmt: skip
from tide.evaluation.launch import make_launch, result_directory, start_command, stop_lane
from tide.interface.agent_card import load_agent_card
from tide.interface.agent_process import PROTOCOL_VERSION_REFUSED
from tide.sandbox.apptainer import SANDBOX, image_path, options_from_environment
from tide.sandbox.lane import take_lane
from tide.sandbox.places import HERE, has_sandbox, place_named
from tide.tasks.catalog import read_source, task_adapter, task_ports
from tide.tasks.dataset import bench_noted
from tide.tasks.folder import fingerprint, made_by
from tide.tasks.suites import folder_suite, load_suite, suite_of
from tide.tasks.task_format import TASK_CONFIG

PROC = Path("/proc")
# The tests/test.sh of a task that has none of its own.
VERIFY = "#!/bin/bash\npython3 /tests/verify.py\n"


def signal_session(leader: int, number: int) -> bool:
    """Send a signal, 0 for none, to every process of the session ``leader`` started, and return
    whether there was one: the runner's process group and the agent's
    (interface/agent_process.py)."""
    found = False
    for process in _processes():
        try:
            if os.getsid(process) == leader:
                os.kill(process, number)
                found = True
        except ProcessLookupError:
            pass  # it ended since it was listed
    return found


def _processes() -> list[int]:
    """All of this computer's, by number: Linux lists them in a folder, macOS by a command."""
    if (PROC / "self").exists():
        return [int(name) for name in os.listdir(PROC) if name.isdecimal()]
    listed = subprocess.run(["ps", "-axo", "pid="], capture_output=True, text=True, check=True)
    return [int(number) for number in listed.stdout.split()]


class ApptainerEnvironment(BaseEnvironment):
    def __init__(self, *args, lane=None, machine=HERE, **kwargs):
        self._lane_given = None if lane is None else int(lane)
        self._place = machine  # where a task folder is played (sandbox/places.py)
        self.lane = None  # start takes it: the one given, else a free one
        self.staging = None
        self.task = self.launch = None  # resolve's
        self._lock = None  # the socket that keeps the lane
        self._processes = set()
        self._launched = False
        super().__init__(*args, **kwargs)

    @staticmethod
    def type():
        return "tide-apptainer"

    @property
    def capabilities(self):
        # Chrome's alone (sandbox/linux_desktop.py): other programs go on reaching the network.
        return EnvironmentCapabilities(disable_internet=True)

    @classmethod
    def resource_capabilities(cls):
        # CPU/RAM are recorded, not enforced by the local runner.
        return EnvironmentResourceCapabilities()

    def _validate_definition(self):
        # tide checks [metadata.tide] and names the task by its directory, as Harbor does.
        self.source = read_source(self.environment_dir.parent / TASK_CONFIG, self._place)
        self.task_id = self.source.task_id

    async def start(self, force_build=False):
        if has_sandbox() and not shutil.which("apptainer"):
            raise RuntimeError("Install Apptainer, then run `tide setup --env linux`")
        self.lane, self._lock = take_lane(self._lane_given, task_ports())
        self.staging = Path(tempfile.mkdtemp(prefix="tide-trial-")).resolve()
        for directory in ("workspace", "tests", "logs/agent", "logs/verifier", "logs/artifacts"):
            (self.staging / directory).mkdir(parents=True, exist_ok=True)
        await self._upload_environment_dir_after_start()

    def _path(self, path):
        if self.staging is None:
            raise RuntimeError("Environment has not started")
        relative = PurePosixPath(str(path)).relative_to("/")
        if ".." in relative.parts:
            raise ValueError("Path escapes trial directory")
        result = self.staging.joinpath(*relative.parts)
        if not result.resolve().is_relative_to(self.staging):
            raise ValueError("Symlink escapes trial directory")
        return result

    async def _terminate(self, process):
        for sig, seconds in ((signal.SIGINT, 45), (signal.SIGTERM, 10), (signal.SIGKILL, 2)):
            if not signal_session(process.pid, sig):
                break
            # The parent can exit before descendants finish cleanup. Keep the lane
            # reserved until the entire session has stopped.
            for _ in range(seconds * 10):
                await asyncio.sleep(0.1)
                if not signal_session(process.pid, 0):
                    break
            else:
                continue
            break
        await process.wait()

    async def _run(self, command, *, env=None, timeout=None, log=None, pass_fds=()):
        process = await asyncio.create_subprocess_exec(
            *command,
            env=env,
            pass_fds=pass_fds,
            start_new_session=True,
            stdout=log if log else asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT if log else asyncio.subprocess.PIPE,
        )
        self._processes.add(process)
        try:
            stdout, stderr = await asyncio.wait_for(process.communicate(), timeout)
            return ExecResult(
                return_code=process.returncode,
                stdout=stdout.decode(errors="replace") if stdout else "",
                stderr=stderr.decode(errors="replace") if stderr else "",
            )
        finally:
            # After an ordinary end too: a runner that was killed has not ended its agent.
            await asyncio.shield(self._terminate(process))
            self._processes.discard(process)

    async def resolve(self, request):
        """Fix what this trial runs from the current checkout: its task's identity and its launch.
        ValueError for what cannot be run (launch.py make_launch)."""
        if request["bench"] is None:
            suite = folder_suite([self.environment_dir.parent], self._place)
        else:
            suite = load_suite(suite_of(request["bench"]))
        card = load_agent_card(request["agent_card"])
        options = RunOptions.given(request.pop("options"))
        self.launch = make_launch(
            suite, self.task_id, self.lane, options, card, command=request["agent_command"]
        )
        self.source = suite.source(self.task_id)
        played = await asyncio.to_thread(self._played, suite, options.language)
        # The verifier runs in it, whatever machine the task runs on (exec), where there can be one.
        if has_sandbox() and not image_path(SANDBOX).is_file():
            raise ValueError(
                f"Missing sandbox image {image_path(SANDBOX)}; run `tide setup --env linux`"
            )
        # What the run must say of itself, under the same names (records/reporting.py run_identity).
        harness = harness_fingerprint()
        self.task = {
            "bench": bench_of(suite.suite_id),
            "bench_version": suite.version,
            "bench_hash": suite.hash,
            "harness_version": harness_version(harness),
            "harness_hash": harness,
            "task_id": self.task_id,
            "public_category": suite.public_category(self.task_id),
            "options": self.launch.options.record(),
        }
        # The run is the agent's: the job's report and the upload name it.
        return {
            **request,
            "task": self.task,
            **made_by(self.source.directory),
            "bench_tasks": {task_id: suite.public_category(task_id) for task_id in suite.task_ids},
            # Compare with the actual report so edits between resolution and execution
            # cannot silently evaluate a different agent.
            "configuration_sha256": configuration_sha256(self.launch.record()),
            "agent_id": card.id,
            "agent_name": card.display_name,
            # The card itself, which the job's report carries; agent_card names its file.
            "card": card.model_dump(mode="json"),
            # Its kind, not which one: a run on another Mac is comparable.
            **({} if self._place == HERE else {"machine": self._place.partition(":")[0]}),
            "played": played,
        }

    def _played(self, suite, language) -> dict:
        """What a package says of the episode's task and machine, as direct/harbor.py notes it of a product's."""
        source = suite.source(self.task_id, language)
        adapter, system = task_adapter(source), place_named(self._place).system
        if suite.folders is None:
            of_these = {
                "bench": bench_of(suite.suite_id),
                "bench_version": suite.version,
                "bench_tasks": [*suite.task_ids],
            }
        else:
            of_these = {"language": adapter.task.language, **bench_noted(source.directory, system)}
        return {
            "input": "text",
            "system": system,
            **of_these,
            "computer": adapter.machine().computer(),
            "task_fingerprint": fingerprint(source.directory),
        }

    async def run_benchmark(self, request, extra_env=None):
        # The verifier compares the report with the identity fixed by this environment.
        (self._path("/tests") / "task.json").write_text(json.dumps(self.task, indent=2) + "\n")
        # The whole module the host grades with, not a copy of its functions (harbor/verifier.py).
        shutil.copyfile(harbor_verifier.__file__, self._path("/tests") / "verify.py")
        workspace = self._path("/workspace")
        if (workspace / "request.json").exists():
            raise ValueError("A Harbor trial may run exactly one episode")
        (workspace / "request.json").write_text(json.dumps(request, indent=2) + "\n")
        root, command = start_command(self.launch, workspace / "report.json")
        environment = {**os.environ, **(self._merge_env(extra_env) or {})}
        self._launched = True
        try:
            with self._path("/logs/agent/runner.log").open("wb") as log:
                # The episode's process holds the lane too: it stays taken until that one ends,
                # also when this one is killed.
                result = await self._run(
                    command, env=environment, log=log, pass_fds=[self._lock.fileno()]
                )
        finally:
            # Also retain failed/timeout runs before Harbor tears down the environment.
            for name in ("request.json", "report.json"):
                if (workspace / name).is_file():
                    shutil.copyfile(workspace / name, self._path("/logs/artifacts/" + name))
            self._collect_episode_artifacts(root, request)
        if self.refused_agent():
            self.logger.warning(self.broken())
        elif result.return_code:
            # The verifier still runs and scores the failed episode as an error (reward 0).
            self.logger.warning(
                "Benchmark runner exited %s; see agent/runner.log of the trial", result.return_code
            )

    def broken(self) -> str | None:
        """Why the episode that ran says nothing about the agent: tide, the sandbox or the task
        failed. None for one that counts."""
        summary = read_json(self._path("/logs/agent/benchmark") / SUMMARY)
        if not summary:
            return "the runner wrote no result; see runner.log"
        invalid = summary.get("invalid_run") or {"category": "agent"}
        if invalid["category"] in ("agent", "provider"):
            return None
        said = (invalid.get("detail") or "").strip().splitlines()[-1:]
        return ": ".join([invalid["reason"], *said])

    def refused_agent(self) -> bool:
        """Whether the agent speaks a protocol version that this tide does not play with."""
        summary = read_json(self._path("/logs/agent/benchmark") / SUMMARY)
        return (summary.get("invalid_run") or {}).get("reason") == PROTOCOL_VERSION_REFUSED

    def _collect_episode_artifacts(self, root, request):
        episode = root / result_directory(self.launch.agent_card) / self.task_id.replace("/", "_")
        if not episode.is_dir():
            return  # The runner failed before it made one.
        try:
            export_episode(episode, self._path("/logs/agent"), request)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            # Never hide the original execution failure behind an export failure.
            self._path("/logs/agent/artifact-export-error.json").write_text(
                json.dumps({"error": str(exc)}) + "\n"
            )
            self.logger.warning("Could not export benchmark artifacts: %s", exc)

    async def exec(self, command, cwd=None, env=None, timeout_sec=None, user=None):
        resolved_user = self._resolve_user(user)
        if resolved_user not in (None, "root", os.getuid(), str(os.getuid())):
            raise ValueError("Apptainer commands run as the invoking host user")
        # "root" is Harbor's administrative-command convention; it never changes UID.
        options = options_from_environment()
        environment = {name: value for name, value in os.environ.items() if name not in options}
        for key, value in (self._merge_env(env) or {}).items():
            environment["APPTAINERENV_" + key] = value
        command_line = ["apptainer", "exec", "--cleanenv", "--containall", "--no-home"]
        for folder in ("workspace", "tests", "logs"):
            command_line += ["--bind", f"{self._path('/' + folder)}:/{folder}"]
        command_line += [
            "--pwd",
            cwd or "/workspace",
            str(image_path(SANDBOX)),
            "bash",
            "-c",
            command,
        ]
        return await self._run(command_line, env=environment, timeout=timeout_sec)

    async def upload_file(self, source_path, target_path):
        target = self._path(target_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source_path, target)

    async def upload_dir(self, source_dir, target_dir):
        target = self._path(target_dir)
        shutil.copytree(source_dir, target, dirs_exist_ok=True)
        # A task folder's is empty, as tide judges it.
        script = target / "test.sh"
        if target == self._path("/tests") and script.is_file() and not script.stat().st_size:
            script.write_text(VERIFY)

    async def download_file(self, source_path, target_path):
        Path(target_path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(self._path(source_path), target_path)

    async def download_dir(self, source_dir, target_dir):
        shutil.copytree(self._path(source_dir), target_dir, dirs_exist_ok=True)

    async def stop(self, delete=True):
        try:
            for process in list(self._processes):
                await self._terminate(process)
            if self._launched:
                # The trial is over: what stays running is no failure of its. The lane stays busy
                # while it does.
                try:
                    await asyncio.to_thread(stop_lane, self.lane, self.source)
                except Exception as exc:
                    self.logger.warning("Could not stop the trial's machine: %s", exc)
                self._launched = False
            if delete and self.staging:
                shutil.rmtree(self.staging)
                self.staging = None
        finally:
            if self._lock:
                self._lock.close()
                self._lock = None
