"""One report over finished jobs that differ in one setting alone (``tide report A B``):
the task seed, for how the agent does on other instances of the tasks, which the trials of one seed
cannot say, or the world tempo, for how fast a world it keeps up with (tempos.py). Each job is
aggregated on its own (report.py); this adds each task, category and the suite over the jobs.

Over seeds, two things move a solve rate, and the report keeps them apart: the seed
(``seed_spread``) and, with several trials per task (``tide run -k``), what changes from one trial
of a seed to the next (``repeat_spread``). Both are standard deviations of one seed's solve rate, so
they compare: seeds that differ in nothing but the luck of their trials spread as far as the repeats
say.
"""

from __future__ import annotations

import sys
from math import sqrt
from pathlib import Path
from statistics import fmean, stdev

from tide.evaluation.harbor.job_cost import cap_note
from tide.evaluation.harbor.progress import (
    PROGRESS_NOTE,
    mean_progress,
    percent,
    pooled_progress,
    progress_cell,
)
from tide.evaluation.harbor.repeats import task_over_trials, trials_per_task
from tide.evaluation.harbor.report import aggregate, counted_note, write_report
from tide.evaluation.harbor.tempos import (
    TEMPO_NOTES,
    sustained_cell,
    tempo_cells,
    tempo_group,
    tempo_task,
)
from tide.evaluation.harbor.verdict import judge, trial_dirs
from tide.evaluation.records.run_records import SUMMARY, read_json
from tide.tasks.folder import MADE_BY

SPREAD_METHOD = (
    "seed_spread: the sample standard deviation of the seeds' solve rates, which contains what "
    "repeats change; repeat_spread: the standard deviation of one seed's solve rate that the "
    "trials within the seeds give, null with one trial per task and seed"
)


def _over_which(reports) -> str:
    """The setting the jobs differ in, "seed" or "tempo"."""
    seeds, tempos = ([report.get(name) for report in reports] for name in ("seed", "tempo"))
    if len(set(tempos)) == 1:
        return "seed"
    if len(set(seeds)) > 1:
        raise ValueError(
            f"A report is over seeds or over tempos, not both: seeds {seeds}, tempos {tempos}"
        )
    if None in tempos:
        raise ValueError(
            "A report over tempos takes jobs that set one: without it the world runs by itself, "
            f"which is not tempo 1 (--tempo 1); tempos {tempos}"
        )
    return "tempo"


_TRIALS = "trials per task (-k)"


def runs_of_one(jobs) -> bool:
    """Whether the ``jobs`` are more runs of the same: they differ in nothing, nor in their seed or tempo, but
    perhaps in how many trials of a task each has."""
    try:
        first, *others = [_settings(job, _TRIALS) for job in jobs]
    except StopIteration:  # one in which nothing was asked of an agent yet
        return False
    return all(own == first for own in others)


def _settings(job, over: str | None = None) -> dict:
    """All that a job's trials ran under but the task and the setting ``over``, by name: aggregate
    holds the trials of a job to one another, so the first speaks for them. The names of this
    machine's paths are left out, as in aggregate."""
    request = next(filter(None, (judge(trial).request for trial in trial_dirs(job))))
    # Not what is of one task.
    settings = {k: v for k, v in request.items() if k not in (*MADE_BY, "played")}
    settings |= {**request["task"], **request["task"]["options"]}
    for name in (
        "agent_card", "agent_command", "task", "options", "task_id", "public_category", over
    ):  # fmt: skip
        settings.pop(name, None)
    if over != _TRIALS:
        settings[_TRIALS] = trials_per_task(job)
    return settings


def _check_comparable(jobs, values, over: str) -> None:
    if len(set(values)) != len(values):
        raise ValueError(
            f"A report over {over}s takes one job per {over}, not {over}s {values}; "
            f"repeat a {over} with -k"
        )
    first, *others = [_settings(job, over) for job in jobs]
    differ = []
    for name in dict.fromkeys(key for settings in (first, *others) for key in settings):
        values = [settings.get(name) for settings in (first, *others)]
        if any(value != values[0] for value in values):
            nested = any(isinstance(value, (dict, list)) for value in values)
            differ.append(name if nested else f"{name} {values}")
    if differ:
        name = "task seed" if over == "seed" else "world tempo"
        raise ValueError(f"The jobs differ in more than the {name}: {', '.join(differ)}")


