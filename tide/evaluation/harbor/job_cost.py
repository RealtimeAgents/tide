"""A cap on what one job spends, all its trials together (docs/evaluation.md, Cap the cost of a
job): the Harbor job plugin that ``tide run`` attaches when the user gives a cap, and ``tide resume``
always, for the cap the job had.

Harbor 0.25.0 lets a plugin watch a job's trials, not hold one back: a hook that raises, or an
interrupt, cancels the trials that are running too. So the plugin wraps two steps of the job it is
given: the queue's, which starts a trial once a place is free, and the job's, which collects the
results. A trial it holds back leaves nothing in the job's directory, and a resume runs every trial
that is not there.

The cap guards the wallet and is no setting of the experiment. The job's Harbor configuration, which
a resume must repeat, and the trials' requests, which the reports compare, do not name it; RECORD in
the job's directory does.
"""

from __future__ import annotations

import json
import math
from math import isfinite
from pathlib import Path

from harbor.models.job.plugin import BaseJobPlugin
from rich import get_console

from tide.evaluation.records.run_records import SUMMARY, read_json
from tide.evaluation.records.usage import summarize_usage

OPTION = "--max-job-cost-usd"
UNLIMITED = "unlimited"
PLUGIN = "tide.evaluation.harbor.job_cost:JobCostCap"
RECORD = "job_cost.json"


def plugin_arguments(cap) -> list[str]:
    """Harbor's options that attach the plugin, with ``cap`` as the user gave it: US dollars or
    UNLIMITED. None of them when the user gave none."""
    if cap is None:
        return []
    if cap != UNLIMITED:
        try:
            usd = float(cap)
        except (TypeError, ValueError):
            usd = 0
        if not (isfinite(usd) and usd > 0):
            raise SystemExit(f"{OPTION} takes a positive number of US dollars or {UNLIMITED}")
        cap = usd
    return ["--plugin", PLUGIN, "--pk", f"{PLUGIN}.cap={cap}"]


def trial_cost(trial: Path) -> float | None:
    """What the trial's agent reported it spent, over the decisions whose cost it knew; None when it
    played and knew the cost of none, 0 when it never got to: turn-based it made no decision, and
    streaming, where there are none, no frame came to it."""
    cost = summarize_usage(trial, {})["cost_usd"]["known_total"]
    if cost is not None:
        return cost
    summary = read_json(trial / "agent/benchmark" / SUMMARY)
    streaming = summary.get("streaming")
    played = streaming["frames"]["pushed"] if streaming else summary.get("decisions")
    return None if played else 0


class JobCostCap(BaseJobPlugin):
    def __init__(self, cap=None):
        self.given = cap
        self.cap = None

    async def on_job_start(self, job):
        self.path = job.job_dir / RECORD
        record = read_json(self.path)
        if self.given is None and not record:
            return  # the resume of a job that never had a cap
        cap = record["max_job_cost_usd"] if self.given is None else self.given
        self.cap = None if cap == UNLIMITED else cap
        self.spent = 0
        self.not_started = 0
        self.warned = False

        queue = job._trial_queue
        start, retry = queue._execute_trial_with_retries, queue._should_retry_exception
        collect = job._run_trials_with_queue

        async def start_below_cap(trial_config):
            if not self.reached:
                return await start(trial_config)
            self.not_started += 1
            self._write()

        async def collect_started(*args):
            return [result for result in await collect(*args) if result is not None]

        queue._execute_trial_with_retries = start_below_cap
        queue._should_retry_exception = lambda name: not self.reached and retry(name)
        if self.cap is not None:
            # A retry follows at once: Harbor removes the trial and then waits, and by the end of that another may
            # have reached the cap, and nothing would be left of this one.
            queue._calculate_backoff_delay_sec = lambda attempt: 0
        job._run_trials_with_queue = collect_started
        job.on_trial_ended(self._trial_ended)

        if self.cap is not None:
            _say(f"Job cost cap: ${self.cap:g} for all trials together ({OPTION})")
        for trial in job.job_dir.iterdir():
            if trial.is_dir():
                self._add(trial)
        # The total the job recorded also has the trials whose directory is gone since, an attempt
        # that was retried or a trial a resume removed: the larger of the two holds.
        self.spent = max(self.spent, record.get("spent_usd", 0))
        self._write()

    async def on_job_end(self, job_result):
        if self.cap is None:
            return
        _say(f"Job cost: ${self.spent:g}, cap ${self.cap:g}")
        if self.not_started:
            _say(
                f"{self.not_started} trial(s) not started: the job reached its cost cap. To run "
                f"them: uv run tide resume {self.path.parent} {OPTION} AMOUNT",
                style="yellow",
            )

    @property
    def reached(self) -> bool:
        return self.cap is not None and self.spent >= self.cap

    async def _trial_ended(self, event):
        """Harbor's hook at the end of every attempt of a trial, before it removes one it retries
        and before the next trial takes its place."""
        self._add(self.path.parent / event.trial_name)
        self._write()

    def _add(self, trial: Path) -> None:
        cost = trial_cost(trial)
        # Rounded as the usage records are, so that ten times $0.1 is $1.
        self.spent = round(self.spent + (cost or 0), 9)
        if cost is None and self.cap is not None and not self.warned:
            self.warned = True
            _say(
                f"The job cost cap cannot see what this agent spends: {trial.name} was played and "
                "reported no cost. It counts as $0, so the cap may never stop the job.",
                style="yellow",
            )

    def _write(self) -> None:
        record = {
            "max_job_cost_usd": self.cap,
            "spent_usd": self.spent,
            "trials_not_started": self.not_started,
        }
        self.path.write_text(json.dumps(record, indent=2) + "\n")


def before_resume(job: Path, cap: float | str | None) -> bool:
    """Write down what the trials of ``job`` have spent, as Harbor removes those that it plays again before any
    plugin sees them. ``cap``: another one than the job had, as it is typed. Whether the cap that holds leaves
    anything to be played: if not, none may be removed, as no other would come in its place."""
    record = read_json(job / RECORD)
    if cap is None and not record:
        return True
    spent = math.fsum(trial_cost(trial) or 0 for trial in job.iterdir() if trial.is_dir())
    spent = round(max(spent, record.get("spent_usd", 0)), 9)
    kept = {"max_job_cost_usd": None, "trials_not_started": 0} | record | {"spent_usd": spent}
    (job / RECORD).write_text(json.dumps(kept, indent=2) + "\n")
    holds = record.get("max_job_cost_usd") if cap is None else cap
    return holds in (None, UNLIMITED) or spent < float(holds)


def _say(message: str, **style) -> None:
    # The console Harbor draws its progress on, which puts a line above it.
    get_console().print(message, markup=False, highlight=False, soft_wrap=True, **style)


def cap_reached(job) -> dict:
    """What the report of a job says of its cap: nothing unless it kept trials from starting."""
    record = read_json(Path(job) / RECORD)
    return {"job_cost_cap": record} if record.get("trials_not_started") else {}


def cap_note(report: dict) -> str:
    """Why ``report`` misses trials, to end its message with; empty when the cap is not why."""
    cap = report.get("job_cost_cap")
    if cap is None:
        return ""
    return (
        f"; {cap['trials_not_started']} trial(s) not started: the job reached its cost cap "
        f"of ${cap['max_job_cost_usd']:g} (resume it with a higher {OPTION})"
    )
