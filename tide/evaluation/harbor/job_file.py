"""A job in a file, for ``tide run -c``. The form is Harbor's (``uv run harbor job schema``), and what Harbor has no
place for stands under ``tide``, as a task.toml has it under ``[metadata.tide]``:

    datasets:
      - name: realtime-bench     # as --bench names it; its task_names are those of --task
    agents:
      - name: benson             # as --agent names it; its model_name is --model
    environment:
      type: mac:my-mac           # as --env names it: or linux, or windows
    n_attempts: 3                # this and the other HARBORS go to it as they are
    tide:                        # the other options of tide run, by their names
      account: openrouter
      seed: 1

Tasks that are folders are ``tasks: [{path: examples/tasks/tea}]``, or a dataset with a ``path``. The config.json that
Harbor keeps with a job's results is such a file too, one in which everything is filled in: it is read back into
the same, so that the job can be played again, and with another option.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from difflib import get_close_matches
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any

import yaml

from tide.evaluation.agents import Program
from tide.evaluation.harbor.job_config import AGENT
from tide.evaluation.harbor.job_cost import RECORD
from tide.evaluation.harbor.verdict import AT_ONCE
from tide.evaluation.records.run_records import read_json
from tide.evaluation.run_options import RunOptions
from tide.interface.agent_card import load_agent_card
from tide.sandbox.places import ELSEWHERE
from tide.tasks.folder import folders_in

# What fills in an agent that connects and one that lives in the machine (job_config.py, direct/job.py).
CONNECTS, LIVES = AGENT, "tide.direct.harbor:DirectAgent"
# The options of tide run that Harbor has no place for.
OURS = (
    *RunOptions.model_fields, "effort", "account", "accounts", "speech", "simulated_user", "image", "vnc",
    "shared_network", "max_job_cost_usd",
)  # fmt: skip
# What stands beside those three and means the same to a job of tide's as to Harbor. The rest of what Harbor has
# does nothing here, or something else than it says.
HARBORS = (
    "job_name", "jobs_dir", "n_attempts", "n_concurrent_trials", "retry", "agent_timeout_multiplier",
    "quiet", "debug",
)  # fmt: skip
# What tide works out for each job from the rest.
_WORKED_OUT = {"override_timeout_sec", "override_setup_timeout_sec"}


@dataclass
class JobFile:
    """What a file says, as the options of ``tide run`` would; None and empty where it says nothing."""

    bench: str | None = None
    tasks: list[str] = field(default_factory=list)
    agent: str | Program | None = None
    gone: Path | None = (
        None  # the card of an agent that the file names, which is not there any more
    )
    model: str | None = None
    env: str | None = None
    lane: int | None = None
    tide: dict[str, Any] = field(default_factory=dict)
    harbor: dict[str, Any] = field(default_factory=dict)  # what is Harbor's alone, in its places

    def forget_agent(self) -> None:
        """Drop all that is said of the agent, for another that takes its place."""
        self.agent = self.model = None
        for name in ("image", "effort"):
            self.tide.pop(name, None)
        self.harbor.pop("agents", None)


def read_job_file(path: Path) -> JobFile:
    """The job in the file at ``path``. ValueError, for whoever wrote it, when it is none."""
    try:
        said = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        file = _read(said)
        # The cap of a job that is played again stands beside its configuration (job_cost.py).
        if cap := read_json(path.parent / RECORD).get("max_job_cost_usd"):
            file.tide.setdefault("max_job_cost_usd", cap)
        return file
    except (OSError, yaml.YAMLError, ValueError) as error:
        raise ValueError(f"{path}: {error}") from None


def with_harbors(made: dict, harbor: dict) -> dict:
    """The configuration ``made`` of a job with what its file says to Harbor laid over it. Of its ``retry`` the rest
    stays: which failures are played again is tide's to say."""
    both = {"agents": [made["agents"][0] | harbor.get("agents", [{}])[0]]}
    if "retry" in harbor:
        both["retry"] = made.get("retry", {}) | harbor["retry"]
    return made | harbor | both


def _read(said: Any) -> JobFile:
    if not isinstance(said, dict):
        raise ValueError("a job is a list of names and values")  # noqa: TRY004 -- what is wrong is the file
    said = dict(said)
    file = JobFile(tide=_ours(said.pop("tide", None) or {}))
    agents, environment = (
        said.pop("agents", None) or [{}],
        dict(said.pop("environment", None) or {}),
    )
    if len(agents) != 1:
        raise ValueError(
            f"agents has {len(agents)}: a job has one, as a report compares whole jobs"
        )
    agent, bench = dict(agents[0]), None
    filled_in = agent.pop("import_path", None)
    if filled_in in (CONNECTS, LIVES):
        bench = _read_back(file, said, filled_in, agent, environment)
    elif filled_in is not None:
        raise ValueError(f"{filled_in} is no agent of tide's: uv run harbor run -c plays with it")
    else:
        file.agent, file.model = agent.pop("name", None), agent.pop("model_name", None)
        file.env = environment.pop("type", None)
        if kwargs := agent.pop("kwargs", None):
            raise ValueError(f"kwargs of agents: write {', '.join(kwargs)} under tide")
        kwargs = environment.pop("kwargs", None) or {}
        file.lane = kwargs.pop("lane", None)
        if kwargs:
            raise ValueError(f"kwargs of environment: write {', '.join(kwargs)} under tide")
    file.bench, file.tasks = _tasks(
        said.pop("datasets", None) or (), said.pop("tasks", None) or (), bench
    )
    _only(said, "a job", *HARBORS, also="datasets, tasks, agents, environment and tide")
    _only(agent, "agents", "env", also="name and model_name")
    _only(environment, "environment", also="type")
    file.harbor = said | ({"agents": [agent]} if agent else {})
    return file