def _takes_seed(jobs, seeds, by_job) -> dict[str, bool]:
    """By task, whether its scored trials report that they applied their job's seed
    (tasks/contract.py Task.applied_seed)."""
    takes: dict[str, bool] = {}
    for job, seed, tasks in zip(jobs, seeds, by_job, strict=True):
        for task in tasks:
            for trial in task["trials"]:
                if trial["status"] == "scored":
                    summary = read_json(job / trial["trial"] / "agent/benchmark" / SUMMARY)
                    applied = summary.get("applied_seed") == seed
                    takes[task["task_id"]] = takes.get(task["task_id"], True) and applied
    return takes


def seeds_report(jobs) -> dict:
    """The report over ``jobs``, by ascending seed or tempo, whichever they differ in (``over``),
    each with its own report in ``jobs``."""
    reports = [aggregate(job) for job in jobs]
    over = _over_which(reports)
    pairs = sorted(zip(reports, map(Path, jobs), strict=True), key=lambda pair: pair[0][over])
    reports, jobs = zip(*pairs, strict=True)
    values = [report[over] for report in reports]
    _check_comparable(jobs, values, over)
    k = trials_per_task(jobs[0])
    # The jobs are of one suite, so their tasks are the same, in the same order.
    by_job = [
        report["tasks"] if k > 1 else [task_over_trials([row]) for row in report["tasks"]]
        for report in reports
    ]
    takes = _takes_seed(jobs, values, by_job) if over == "seed" else {}
    tasks = [
        _task(rows, k, takes.get(rows[0]["task_id"]))
        if over == "seed"
        else tempo_task(rows, values)
        for rows in zip(*by_job, strict=True)
    ]

    def group(tasks, groups):
        """The tasks that ``groups``, from each job's report, are of."""
        if over == "seed":
            return _over(tasks, k)
        ran = all(each["success_rate"] is not None for each in groups)
        return tempo_group(tasks, values, k, ran=ran)

    first = reports[0]
    return {
        "schema": f"tide-{over}s-report-v1",
        **{
            field: first[field]
            for field in ("evaluation", "bench", "bench_version", "agent_id", "agent_name")
        },
        "over": over,
        f"{over}s": values,
        "trials_per_task": k,
        "complete": all(report["complete"] for report in reports),
        **group(tasks, reports),
        **({"spread_method": SPREAD_METHOD} if over == "seed" else {}),
        "categories": [
            {
                "category": groups[0]["category"],
                **group([t for t in tasks if t["category"] == groups[0]["category"]], groups),
            }
            for groups in zip(*(report["categories"] for report in reports), strict=True)
        ],
        "tasks": tasks,
        "jobs": [{"job": job.name, **report} for job, report in zip(jobs, reports, strict=True)],
    }


def _task(rows, k: int, takes_seed: bool | None) -> dict:
    """A task from its row of each seed's report."""
    rates = [row["solve_rate"] for row in rows]
    return {
        "task_id": rows[0]["task_id"],
        "category": rows[0]["category"],
        # None while no trial was scored.
        "takes_seed": takes_seed,
        "solved_trials": [row["solved_trials"] for row in rows],
        "solve_rates": rates,
        "solve_rate": fmean(rates) if None not in rates else None,
        **_spreads([rates], k),
        **pooled_progress(rows),
    }


def _over(tasks: list[dict], k: int) -> dict:
    """The tasks of a category or the suite: the solve rate of each seed, their mean and spreads."""
    rates = [task["solve_rates"] for task in tasks]
    by_seed = [None if None in seed else fmean(seed) for seed in zip(*rates, strict=True)]
    ran = None not in by_seed
    return {
        "task_count": len(tasks),
        "success_rates": by_seed,
        "success_rate": fmean(by_seed) if ran else None,
        **_spreads(rates, k),
        "progress": mean_progress(tasks, complete=ran),
    }


def _spreads(rates: list[list], k: int) -> dict:
    """The two spreads of the mean solve rate of some tasks, from each one's rate at each seed;
    None while a trial is missing. The variance of a rate p over k trials is estimated without bias
    by p (1 - p) / (k - 1)."""
    seeds = list(zip(*rates, strict=True))
    if any(None in seed for seed in seeds):
        return {"seed_spread": None, "repeat_spread": None}
    within = [sum(p * (1 - p) for p in seed) / len(seed) ** 2 for seed in seeds]
    return {
        "seed_spread": stdev(fmean(seed) for seed in seeds),
        "repeat_spread": sqrt(fmean(within) / (k - 1)) if k > 1 else None,
    }


