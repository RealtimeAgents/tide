"""The Harbor job of ``tide run``: what its options, typed or in a file (job_file.py), make of it."""

from __future__ import annotations

import glob
import re
import tomllib
from collections.abc import Iterable, Sequence
from fnmatch import fnmatchcase
from pathlib import Path
from typing import TYPE_CHECKING

import yaml
from harbor.models.agent.name import AgentName

from tide.evaluation.run_options import RunOptions
from tide.interface.agent_card import AgentCard, load_agent_card
from tide.sandbox.places import has_sandbox
from tide.tasks.dataset import bench_of_task

if TYPE_CHECKING:
    from tide.tasks.suites import SuiteManifest

AGENT = "tide.evaluation.harbor:TideAgent"
ENVIRONMENT = "tide.evaluation.harbor:ApptainerEnvironment"
# Where tide runs on a Mac, this in its place, and with it a verifier that needs no container.
MAC_ENVIRONMENT = "tide.evaluation.harbor.mac_trial:MacTrial"
MAC_VERIFIER = "tide.evaluation.harbor.mac_trial:MacVerifier"
# Harbor's agent timeout covers a trial's set-up, episode and records. The first and the last get
# this allowance. The token and pause clocks score game time, which can take far longer in real time
# (about 17 times has been seen): they get this many real seconds per scored second. A dead
# provider is still caught by the runner's watchdog.
SETUP_ALLOWANCE_S = 600
# What a task's folder may need beside that: a virtual machine's start, a page that begins, the agent's start
# and a judgement at the end may take 600, 480, 120 and 120 seconds.
FOLDER_ALLOWANCE_S = 900
TOKEN_CLOCK_REAL_TIME_FACTOR = 36
TASK_AGENT_TIMEOUT_S = 900  # what the task packages say (task.toml, [agent] timeout_sec)


def suite_tasks(suite: str) -> dict[str, str]:
    """Return the task ids of the suite manifest ``suite``, in order, with their category.

    ``suite`` may pin a release as ``NAME@MAJOR.MINOR``; another checked-out version is rejected.
    """
    from tide.tasks.suites import read_suite

    return read_suite(suite).tasks


def bench_tasks(suite: str, patterns: Sequence[str]) -> list[dict]:
    """The tasks of the suite manifest ``suite`` that match one of ``patterns``, as Harbor takes them, each with the
    bench it is from: by that Harbor groups results."""
    from tide.tasks.catalog import catalogs, task_sources
    from tide.tasks.suites import parse_suite

    file, sources = f"{parse_suite(suite)[0]}.yaml", task_sources()
    bench = next(entry.name for entry in catalogs() if (entry.suites / file).is_file())
    selected = selected_tasks(suite, patterns)
    if missing := [task for task in selected if task not in sources]:
        raise SystemExit(f"{bench} names {missing[0]}, which no installed package has")
    return [{"path": str(sources[task].directory), "source": bench} for task in selected]


def selected_tasks(suite: str, patterns: Sequence[str]) -> list[str]:
    """The tasks of the suite manifest ``suite`` that match one of ``patterns``, all without one. The command
    ends here for a pattern that none matches."""
    from tide.tasks.suites import bench_of

    task_ids = list(suite_tasks(suite))
    for pattern in patterns:
        if not any(fnmatchcase(task, pattern) for task in task_ids):
            raise SystemExit(f"No task of {bench_of(suite)} matches {pattern!r}; choose --bench")
    return [
        task for task in task_ids if not patterns or any(fnmatchcase(task, p) for p in patterns)
    ]


def harbor_datasets(folders: Iterable[Path]) -> list[dict]:
    """Tasks given by their folders as Harbor finds them, in the places they lie in."""
    names: dict[Path, list[str]] = {}
    for folder in folders:
        names.setdefault(folder.parent, []).append(folder.name)
    try:
        for place, (first, *_) in names.items():
            bench_of_task(
                place / first
            )  # each trial reads it, too late to say what is wrong with it
    except ValueError as error:
        raise SystemExit(str(error)) from None
    # Harbor takes the names for patterns.
    return [
        {"path": str(place), "task_names": [glob.escape(name) for name in found]}
        for place, found in names.items()
    ]


def agent_card_at(path: str | Path) -> AgentCard:
    """The agent's card in the file at ``path``. The command ends here for one that is missing or
    malformed."""
    try:
        return load_agent_card(path)
    except (OSError, yaml.YAMLError, ValueError) as exc:  # no file, no YAML, no card
        raise SystemExit(f"Agent card {path}: {exc}") from None


def describe_agent(agent: dict, path: str) -> None:
    """Give Harbor the agent name and the model it displays and groups results by: the main model
    of the agent's card at ``path``, the one the agent runs with, which Harbor shows alone.
    Harbor imports the class from ``import_path``, unless it has an agent of its own by that name,
    such as codex, which goes before: ours has another name then. The card is read here, so a missing
    or malformed one stops the run before any trial."""
    card = agent_card_at(path)
    agent["name"] = f"tide-{card.name}" if card.name in AgentName.values() else card.name
    if card.main_model is not None:
        agent["model_name"] = card.main_model.model


# NAME=value of a command, as env takes it, but no flag (--name=value), and no value that is only a
# reference: to the environment ($NAME) or to what tide fills in ({token}).
_ASSIGNMENT = re.compile(r"""(?:^|[\s;&("'])([A-Za-z_]\w*)=["']?(?![\s"'${]|$)""")