def _ours(given: dict) -> dict:
    for name in given:
        if name not in OURS:
            near = get_close_matches(name, OURS, 1)
            hint = f"did you mean {near[0]}?" if near else f"it takes {', '.join(OURS)}"
            raise ValueError(f"tide has no {name}; {hint}")
    return {name: value for name, value in given.items() if value is not None}


def _read_back(
    file: JobFile, said: dict, filled_in: str, agent: dict, environment: dict
) -> str | None:
    """Take what tide filled in out of ``said``, ``agent`` and ``environment`` and put into ``file`` what it was
    filled in from. The bench whose tasks they are, None for folders."""
    own, machine = agent.pop("kwargs", None) or {}, environment.pop("kwargs", None) or {}
    environment.pop("import_path", None)
    for name in ("name", "model_name", *_WORKED_OUT):
        agent.pop(name, None)
    # Harbor left out what is as it has it by itself, which is not as tide has it.
    said.setdefault("n_concurrent_trials", AT_ONCE)
    said["retry"] = {"max_retries": 0} | (said.get("retry") or {})
    # Played again it is another job, under a name of its own.
    for name in ("job_name", "verifier", "environment_build_timeout_multiplier"):
        said.pop(name, None)
    if filled_in == CONNECTS:
        file.env, file.lane = machine.get("machine"), machine.get("lane")
        file.tide |= _ours({name: own.get(name) for name in RunOptions.model_fields})
        card = Path(own["agent_card"])
        if card.is_file():
            written = yaml.safe_load(card.read_text(encoding="utf-8")).get("command")
            file.agent = Program(load_agent_card(card), own["agent_command"], written)
        else:  # a copy of tide's, which somebody cleared away: another agent may take its place
            file.gone = card
        return own.get("bench")
    host = machine.get("host")
    system = own.get("system")
    file.env = system if system in ELSEWHERE else f"mac:{host}" if host else "mac"
    file.agent, file.model = own["product"], own.get("model")
    file.tide |= _ours(
        {name: own.get(name) for name in ("account", "accounts")}
        | {
            name: machine.get(name)
            for name in ("image", "vnc", "language", "seed", "shared_network")
        }
        | {"simulated_user": own.get("user"), "speech": own.get("input") == "speech"}
    )
    return None


def _tasks(
    datasets: Iterable[dict], tasks: Iterable[dict], filled_in: str | None
) -> tuple[str | None, list[str]]:
    """The bench and the tasks, as --bench and --task name them."""
    if filled_in is not None:  # the bench: the places of its tasks, which are called as these are
        return filled_in, [Path(one["path"]).name for one in tasks]
    bench, named = None, []
    for one in datasets:
        _only(one, "datasets", "name", "version", "path", "task_names")
        wanted = one.get("task_names") or []
        if "path" in one:
            named += _in_folder(one["path"], wanted) if wanted else [str(one["path"])]
            continue
        if bench is not None:
            raise ValueError("datasets names two benches: a job has one")
        bench = "@".join(str(one[part]) for part in ("name", "version") if one.get(part))
        named += wanted
    for one in tasks:
        _only(one, "tasks", "path")
        named.append(str(one["path"]))
    return bench, named


def _in_folder(place: str, wanted: list[str]) -> list[str]:
    folders: dict[str, str] = {}
    twice = set()
    for folder in folders_in(place):
        if folders.setdefault(folder.name, str(folder)) != str(folder):
            twice.add(folder.name)
    found = {want: [name for name in folders if fnmatchcase(name, want)] for want in wanted}
    if both := sorted(twice.intersection(*[[name for names in found.values() for name in names]])):
        raise ValueError(
            f"{place} has two tasks called {both[0]}: give the path of the one you mean"
        )
    if none := [want for want, names in found.items() if not names]:
        raise ValueError(f"{place} has no task {none[0]}")
    return list(dict.fromkeys(folders[name] for names in found.values() for name in names))


def _only(one: dict, where: str, *names: str, also: str = "") -> None:
    if unknown := sorted(
        name for name, value in one.items() if name not in names and value is not None
    ):
        takes = ", ".join(filter(None, (also, *names)))
        raise ValueError(f"{where} has no {unknown[0]}: it takes {takes}")
