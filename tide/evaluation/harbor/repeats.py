"""What the report of a job that ran each task k times (``tide run -k``) adds to the report of a
job with one trial per task (report.py): each task with its trials, and over the
tasks of a category and of the suite how many were solved in every trial and how sure the mean of
their solve rates is. A task's progress is the mean over its trials that have one."""

from __future__ import annotations

import json
from math import sqrt
from pathlib import Path
from statistics import stdev

from tide.evaluation.harbor.progress import (
    MACHINE_NOTE,
    PROGRESS_NOTE,
    counted_cell,
    ended_cell,
    machine_cell,
    made_by_cells,
    mean_progress,
    percent,
    pooled_progress,
    progress_cell,
    table,
)
from tide.sandbox.watch import worst
from tide.tasks.folder import MADE_BY

SPREAD_METHOD = (
    "standard error of the mean over tasks: the sample standard deviation of the tasks' solve "
    "rates / sqrt(number of tasks)"
)


def trials_per_task(job) -> int:
    """The job's ``-k``. Harbor leaves settings at their default, 1 here, out of the config.json
    it records."""
    config = Path(job) / "config.json"
    return json.loads(config.read_text()).get("n_attempts", 1) if config.is_file() else 1


def repeated_report(report: dict, k: int) -> dict:
    """``report``, whose ``tasks`` has a row per trial, in the form for k trials per task."""
    trials: dict[str, list[dict]] = {}
    for row in report.pop("tasks"):
        trials.setdefault(row["task_id"], []).append(row)
    tasks = [task_over_trials(rows) for rows in trials.values()]
    for group in report["categories"]:
        group.update(_over([task for task in tasks if task["category"] == group["category"]]))
    report.update(trials_per_task=k, **_over(tasks), spread_method=SPREAD_METHOD, tasks=tasks)
    return report


def task_over_trials(rows: list[dict]) -> dict:
    """A task's row from those of its trials. It has a solve rate once all of them count."""
    solved = sum(row["solved"] is True for row in rows)
    of_trial = "trial", "status", "solved", "outcome", "ended", "error_reason", "progress"
    ran = all(row["solved"] is not None for row in rows)
    return {
        "task_id": rows[0]["task_id"],
        **{name: next(filter(None, (row[name] for row in rows)), None) for name in MADE_BY},
        **({"category": rows[0]["category"]} if "category" in rows[0] else {}),
        "solved_trials": solved,
        "solve_rate": solved / len(rows) if ran else None,
        "solved_every_trial": solved == len(rows) if ran else None,
        **pooled_progress(rows),
        # A missing trial has no directory, whose name the others have.
        "trials": [
            {name: row[name] for name in (*of_trial, *(["machine"] if "machine" in row else []))}
            for row in rows
        ],
    }


def _over(tasks: list[dict]) -> dict:
    """The tasks' share solved in every trial, and the spread of their mean solve rate, which is
    the report's ``success_rate``; None while one of them misses a trial, and for the spread of a
    single task."""
    rates = [task["solve_rate"] for task in tasks]
    ran = None not in rates
    return {
        "task_count": len(tasks),
        "solved_every_trial_rate": sum(task["solved_every_trial"] for task in tasks) / len(tasks)
        if ran
        else None,
        "success_rate_spread": stdev(rates) / sqrt(len(rates)) if ran and len(rates) > 1 else None,
        "progress": mean_progress(tasks, complete=ran),
    }


def repeats_text(report: dict) -> str:
    """The report for the terminal: the tasks that have a trial, then the categories."""
    k = report["trials_per_task"]
    ran = [task for task in report["tasks"] if any(t["trial"] for t in task["trials"])]
    machines = [worst(trial.get("machine", {}) for trial in task["trials"]) for task in ran]
    seen = ["machine"] if any(machines) else []
    rows = [["task", "version", "by", "solved", "progress", *seen, "trials"]]
    for task, machine in zip(ran, machines, strict=True):
        ends = "; ".join(ended_cell(trial) or "-" for trial in task["trials"])
        solved = f"{task['solved_trials']}/{k}"
        rows.append(
            [
                task["task_id"],
                *made_by_cells(task),
                solved,
                percent(task["progress"]),
                *(machine_cell(machine) for _ in seen),
                ends,
            ]
        )
    lines = [table(rows, left=3)]
    if len(ran) < len(report["tasks"]):
        lines.append(f"Tasks without a trial: {len(report['tasks']) - len(ran)}")
    heads = f"{'Pass@1':>17}  {f'Pass^{k}':>21}  {'progress':>17}"
    lines += ["", f"{'category':10}{'counted':>7}  {heads}"]
    for name, group in (*((g["category"], g) for g in report["categories"]), ("all", report)):
        rate = percent(group["success_rate"])
        if group["success_rate_spread"] is not None:
            rate += f" ± {percent(group['success_rate_spread'])}"
        every = percent(group["solved_every_trial_rate"])
        progress = progress_cell(group["progress"])
        counted = counted_cell(group)
        lines.append(f"{name:10}{counted:>7}  {rate:>17}  {every:>21}  {progress:>17}")
    lines.append(
        "Pass@1: the mean over tasks ± its standard error over tasks. "
        f"Pass^{k}: the share passed in all {k} trials."
    )
    lines += [PROGRESS_NOTE, *(MACHINE_NOTE for _ in seen)]
    return "\n".join(lines)
