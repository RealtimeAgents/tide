"""What the leaderboard shows of an agent, worked out on this computer from the jobs it played. ``tide run`` and ``tide
resume`` end with it and keep it as ``scores.json`` in the job's folder, and ``tide report`` ends with it.

The measures have the names and rules of the leaderboard's site:

    Pass@1           the share of the episodes that passed
    Pass^3           the share of the tasks that passed in all three runs, or ^k in as many as there were
    Time per Step    the mean time from one action to the next, over all such gaps of all episodes
    Tokens per Task  the mean of input and output together, over the episodes whose calls were counted
    Cost per Task    the mean, over the episodes whose cost is known

and beside them Time per Task, the mean length of an episode. An episode that failed or broke counts as one that did not
pass. Neither Pass@1 nor Pass^k is there until every episode counts. As in a package, what is not known is left out.
"""

from __future__ import annotations

import fcntl
import json
import tomllib
from collections import defaultdict
from collections.abc import Iterable, Iterator, Sequence
from contextlib import suppress
from datetime import UTC, datetime
from itertools import pairwise
from pathlib import Path
from statistics import fmean

from harbor.models.job.plugin import BaseJobPlugin

from tide.evaluation.harbor.report import aggregate
from tide.evaluation.harbor.results import job_label, trial_seconds
from tide.evaluation.harbor.verdict import (
    BROKEN,
    RUNNING,
    harbor_result,
    judge,
    plays_folders,
    trial_dirs,
)
from tide.evaluation.records.from_outside import actions
from tide.evaluation.records.model_calls import CALLS, read_calls, total
from tide.evaluation.records.run_records import LIFECYCLE, TRACE, read_json
from tide.tasks.conversation import EVENTS

PLUGIN = "tide.evaluation.harbor.scores:Scores"
FILE = "scores.json"
SCHEMA_VERSION = "0.1.0"
RUNS = 3  # that the leaderboard asks for
_SAME_ACTION_S = 0.5  # keys no further apart are one action, and so is the wheel while it turns
_SITE_ORDER = ("work", "life", "play")
# What came of an answer that was an action. A wait is none, and nor is one that never ran, as beyond a limit.
_ACTED = ("applied", "rejected")


# ---- an episode ----------------------------------------------------------------------------------


def gaps(inputs: Sequence[tuple[float, str]]) -> list[float]:
    """The seconds from each action of a product to the next. ``inputs`` are its clicks, keys and turns of the wheel in
    their order, each at its time."""
    acts, wheel = [], None
    for at, kind in inputs:
        if kind != "wheel" or wheel is None or at - wheel > _SAME_ACTION_S:
            acts.append((at, kind))
        if kind == "wheel":
            wheel = at
    return [
        at - before
        for (before, one), (at, other) in pairwise(acts)
        if not (one == other == "key" and at - before < _SAME_ACTION_S)
    ]


def steps(trial: Path) -> dict:
    """How many ``actions`` the episode in ``trial`` had, and the mean seconds from one to the next, where they are
    known. Of a product there are those that came through the system: what went straight into Chrome is not seen, so
    of one without any there is no number."""
    count, between = _between(trial)
    said = {"actions": count, "time_per_step_s": round(fmean(between), 3) if between else None}
    return {name: value for name, value in said.items() if value is not None}


def _between(trial: Path) -> tuple[int | None, list[float]]:
    evidence, events = trial / "agent/benchmark", trial / "agent" / EVENTS
    if (evidence / LIFECYCLE).is_file() or (
        evidence / TRACE
    ).is_file():  # of an agent that connects
        done = sorted(at for one, at in actions(evidence) if one.get("status") in _ACTED)
        return len(done), [at - before for before, at in pairwise(done)]
    if not events.is_file():
        return None, []
    noted = map(json.loads, filter(None, events.read_text(encoding="utf-8").split("\n")))
    inputs = [(event["at_s"], event["type"]) for event in noted if event["kind"] == "input"]
    between = gaps(inputs)
    return len(between) + 1 if inputs else None, between


