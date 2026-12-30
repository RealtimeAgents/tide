"""How far the agent got on each task (tasks/progress.py), in a job's report beside Pass@1
and never in place of it; for a task folder it is the reward too (direct/records.py). And that report
for the terminal, with how each trial ended."""

from __future__ import annotations

from statistics import fmean

from tide.evaluation.harbor.verdict import Verdict

NOT_GIVEN = "the task gives no progress"


def trial_progress(verdict: Verdict) -> dict:
    """The ``progress`` of a trial, or None and why in ``progress_missing``. A trial of ``tide run``
    that ended in an error has none: how far the agent would have got is not known."""
    missing = None if verdict.progress is not None else verdict.reason or NOT_GIVEN
    return {"progress": verdict.progress, "progress_missing": missing}


def given_progress(rows: list[dict]) -> float | None:
    """The mean progress of the rows that have one."""
    given = [row["progress"] for row in rows if row["progress"] is not None]
    return fmean(given) if given else None


def pooled_progress(rows: list[dict]) -> dict:
    """A task's progress over the rows of its trials, or of its seeds: the mean of those that have
    one; without any, None and the first one's reason."""
    progress = given_progress(rows)
    missing = rows[0]["progress_missing"] if progress is None else None
    return {"progress": progress, "progress_missing": missing}


def mean_progress(tasks: list[dict], *, complete: bool = True) -> dict:
    """Over a category or the suite: the mean progress of the tasks that have one, how many they
    are, and of how many. As the success rate, no mean until every task has its trials."""
    return {
        "mean": given_progress(tasks) if complete else None,
        "tasks": sum(task["progress"] is not None for task in tasks),
        "of_tasks": len(tasks),
    }


def percent(value) -> str:
    return "-" if value is None else f"{value:.1%}"


def made_by_cells(task: dict) -> list[str]:
    """The version of a task and who made it, each empty when its task.toml does not say so."""
    authors = ", ".join(author["name"] for author in task["task_authors"] or ())
    return [task["task_version"] or "", authors]


def ended_cell(trial: dict) -> str:
    """How a trial ended, or, of one that does not count, how it stands. Empty when it is not known."""
    if trial["solved"] is None:
        return trial["status"].replace("_", " ")
    return " ".join((trial["ended"] or "").split())


def machine_cell(machine: dict) -> str:
    """How the machine of a trial fared (sandbox/watch.py worst); a dash for what nobody saw."""
    units = {"full_s": "s", "least_memory_gb": "GB", "longest_stop_s": "s"}
    return ", ".join(
        f"{machine[name]:g} {unit}" if name in machine else "-" for name, unit in units.items()
    )


MACHINE_NOTE = (
    "Machine: for how long all its processors were taken, the least memory it had left, and the longest time it stood "
    "still."
)


def counted_cell(over: dict) -> str:
    """How many of the trials count."""
    return f"{over['scored']}/{over['expected']}"


def progress_cell(over: dict) -> str:
    return f"{percent(over['mean'])} ({over['tasks']} of {over['of_tasks']})"


PROGRESS_NOTE = (
    "Progress: how far the agent got, the mean over the tasks that give it (how many, of all)."
)


def table(rows: list[list[str]], *, left: int) -> str:
    """``rows`` of cells, the heads first, as text. The first ``left`` columns begin at the left and the others end
    at the right, but for the last, whose letters may be wider than one column."""
    widths = [max(map(len, column)) for column in zip(*rows, strict=True)][:-1]
    lines = []
    for *cells, last in rows:
        padded = [
            cell.ljust(width) if column < left else cell.rjust(width)
            for column, (cell, width) in enumerate(zip(cells, widths, strict=True))
        ]
        lines.append("  ".join([*padded, last]).rstrip())
    return "\n".join(lines)


def progress_text(report: dict) -> str:
    """The report of a job with one trial per task for the terminal: the tasks with a trial, which
    an official report leaves out, then the categories."""
    ran = [task for task in report.get("tasks", ()) if task["status"] != "missing"]
    # A task folder earns its progress, and a task of an installed bench all or nothing.
    earns_all_or_nothing = "bench" in report
    scored = ["score", "progress"] if earns_all_or_nothing else ["score"]
    seen = ["machine"] if any(task.get("machine") for task in ran) else []
    rows = [["task", "version", "by", *scored, *seen, "ended"]]
    for task in ran:
        scores = [percent(task["progress"])]
        if earns_all_or_nothing:
            scores.insert(0, "-" if task["solved"] is None else f"{task['solved']:.0%}")
        ended = ended_cell(task)
        if task["solved"] is None:
            ended += f": {task['error_reason']}"
        machine = [machine_cell(task.get("machine", {})) for _ in seen]
        rows.append([task["task_id"], *made_by_cells(task), *scores, *machine, ended])
    lines = [table(rows, left=3), ""] if ran else []
    lines += [f"{'category':10}{'counted':>7}  {'Pass@1':>10}  {'progress':>17}"]
    for name, group in (*((g["category"], g) for g in report["categories"]), ("all", report)):
        rate, progress = percent(group["success_rate"]), progress_cell(group["progress"])
        lines.append(f"{name:10}{counted_cell(group):>7}  {rate:>10}  {progress:>17}")
    lines += [PROGRESS_NOTE, *(MACHINE_NOTE for _ in seen)]
    return "\n".join(lines)
