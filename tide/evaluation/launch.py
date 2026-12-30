"""What one episode runs. ``make_launch`` checks it before anything starts; ``start_command`` gives it a
directory with its launch file, and the command that runs it; the runner, a process of its own, reads
the file back (``read_launch``)."""

from __future__ import annotations

import json
import os
import shutil
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import NamedTuple

from tide.evaluation.run_options import RunOptions
from tide.interface.agent_card import AgentCard
from tide.sandbox.apptainer import image_path
from tide.sandbox.lane import Lane
from tide.sandbox.machine import Machine
from tide.sandbox.places import HERE
from tide.sandbox.task_lifecycle import TaskLifecycle
from tide.tasks.adapters import TaskSource, declared_images
from tide.tasks.catalog import load_task, task_adapter
from tide.tasks.suites import SuiteManifest, bench_of, folder_suite, load_suite, suite_of

LAUNCH_FILE = "launch.json"


class Launch(NamedTuple):
    options: RunOptions
    suite: str | None  # None for a task folder
    task: str
    lane: int  # the number of the lane it runs on (sandbox/lane.py)
    # The agent's card (interface/agent_card.py), which identifies the run.
    agent_card: AgentCard
    # The agent's launch command, split as a shell would, with {address} and {token} of the episode's
    # interface, {run_dir}, the episode's directory, {agent_dir}, its agent/ directory for the agent's
    # own records, and {card}, the file of the card the run records. None for an agent someone
    # connects by hand (tide serve): nothing launched, the interface's address and token printed; and
    # for a person.
    agent_command: str | None = None
    # "human" where a person plays in the agent's place (tide human, interface/human.py).
    played_by: str | None = None
    folder: str | None = None  # the task's, where no package registers it
    place: str = HERE  # where that is played (sandbox/places.py)

    def load_suite(self) -> SuiteManifest:
        """The suite its task is of, or its folder in place of one."""
        if self.folder is None:
            return load_suite(self.suite)
        return folder_suite([Path(self.folder)], self.place)

    def record(self) -> dict:
        """The launch file's content."""
        if self.agent_command is not None:
            player = {"command": self.agent_command}
        else:
            player = {"human": True} if self.played_by else {"serve": True}
        return {
            "options": self.options.record(),
            "bench": bench_of(self.suite),
            "task": self.task,
            "lane": self.lane,
            **({} if self.folder is None else {"folder": self.folder}),
            **({} if self.place == HERE else {"machine": self.place}),
            "agent": player | {"card": self.agent_card.model_dump(mode="json")},
        }


def read_launch(path) -> Launch:
    """The launch that start_command wrote to ``path``."""
    launch = json.loads(Path(path).read_text())
    agent = launch["agent"]
    return Launch(
        options=RunOptions.read(launch["options"]),
        suite=suite_of(launch["bench"]),
        task=launch["task"],
        lane=launch["lane"],
        agent_card=AgentCard.model_validate(agent["card"]),
        agent_command=agent.get("command"),
        played_by="human" if agent.get("human") else None,
        folder=launch.get("folder"),
        place=launch.get("machine", HERE),
    )


def make_launch(
    suite: SuiteManifest,
    task_id: str,
    lane: Lane,
    options: RunOptions,
    card: AgentCard,
    *,
    command: str | None = None,
    human: bool = False,
) -> Launch:
    """One episode of ``task_id`` on ``lane``, for the agent ``command`` launches, for one connected
    by hand, or for a person (``human``). ValueError, with the reason, when it cannot be run."""
    source = suite.source(task_id, options.language)
    options = options_for(source, options, card, human=human)
    # The machine the task runs on, and the images its adapter declares besides it, which run in
    # Apptainer whatever the machine is.
    adapter = task_adapter(source)
    problems = adapter.machine().problems()
    declared = declared_images(adapter)
    if declared and not shutil.which("apptainer"):
        missing = "Apptainer is missing; install it or load your cluster module"
        if missing not in problems:  # the Linux machine needs it too
            problems.append(missing)
    for spec in declared:
        path = image_path(spec)
        if not path.is_file() or not os.access(path, os.R_OK):
            problems.append(f"Missing/unreadable {spec.name} image: {path}")
    if problems:
        raise ValueError(
            "; ".join([*problems, "run `tide setup --env linux`, or configure prebuilt images"])
        )
    return Launch(
        options=options,
        suite=suite.suite_id,
        task=task_id,
        lane=lane.number,
        agent_card=card,
        agent_command=command,
        played_by="human" if human else None,
        folder=None if suite.folders is None else str(source.directory),
        place=suite.place,
    )