def _utc(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _episode(job: Path, row: dict) -> dict:
    """What the site shows of the episode of ``row`` in the report of ``job``."""
    trial = job / row["trial"]
    result = harbor_result(trial)
    began, seconds = trial_seconds(trial, result)
    began = result.get("started_at") if began is None else _utc(began)
    calls = trial / "agent" / CALLS
    told = read_calls(calls.read_text(encoding="utf-8")) if calls.is_file() else []
    used = total(told) if told else {}
    said = {
        "task": row["task_id"],
        "category": row.get("category"),
        "trial": f"{job.name}/{row['trial']}",
        "passed": row["solved"],
        "started_at": began,
        "duration_s": None if seconds is None else round(seconds, 1),
        **steps(trial),
        **known_use(used),
        "uncounted_calls": used.get("uncounted_calls") or None,
        "error": row["error_reason"] if row["status"] == "error" or row.get("broke") else None,
    }
    return {name: value for name, value in said.items() if value is not None}


def known_use(used: dict) -> dict:
    """The tokens and the cost of an episode, of what its calls ``used`` together (model_calls.total)."""
    names = ["input_tokens", "output_tokens", "cost_usd"]
    if used.get("calls") and used["calls"] == used["uncounted_calls"]:  # nobody knows what any used
        names = names[2:]  # but a line may say what all of them cost together
    return {name: used[name] for name in names if name in used}


# ---- all of them ---------------------------------------------------------------------------------


def measures(episodes: list[dict], tasks: int, runs: int) -> dict:
    """The measures over the ``episodes``, of ``tasks`` tasks that each were to have ``runs``. A package has them, too
    (evaluation/package.py)."""
    passed: dict[str, int] = defaultdict(int)
    for episode in episodes:
        passed[episode["task"]] += episode["passed"]
    # The mean over all gaps, of which a longer episode has more.
    between = [
        (one["time_per_step_s"], one["actions"] - 1) for one in episodes if "time_per_step_s" in one
    ]
    seconds = [episode["duration_s"] for episode in episodes if "duration_s" in episode]
    counted = [
        episode["input_tokens"] + episode["output_tokens"]
        for episode in episodes
        if "input_tokens" in episode and "output_tokens" in episode
    ]
    priced = [episode["cost_usd"] for episode in episodes if "cost_usd" in episode]
    made = {"episodes": len(episodes), "passed": sum(passed.values())}
    if len(episodes) == tasks * runs:
        made["pass@1"] = round(made["passed"] / len(episodes), 4)
        if runs > 1:
            made[f"pass^{runs}"] = round(sum(n == runs for n in passed.values()) / tasks, 4)
    if seconds:
        made["time_per_task_s"] = round(fmean(seconds), 1)
    if between:
        made["time_per_step_s"] = round(fmean(*zip(*between, strict=True)), 3)
    if counted:
        made |= {"tokens_per_task": round(fmean(counted)), "tokens_known_of": len(counted)}
    if priced:
        made |= {"cost_per_task_usd": round(fmean(priced), 6), "cost_known_of": len(priced)}
    return made


def categories_of(job: Path) -> dict[str, str | None]:
    """What the task folders of ``job`` have as ``category`` in Harbor's own table [metadata], by task; nothing of a
    folder that is gone."""
    said = {}
    for trial in read_json(job / "lock.json").get("trials", ()):
        file = Path(trial["task"].get("path") or "") / "task.toml"
        if file.is_file():
            metadata = tomllib.loads(file.read_text(encoding="utf-8")).get("metadata", {})
            said[trial["task"]["name"]] = metadata.get("category")
    return said


def _chosen(job: Path) -> set[str] | None:
    """The tasks that ``job`` was to play, which may be some of a bench alone; None when it does not say."""
    trials = read_json(job / "lock.json").get("trials")
    return trials and {trial["task"]["name"] for trial in trials}


def in_order(categories: Iterable[str | None]) -> list[str]:
    """The different ``categories``, as the site has them; none for one alone, which is all there is."""
    named = [name for name in dict.fromkeys(categories) if name]
    ours = [name for name in _SITE_ORDER if name in named]
    return [*ours, *(name for name in named if name not in ours)] if len(named) > 1 else []


def scores_of(jobs: Sequence[Path]) -> dict:
    """The scores of one agent over its ``jobs``: the runs of a task are the trials of one job (-k), of several, or
    both. ValueError when a job cannot be added up."""
    rows = []
    categories: dict[str, str | None] = {}
    planned: dict[str, int] = defaultdict(int)
    for job in map(Path, jobs):
        said, chosen = categories_of(job), _chosen(job)
        for task in aggregate(job)["tasks"]:
            if chosen is not None and task["task_id"] not in chosen:
                continue
            task.setdefault("category", said.get(task["task_id"]))
            categories[task["task_id"]] = task["category"]
            own = task.get("trials", [task])
            planned[task["task_id"]] += len(own)
            rows += [(job, {**task, **trial}) for trial in own if trial["solved"] is not None]
    if not rows:
        raise ValueError("no episode counts")
    played = sorted((_episode(*row) for row in rows), key=lambda one: one.get("started_at", "~"))
    run: dict[str, int] = defaultdict(int)
    for episode in played:
        run[episode["task"]] += 1
        episode["run"] = run[episode["task"]]
    order = list(categories)
    played.sort(key=lambda one: (order.index(one["task"]), one["run"]))
    # Of several jobs one may have an episode that another lacks, so there the episodes say how many runs there are.
    runs = max((planned if len(jobs) == 1 else run).values())

    def over(tasks: list[str]) -> dict:
        return measures([one for one in played if one["task"] in tasks], len(tasks), runs)

    episodes = [{"run": episode["run"], **episode} for episode in played]
    by_run = [[one for one in episodes if one["run"] == number + 1] for number in range(runs)]
    return {
        "schema_version": SCHEMA_VERSION,
        "agent": job_label(Path(jobs[0])),
        "tasks": len(order),
        "runs": runs,
        **_resumed_with(jobs),
        "overall": over(order),
        "categories": {
            name: over([task for task in order if categories[task] == name])
            for name in in_order(categories.values())
        },
        "by_run": [
            {
                "run": number,
                "started_at": min(one.get("started_at", "~") for one in own),
                "passed": sum(one["passed"] for one in own),
                "episodes": len(own),
            }
            for number, own in enumerate(by_run, 1)
            if own
        ],
        "episodes": episodes,
    }


# ---- for the terminal ----------------------------------------------------------------------------


def compact(number: float) -> str:
    """``number`` with three digits that count, as the site writes tokens: 412K."""
    number = float(f"{number:.3g}")
    for unit, size in (("M", 1e6), ("K", 1e3)):
        if number >= size:
            return f"{number / size:g}{unit}"
    return f"{number:g}"


def dollars(cost: float) -> str:
    return f"${cost:.4f}" if 0 < cost < 0.01 else f"${cost:.2f}"


def shown(made: dict, runs: int) -> dict[str, str]:
    """The measures ``made`` of so many ``runs`` by the names of the site, each as it is written there."""
    every = f"pass^{runs if runs > 1 else RUNS}"
    names = {
        "Pass@1": ("pass@1", "{:.1%}".format),
        every.capitalize(): (every, "{:.1%}".format),
        "Time per Task": ("time_per_task_s", "{:.1f}s".format),
        "Time per Step": ("time_per_step_s", "{:.2f}s".format),
        "Tokens per Task": ("tokens_per_task", compact),
        "Cost per Task": ("cost_per_task_usd", dollars),
    }
    return {
        head: write(made[name]) if name in made else "—" for head, (name, write) in names.items()
    }


def _table(rows: list[list[str]]) -> list[str]:
    """The ``rows``, the first of which are the heads: the first column to the left, the others to the right."""
    widths = [max(map(len, column)) for column in zip(*rows, strict=True)]
    return [
        "  ".join([first.ljust(widths[0]), *map(str.rjust, rest, widths[1:])]).rstrip()
        for first, *rest in rows
    ]


def _several(number: int, thing: str) -> str:
    return f"{number} {thing}{'' if number == 1 else 's'}"


def _started(run: dict) -> str:
    """By this computer's clock, as the folder of a job is."""
    if run["started_at"] == "~":
        return "—"
    return datetime.fromisoformat(run["started_at"]).astimezone().strftime("%Y-%m-%d %H:%M")


def _by_task(made: dict) -> list[list[str]]:
    """A row for each task: how each run ended, and the means over them."""
    own = defaultdict(list)
    for episode in made["episodes"]:
        own[episode["task"]].append(episode)

    def mean(episodes: list[dict], *names: str) -> float | None:
        known = [
            sum(one[n] for n in names) for one in episodes if all(name in one for name in names)
        ]
        return fmean(known) if known else None

    rows = [["Task", "Passed", "Seconds", "Actions", "Tokens", "Cost"]]
    for task, episodes in own.items():
        cells = {
            "{:.1f}".format: mean(episodes, "duration_s"),
            "{:.0f}".format: mean(episodes, "actions"),
            compact: mean(episodes, "input_tokens", "output_tokens"),
            dollars: mean(episodes, "cost_usd"),
        }
        ended = {
            one["run"]: "✓" if one["passed"] else "!" if one.get("error") else "✗"
            for one in episodes
        }
        marks = " ".join(ended.get(number + 1, "·") for number in range(made["runs"]))
        numbers = ["—" if value is None else write(value) for write, value in cells.items()]
        rows.append([task, marks, *numbers])
    return rows


def text(made: dict) -> str:
    """The scores as a terminal shows them."""
    heads = ["", "Passed", *shown(made["overall"], made["runs"])]
    groups = {"Overall": made["overall"], **made["categories"]}
    rows = [
        [
            name[:1].upper() + name[1:],
            f"{own['passed']} of {own['episodes']}",
            *shown(own, made["runs"]).values(),
        ]
        for name, own in groups.items()
    ]
    many = f"{_several(made['tasks'], 'task')}, {_several(made['runs'], 'run')} of each"
    lines = [f"{made['agent']}: {many}", "", *_table([heads, *rows])]
    overall, wanted = made["overall"], made["tasks"] * made["runs"]
    there = overall["episodes"]
    notes = []
    if there < wanted:
        notes.append(
            f"{there} of {wanted} episodes count so far, so there is no score yet; `tide resume"
            f"{made.get('resume_with', '')}` plays the others."
        )
    elif made["runs"] == 1:
        notes.append(f"Pass^{RUNS} needs {RUNS} runs of each task: tide run -k {RUNS}")
    if 0 < (tokens := overall.get("tokens_known_of", 0)) < there:
        notes.append(f"Tokens were counted in {tokens} of {there} episodes.")
    if 0 < (priced := overall.get("cost_known_of", 0)) < there:
        notes.append(f"The cost is known for {priced} of {there} episodes.")
    if any("uncounted_calls" in episode for episode in made["episodes"]):
        notes.append("Some model calls gave no count.")
    if wrong := [one for one in made["episodes"] if one.get("error")]:
        counts = "counts" if len(wrong) == 1 else "count"
        notes.append(
            f"{_several(len(wrong), 'episode')} ended with an error, and {counts} as not passed (!):"
        )
        notes += [
            f"  {one['task']}, run {one['run']}: {one['error'].splitlines()[0]}" for one in wrong
        ]
    if notes:
        lines += ["", *notes]
    if made["runs"] > 1:
        runs = [
            [str(run["run"]), _started(run), f"{run['passed']} of {run['episodes']}"]
            for run in made["by_run"]
        ]
        lines += ["", *_table([["Run", "Started", "Passed"], *runs])]
    return "\n".join([*lines, "", *_table(_by_task(made))])


def _resumed_with(jobs: Sequence[Path]) -> dict:
    """What ``tide resume`` has to be told for the trials that do not count, as one that never began for its lane was
    busy; {} where it plays them by itself."""
    kinds = {
        (harbor_result(trial).get("exception_info") or {}).get("exception_type")
        for job in jobs
        for trial in trial_dirs(job)
        if judge(trial).state == "invalid"
    }
    more = sorted(kinds - {None, *BROKEN})
    return {"resume_with": "".join(f" -f {kind}" for kind in more)} if more else {}


def show(jobs: Sequence[Path]) -> None:
    """Print the scores of each agent that played one of the ``jobs``, on each setup."""
    for name, of_one in _apart(list(dict.fromkeys(Path(job).resolve() for job in jobs))):
        try:
            print("", text(scores_of(of_one) | {"agent": name}), sep="\n", flush=True)
        except ValueError as error:
            print(f"\nNo scores: {error}", flush=True)


def _apart(jobs: list[Path]) -> Iterator[tuple[str, list[Path]]]:
    """The ``jobs`` that are added up, each with what to call them. Those of task folders are apart as in the
    report over them (products.py); a name that two have says what else they differ in."""
    from tide.evaluation.harbor.products import by_setup

    if len(jobs) == 1 or not all(map(plays_folders, jobs)):
        own = defaultdict(list)
        for job in jobs:
            own[job_label(job)].append(job)
        yield from own.items()
        return
    setups = by_setup(jobs, [aggregate(job) for job in jobs])
    names = [job_label(own[0][0]) for own in setups]
    set_to = [_set_to(*own[0][1:]) for own in setups]
    for name, mine, own in zip(names, set_to, setups, strict=True):
        others = [one for other, one in zip(names, set_to, strict=True) if other == name]
        apart = [f"{k} {v}" for k, v in mine.items() if any(one.get(k) != v for one in others)]
        yield " · ".join([name, *apart]), [job for job, _, _ in own]


def _set_to(config: dict, report: dict) -> dict:
    """What a job's agent was given: its run options, or the simulated user of a product."""
    user = config["agents"][0].get("kwargs", {}).get("user")
    return {**(report.get("options") or {}), **({"simulated user": user} if user else {})}


class Scores(BaseJobPlugin):
    """The Harbor job plugin that ends a job with them. Harbor's own table stays as it is: it has a mean reward, and
    its Pass@k is of the tasks solved in any of k runs."""

    async def on_job_start(self, job):
        self.job = Path(job.job_dir)
        # Held as long as this program lives, however it ends: nobody may go on with the job meanwhile (verdict.py).
        self.running = (self.job / RUNNING).open("w")
        with suppress(OSError):  # some file systems have no locks
            fcntl.flock(self.running, fcntl.LOCK_EX)
        # Those of an earlier run of the job are not its own any more, whether this one comes to its end or not.
        (self.job / FILE).unlink(missing_ok=True)

    async def on_job_end(self, job_result):
        try:
            made = scores_of([self.job])
        except (
            ValueError,
            OSError,
        ) as error:  # which must not make a job that was played look failed
            print(f"\nNo scores: {error}", flush=True)
            return
        place = self.job / FILE
        place.write_text(json.dumps(made, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print("", text(made), "", f"These are in {place}", sep="\n", flush=True)
