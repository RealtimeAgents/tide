"""How fast a world an agent keeps up with: what the report over several jobs (seeds.py) says when
they differ in their world tempo (``tide run --tempo T``). A task's sustained tempo is the
highest at which the agent solved it in every trial, having solved it in every trial at each lower
tempo of the jobs too.

A trial that ended in ``tempo_not_sustained`` measured the machine, which could not run the world
that fast (sandbox/tempo.py), and not the agent: it is left out here, though the job's own report
counts it as unsolved, as it does every error."""

from __future__ import annotations

from statistics import fmean

NOT_SUSTAINED = "tempo_not_sustained"


def tempo_task(rows: list[dict], tempos: list[float]) -> dict:
    """A task from its row (repeats.py task_over_trials) at each of the ascending ``tempos``."""
    measured = [
        [
            trial["solved"]
            for trial in row["trials"]
            if trial["solved"] is not None and trial["error_reason"] != NOT_SUSTAINED
        ]
        for row in rows
    ]
    # The climb ends at the first tempo with a failed trial. One that a trial did not measure, and
    # at which none failed, is ``undecided``: ``sustained`` stays below it, as a solve at a higher
    # tempo does not make up for it, and may really be higher.
    sustained = undecided = None
    for tempo, row, solved in zip(tempos, rows, measured, strict=True):
        if not all(solved):
            break
        if len(solved) < len(row["trials"]):
            undecided = undecided or tempo
        elif undecided is None:
            sustained = tempo
    return {
        "task_id": rows[0]["task_id"],
        "category": rows[0]["category"],
        "solved_trials": [sum(solved) for solved in measured],
        "measured_trials": [len(solved) for solved in measured],
        "solve_rates": [fmean(solved) if solved else None for solved in measured],
        "sustained_tempo": sustained,
        "undecided_tempo": undecided,
    }


def tempo_group(tasks: list[dict], tempos: list[float], k: int, *, ran: bool) -> dict:
    """The tasks of a category or the suite: the solve rate at each tempo, over the tasks whose
    every trial measured the agent at every tempo, so that all the rates are of the same tasks.
    None unless all the trials ``ran``."""
    measured = [task["solve_rates"] for task in tasks if set(task["measured_trials"]) == {k}]
    return {
        "task_count": len(tasks),
        "measured_tasks": len(measured),
        "success_rates": [fmean(rates) for rates in zip(*measured, strict=True)]
        if ran and measured
        else [None] * len(tempos),
    }


def tempo_cells(task: dict) -> list[str]:
    counts = zip(task["solved_trials"], task["measured_trials"], strict=True)
    return [f"{solved}/{trials}" if trials else "not measured" for solved, trials in counts]


def sustained_cell(task: dict) -> str:
    sustained, undecided = task["sustained_tempo"], task["undecided_tempo"]
    if sustained is None:
        return "none" if undecided is None else "unknown"
    return f"{sustained:g}" if undecided is None else f">= {sustained:g}"


TEMPO_NOTES = [
    "Sustained: the highest tempo solved in every trial, as was every lower tempo.",
    f"Not measured: no trial, or the machine did not keep the tempo ({NOT_SUSTAINED}).",
    "Pass@1 of a category: over the tasks measured at every tempo (how many: measured).",
]
