"""Read-only presentation of Harbor jobs and benchmark trial outcomes, for ``tide view``."""

from collections import defaultdict
from pathlib import Path
from urllib.parse import quote

from tide.evaluation.harbor.progress import given_progress, mean_progress
from tide.evaluation.harbor.verdict import (
    harbor_result,
    judge,
    kept_evaluation,
    language_asked,
    of_folders,
    shared_network,
    trial_dirs,
)
from tide.evaluation.records.run_records import read_json
from tide.evaluation.run_options import RunOptions, shown
from tide.sandbox.places import ELSEWHERE, PLACES

# How the results page names an outcome, and the state of a trial that does not count.
STATUS = {
    "pass": "Pass", "fail": "Fail", "timeout": "Timeout", "error": "Error", "invalid": "Invalid",
    "interrupted": "Interrupted", "not_finished": "Not finished",
}  # fmt: skip


def _agent_label(recorded, language, shares_network=False):
    """The display name of the agent a trial records, with the run options that are off unless a run
    sets them: the same agent at two tempos or on two clocks is two results. So is a product
    that was spoken to and one that got its sentences as text, or on two systems, or in a ``language`` it was
    told, or one that had the computer's network."""
    name = recorded.get("agent_name")
    if name is None:
        return None
    plain = RunOptions().record()
    options = (recorded.get("task") or {}).get("options") or {}
    parts = [
        f"{option} {value:g}" if isinstance(value, float) else f"{option} {value}"
        for option, value in shown(options).items()
        if plain.get(option) is None
    ]
    if recorded.get("input") == "speech":
        parts.append("spoken to")
    if recorded.get("system") in ELSEWHERE:
        parts.append(ELSEWHERE[recorded["system"]])
    if machine := recorded.get("machine"):  # a connected agent's, where it is not the Linux sandbox
        parts.append(f"on {PLACES[machine].called}")
    if shares_network:
        parts.append("shared network")
    if language:
        parts.append(f"language {language}")
    return " · ".join([name, *parts])


def _agent(trial_dir, result):
    """The id and the label of the trial's agent, by its card (interface/agent_card.py), which names
    its version, model and reasoning effort: a trial of an agent that connects has it in its request, one of a
    product in its result. (None, None) for a trial that stopped before it recorded it."""
    recorded = read_json(trial_dir / "agent/request.json")
    recorded = recorded or (result.get("agent_result") or {}).get("metadata") or {}
    config = result.get("config") or {}
    label = _agent_label(recorded, language_asked(config), shared_network(config))
    return recorded.get("agent_id"), label


def _unrecorded(config):
    """What to call an agent whose trial recorded no card: as the command names it, the product's
    folder or the card's file, and its model."""
    agent = config.get("agent") or {}
    kwargs = agent.get("kwargs") or {}
    named = kwargs.get("product") or kwargs.get("agent_card")
    parts = (
        named and Path(named).stem,
        (agent.get("model_name") or "").rpartition("/")[2],
        ELSEWHERE.get(kwargs.get("system")),
        "shared network" if shared_network(config) else None,
    )
    return " · ".join(filter(None, parts)) or "Unknown agent"


def job_label(job_dir):
    """The label of the job's agent, from the first trial that recorded it; else the name of the
    job's directory."""
    for trial in trial_dirs(job_dir):
        _, name = _agent(trial, harbor_result(trial))
        if name:
            return name
    return job_dir.name


def _duration(evidence, metadata):
    """The seconds of the scored loop, which a trial of an agent that connects records beside its episode
    and one of a product in its result. None without a record: Harbor's own times also include the sandbox's
    set-up."""
    active = read_json(evidence / "active-loop.json") or metadata.get("active_loop")
    return active["end_unix_s"] - active["start_unix_s"] if active else None


def trial_seconds(trial_dir, result) -> tuple[float | None, float | None]:
    """When the scored loop of the trial with Harbor's ``result`` began, in Unix time, and how many seconds it took;
    None for what no record says."""
    metadata = (result.get("agent_result") or {}).get("metadata") or {}
    evidence = trial_dir / "agent/benchmark"
    active = read_json(evidence / "active-loop.json") or metadata.get("active_loop") or {}
    return active.get("start_unix_s"), _duration(evidence, metadata)


def trial_result(job_dir, trial_dir):
    verdict = judge(trial_dir)
    result = harbor_result(trial_dir)
    config = result.get("config") or read_json(trial_dir / "config.json")
    metadata = (result.get("agent_result") or {}).get("metadata") or {}
    agent_id, agent_name = _agent(trial_dir, result)
    agent_config = config.get("agent") or {}
    counted = verdict.outcome not in (None, "error")
    timed = counted and kept_evaluation(trial_dir).get("timed_results")
    reward = None if verdict.solved is None else float(verdict.solved)
    if of_folders(agent_config):
        reward = verdict.progress
    return {
        "name": trial_dir.name, "task": verdict.task,
        "agent_id": agent_id, "agent_name": agent_name or _unrecorded(config),
        "status": STATUS[verdict.outcome or verdict.state], "error_reason": verdict.reason,
        "passed": verdict.solved,
        "reward": reward,
        "progress": verdict.progress,
        "duration_s": _duration(trial_dir / "agent/benchmark", metadata),
        **({"timed_results": timed} if timed else {}),
        # Harbor's own page of the trial.
        "href": f"/jobs/{quote(job_dir.name, safe='')}/trials/{quote(trial_dir.name, safe='')}",
    }  # fmt: skip


def job_results(job_dir):
    trials = [trial_result(job_dir, path) for path in trial_dirs(job_dir)]
    # In a job of one agent, a trial that stopped before it recorded the card had the same.
    agents = {(trial["agent_id"], trial["agent_name"]) for trial in trials if trial["agent_id"]}
    if len(agents) == 1 and len(read_json(job_dir / "config.json").get("agents") or ()) == 1:
        ((agent_id, agent_name),) = agents
        for trial in trials:
            trial.update(agent_id=agent_id, agent_name=agent_name)
    groups = defaultdict(list)
    for trial in trials:
        groups[trial["task"]].append(trial)
    tasks = [
        {
            "name": task,
            "trials": attempts,
            **_passes(attempts),
            "progress": given_progress(attempts),
        }
        for task, attempts in sorted(groups.items())
    ]
    return {
        "name": job_dir.name, "display_name": job_label(job_dir), **_passes(trials),
        "progress": mean_progress(tasks), "trials": trials, "tasks": tasks,
    }  # fmt: skip


def _passes(trials):
    """How many of the trials count, and how many of those passed."""
    scored = [trial["passed"] for trial in trials if trial["passed"] is not None]
    return {
        "scored": len(scored),
        "passes": sum(scored),
        "average_pass_rate": sum(scored) / len(scored) if scored else None,
    }