def refuse_secrets(command: str) -> None:
    """The launch command is part of the results, which are uploaded; Harbor takes the values of
    sensitive environment variables out of them, and nothing else."""
    from harbor.utils.env import is_sensitive_env_key

    for name in _ASSIGNMENT.findall(command):
        if is_sensitive_env_key(name):
            raise SystemExit(
                f"The agent's command holds a secret, {name}: it is recorded with the results. "
                f"Pass it with --ae {name}=... or set {name} in the environment, which the agent "
                "inherits"
            )


def run_options(given: dict) -> RunOptions:
    """The run options among what a person gave a command, by name, None for one not given. The
    command ends here for wrong ones."""
    options = {name: given[name] for name in RunOptions.model_fields if given.get(name) is not None}
    try:
        return RunOptions.given(options)
    except ValueError as exc:
        raise SystemExit(str(exc)) from None


def real_seconds(options: RunOptions) -> float:
    """The most real time that an episode's play takes. A tempo below 1 stretches it; one above 1
    shortens it only when the machine keeps up."""
    scored = 60 * options.duration_minutes
    if options.clock == "token":
        return scored * TOKEN_CLOCK_REAL_TIME_FACTOR
    return scored / min(options.tempo or 1, 1)


def agent_timeout_s(play_s: float, tasks: Iterable[Path]) -> float | None:
    """The time Harbor gives an agent whose episodes take ``play_s``, one for all its tasks; None
    when each task's own limit allows that much."""
    limits = [
        tomllib.loads(path.read_text()).get("agent", {}).get("timeout_sec", TASK_AGENT_TIMEOUT_S)
        for path in (task / "task.toml" for task in tasks)
    ] or [TASK_AGENT_TIMEOUT_S]
    needed = SETUP_ALLOWANCE_S + play_s
    return max(needed, *limits) if needed > min(limits) else None


def _longest_play_s(options: RunOptions, folders: SuiteManifest | None) -> float:
    """The most real time that an episode with ``options`` takes, of a suite or of the tasks in
    ``folders``, which have times of their own and an allowance more. The command ends here for an option
    they do not take."""
    if folders is None:
        if options.language is not None:
            raise SystemExit(
                f"language={options.language}: only tasks given by their folders have languages"
            )
        return real_seconds(options)
    from tide.tasks.catalog import load_task

    seconds, problems = [], []
    for task in folders.task_ids:
        try:
            source = folders.source(task, options.language)
            seconds.append(real_seconds(load_task(source).run_options(options)))
        except ValueError as exc:
            problems.append(str(exc))
    if problems:
        raise SystemExit("\n".join(problems))
    return FOLDER_ALLOWANCE_S + max(seconds)


def job_config(
    *,
    card: str,
    command: str,
    suite: str | None = None,
    patterns: Sequence[str] = (),
    folders: SuiteManifest | None = None,
    agent_options: Sequence[str] = (),
    environment_options: Sequence[str] = (),
) -> dict:
    """The configuration of a job in which the agent of ``card``, started by ``command``, plays the tasks in
    ``folders`` (suites.py folder_suite) or those of the ``suite`` that match ``patterns``.

    ``agent_options`` and ``environment_options``, the NAME=VALUE of Harbor's --ak and --ek, are only checked
    and reckoned with: Harbor merges them into the configuration."""
    from harbor.cli.utils import parse_kwargs

    from tide.tasks.suites import bench_of, default_suite

    # The lane and the machine are checked here, before Harbor starts and makes the job's directory.
    environment = parse_kwargs(list(environment_options))
    if unknown := sorted(environment.keys() - {"lane", "machine"}):
        raise SystemExit(f"--ek takes lane=NUMBER, and not {', '.join(unknown)}")
    if environment.get("lane") is not None:
        from tide.sandbox.lane import check_lane
        from tide.tasks.catalog import task_ports

        try:
            check_lane(int(environment["lane"]), task_ports())
        except ValueError as exc:
            raise SystemExit(str(exc)) from None
    if folders is None:
        suite = suite or default_suite()
        given = bench_tasks(suite, patterns)
        places, named = [Path(task["path"]) for task in given], {"tasks": given}
    else:
        places = [source.directory for source in folders.folders.values()]
        named = {"datasets": harbor_datasets(places)}
    refuse_secrets(command)
    # Absolute, so the job's saved configuration names the same card from anywhere.
    kwargs = {"agent_card": str(Path(card).resolve()), "agent_command": command}
    kwargs["bench"] = bench_of(suite)
    agent = {"import_path": AGENT, "kwargs": kwargs}
    describe_agent(agent, kwargs["agent_card"])
    options = run_options(kwargs | parse_kwargs(list(agent_options)))
    timeout = agent_timeout_s(_longest_play_s(options, folders), places)
    if timeout is not None:
        agent["override_timeout_sec"] = timeout
    config = {
        "jobs_dir": "jobs",
        "n_concurrent_trials": 1,
        "environment": {"import_path": ENVIRONMENT if has_sandbox() else MAC_ENVIRONMENT},
        "agents": [agent],
        **named,
    }
    if not has_sandbox():
        config["verifier"] = {"import_path": MAC_VERIFIER}
    if folders is not None:
        # An episode the sandbox or the task broke says nothing about the agent (integration.py).
        config["retry"] = {"max_retries": 1, "include_exceptions": ["EpisodeBroken"]}
    return config