def options_for(
    source: TaskSource, options: RunOptions, card: AgentCard, *, human: bool = False
) -> RunOptions:
    """What an episode of the task ``source`` runs with when these ``options`` were given. ValueError,
    with the reason, when the agent of ``card``, or a person (``human``), cannot play it so."""
    # The finite token clock charges each decision's output tokens, which only the agent reports.
    if options.token_budget is not None and not card.reports_output_tokens:
        raise ValueError(
            f"{card.display_name} reports no output tokens (reports_output_tokens), which the token "
            "clock with a finite B charges"
        )
    # An episode is played with the mouse and keyboard alone.
    if card.tools:
        raise ValueError(
            f"{card.display_name} has the tools {', '.join(card.tools)} (tools); an episode allows "
            "only the mouse and keyboard"
        )
    # A task may allow only some observation levels: what the page structure would show, the task
    # means the agent to read from the pixels.
    allowed = source.tide.observations
    if allowed is not None and card.observation not in allowed:
        raise ValueError(
            f"{card.display_name} observes at {card.observation!r}, which task {source.task_id} does not "
            f"allow (observations: {', '.join(allowed)})"
        )
    task, machine = load_task(source), task_adapter(source).machine()
    if (lacks := machine.agent_problem()) is not None:
        raise ValueError(f"{lacks}, which task {source.task_id} needs")
    if (problem := task.machine_problem(machine)) is not None:
        raise ValueError(problem)
    if getattr(task, "needs_sound", False):
        why = "The page a person plays on has no sound" if human else deaf(options, card, machine)
        if why is not None:
            raise ValueError(f"{why}, which task {source.task_id} needs")
    refusal = TaskLifecycle(task).clock_refusal(
        options.clock, options.token_budget, options.tempo, machine
    )
    if refusal is not None:
        raise ValueError(refusal)
    return task.run_options(options, person=human)


def deaf(options: RunOptions, card: AgentCard, machine: Machine) -> str | None:
    """Why the agent of ``card`` hears nothing of what ``machine`` plays in an episode with ``options``;
    None when it hears it, whatever the task."""
    if not card.hears:
        return f"{card.display_name} does not hear (hears)"
    if options.clock != "wall" or options.tempo is not None:
        return (
            "There is sound only where the world runs by itself, on the wall clock without a tempo"
        )
    return machine.sound_problem()


def result_directory(card: AgentCard) -> str:
    """The directory of the agent's results in a run's root: its card's name and version, and the
    first eight hex digits of its id."""
    return f"{card.name}-{card.version}-{card.id.removeprefix('sha256:')[:8]}"


def start_command(launch: Launch, report_output: Path | None = None) -> tuple[Path, list[str]]:
    """Give the episode a run directory of its own, under temp/ of the directory tide runs in, with
    its launch file in it. That directory, and the command that runs the episode, for a process that
    holds its lane (take_lane). ``report_output`` gets the validated report too."""
    results_base = Path("temp").resolve()
    results_base.mkdir(parents=True, exist_ok=True)
    while True:
        # To the millisecond: the episodes of a job start within a second.
        root = results_base / datetime.now(UTC).strftime("%Y%m%d-%H%M%S-%f")[:-3]
        try:
            root.mkdir()
            break
        except FileExistsError:
            time.sleep(0.001)
    (root / LAUNCH_FILE).write_text(json.dumps(launch.record(), indent=2) + "\n")
    command = [sys.executable, "-m", "tide.evaluation.runner"]
    command += ["--launch", str(root / LAUNCH_FILE), "--report-root", str(root)]
    command += ["--results-dir", str(root / result_directory(launch.agent_card))]
    command += ["--run-id", launch.task.replace("/", "_")]
    if report_output is not None:
        command += ["--report-output", str(report_output)]
    return root, command


def stop_lane(lane: Lane, source: TaskSource) -> None:
    """Stop what an episode of the task ``source`` runs on ``lane``: the machine, and the task's own
    container where it can have one."""
    machine = task_adapter(source).machine()
    try:
        machine.stop(lane)
    finally:
        if machine.serves_here:
            lane.task_container.stop()