def seeds_text(report: dict) -> str:
    """The report for the terminal: the tasks that have a trial, then the categories."""
    k, over = report["trials_per_task"], report["over"]
    tempo = over == "tempo"
    heads = [f"{over} {value:g}" if tempo else f"{over} {value}" for value in report[f"{over}s"]]
    # Where no trial was recorded the jobs' reports say missing_trial, and no trial was scored.
    ran = {
        row["task_id"]
        for job in report["jobs"]
        for row in job["tasks"]
        if any(trial["status"] != "missing" for trial in row.get("trials", [row]))
    }
    shown = [task for task in report["tasks"] if task["task_id"] in ran]
    # * marks a task that did not take the seed.
    names = {t["task_id"]: t["task_id"] + " *" * (t.get("takes_seed") is False) for t in shown}
    cells = [tempo_cells(task) if tempo else _seed_cells(task, k) for task in shown]
    widths = [max(6, *map(len, column)) for column in zip(heads, *cells, strict=True)]

    def columns(cells):
        return "  ".join(f"{cell:>{width}}" for cell, width in zip(cells, widths, strict=True))

    width, last = max(map(len, names.values())), "sustained" if tempo else "progress"
    lines = [f"{'solved':{width}}  {columns(heads)}  {last}"]
    for task, row in zip(shown, cells, strict=True):
        value = sustained_cell(task) if tempo else percent(task["progress"])
        lines.append(f"{names[task['task_id']]:{width}}  {columns(row)}  {value:>{len(last)}}")
    if len(shown) < len(report["tasks"]):
        lines.append(f"Tasks without a trial: {len(report['tasks']) - len(shown)}")
    tail = f"{'Pass@1':>10}  {'over seeds':>10}  {'over repeats':>12}  {'progress':>17}"
    if tempo:
        tail = "measured"
    lines += ["", f"{'category':10}{'tasks':>5}  {columns(heads)}  {tail}"]
    for name, group in (*((g["category"], g) for g in report["categories"]), ("all", report)):
        rates = columns([percent(rate) for rate in group["success_rates"]])
        tail = f"{group['measured_tasks']:>8}" if tempo else _seed_tail(group)
        lines.append(f"{name:10}{group['task_count']:>5}  {rates}  {tail}")
    if tempo:
        return "\n".join([*lines, *TEMPO_NOTES])
    lines.append("Pass@1: the mean over the seeds. Over seeds: the standard deviation of theirs.")
    lines.append(
        "Over repeats: the standard deviation that the luck of a seed's trials alone gives."
        if k > 1
        else "One trial per task and seed: what changes from run to run is part of the spread over "
        "seeds; -k tells them apart."
    )
    lines.append(PROGRESS_NOTE)
    if any(task["takes_seed"] is False for task in shown):
        lines.append("* does not take the job's seed: its seeds are repeats of the same content.")
    return "\n".join(lines)


def _seed_cells(task: dict, k: int) -> list[str]:
    counts = zip(task["solved_trials"], task["solve_rates"], strict=True)
    return ["-" if rate is None else f"{solved}/{k}" for solved, rate in counts]


def _seed_tail(group: dict) -> str:
    return (
        f"{percent(group['success_rate']):>10}  {percent(group['seed_spread']):>10}"
        f"  {percent(group['repeat_spread']):>12}  {progress_cell(group['progress']):>17}"
    )


def seeds_report_main(jobs, output: Path | None, *, official: bool = False) -> int:
    if official:
        raise SystemExit("--official reports one job")
    try:
        report = seeds_report(jobs)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    wrote = write_report(report, output)
    print(seeds_text(report))
    if not report["complete"]:
        over = report["over"]
        incomplete = [job for job in report["jobs"] if not job["complete"]]
        print(
            f"Incomplete evaluation: {over}s {', '.join(str(job[over]) for job in incomplete)} "
            f"miss trials; no headline score{''.join(map(cap_note, report['jobs']))}.{wrote}",
            *(f"{over} {job[over]}: {counted_note(job)}" for job in incomplete),
            sep="\n  ",
            file=sys.stderr,
        )
    return 0 if report["complete"] else 1
