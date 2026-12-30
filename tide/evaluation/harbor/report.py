"""The report of one job (``tide report``): every trial judged (verdict.py) and counted against what
the job was to run, the suite's tasks or, for task folders, the job's own. A job that misses a
trial has no headline score."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

from tide.evaluation.harbor.job_cost import cap_note, cap_reached
from tide.evaluation.harbor.progress import mean_progress, progress_text, trial_progress
from tide.evaluation.harbor.repeats import repeated_report, repeats_text, trials_per_task
from tide.evaluation.harbor.verdict import (
    MISSING,
    NOT_COUNTED,
    OTHER_TIDE,
    REPORT,
    Verdict,
    check_no_copies,
    check_outside,
    check_same_tasks,
    harbor_result,
    judge,
    language_asked,
    plays_folders,
    trial_dirs,
)
from tide.evaluation.records.reporting import OUTCOMES, grade_totals
from tide.evaluation.records.run_records import read_json
from tide.evaluation.records.usage import usage_totals
from tide.evaluation.run_options import shown
from tide.tasks.folder import MADE_BY


def official_suite(identity, bench_tasks):
    """Accept only a suite a registered leaderboard's maintainers run themselves, its private
    suite (evaluation/leaderboard.py), released, whose content and membership match this checkout,
    run on a released harness."""
    from tide.evaluation.config import HARNESS_UNRELEASED
    from tide.evaluation.leaderboard import private_leaderboard
    from tide.tasks.suites import read_suite, suite_of

    selector = f"{suite_of(identity['bench'])}@{identity.get('bench_version')}"
    if private_leaderboard(suite_of(identity["bench"])) is None:
        raise ValueError(
            f"Official evaluation requires a leaderboard's private suite, not {selector}"
        )
    try:
        manifest = read_suite(selector)
    except ValueError as exc:
        raise ValueError(f"Official evaluation requires a released suite: {exc}") from exc
    if manifest.suite_hash != identity["bench_hash"] or bench_tasks != manifest.tasks:
        raise ValueError(f"Official evaluation requires the entire released {selector} suite")
    harness = identity["harness_version"]
    if harness.endswith(HARNESS_UNRELEASED):
        raise ValueError(
            f"Official evaluation requires a released harness, not harness@{harness}, whose "
            "framework sources or runtime dependencies differ from the release "
            "tide/harness_release.toml locks"
        )


def aggregate(job, *, official=False):
    """Score a job against the suite membership and identity recorded by its trials. A job that ran
    each task k times (``tide run -k``) counts trials where one with a trial per task counts tasks,
    and its report has what harbor/repeats.py adds."""
    job = Path(job)
    trials = {directory: judge(directory) for directory in trial_dirs(job)}
    if plays_folders(job):
        if official:
            raise ValueError("Official evaluation takes no job of task folders")
        return _folders_report(job, trials)
    requests = [verdict.request for verdict in trials.values() if verdict.request]
    if not requests:
        if any(verdict.reason == OTHER_TIDE for verdict in trials.values()):
            raise ValueError(f"The job was {OTHER_TIDE}")
        # What tide human writes is no job: its run directory's report says who played.
        episode = read_json(job / "report.json")
        if any("played_by" in group for group in episode.get("groups", ())):
            raise ValueError(
                "A person played this run (tide human): it belongs in no report of an agent's runs"
            )
        raise ValueError(
            "The job has no recorded trials"
            + "".join(f"\n  {_named(d.name, v.state, v.reason)}" for d, v in trials.items())
        )
    identities = {
        json.dumps(
            [
                {k: v for k, v in r["task"].items() if k not in ("task_id", "public_category")},
                r["bench_tasks"],
            ],
            sort_keys=True,
        )
        for r in requests
    }
    if len(identities) != 1:
        raise ValueError("The job mixes benchmark versions, suites or runtime settings")
    identity, categories = json.loads(next(iter(identities)))
    repeats = trials_per_task(job)
    if official and repeats > 1:
        raise ValueError(f"Official evaluation takes one trial per task, not {repeats} (-k)")
    if official:
        official_suite(identity, categories)
    rows, strays = _rows(trials, categories, repeats)
    systems = {
        # The agent is its card's content (agent_id, configuration_sha256): the card's file and the
        # launch command name this machine's paths, which runs of one agent need not share. ``played`` is of
        # the one task: its fingerprint, and the bench that is held against the others above.
        json.dumps(
            {
                k: v
                for k, v in request.items()
                if k
                not in ("task", "bench_tasks", "agent_card", "agent_command", "played", *MADE_BY)
            },
            sort_keys=True,
        )
        for request in requests
    }
    verified = [
        read_json(directory / REPORT)
        for directory, verdict in trials.items()
        if verdict.outcome not in (None, "error")
    ]
    configuration_hashes = {report["integration"]["configuration_sha256"] for report in verified}
    if len(systems) > 1 or len(configuration_hashes) > 1:
        raise ValueError("Cannot aggregate different agents or configurations")
    system = json.loads(next(iter(systems)))
    episodes = [report["groups"][0] for report in verified]
    totals = _totals(rows, strays)
    job_report = {
        "schema": "tide-report-v1",
        "evaluation": "maintainer_private" if official else "self_reported",
        "bench": identity["bench"],
        "bench_version": identity["bench_version"],
        "bench_hash": identity["bench_hash"],
        "harness_version": identity["harness_version"],
        "harness_hash": identity["harness_hash"],
        # The whole record, and each option that is on under its own name.
        "options": identity["options"],
        **shown(identity["options"]),
        "agent_id": system.get("agent_id"),
        "agent_name": system.get("agent_name"),
        # The card itself.
        "agent_card": system.get("card"),
        "mode": "default",
        "integration_hash": hashlib.sha256(next(iter(systems)).encode()).hexdigest(),
        "system_configuration_sha256": next(iter(configuration_hashes), None),
        "runtime_config_hashes": sorted({group["runtime_config_hash"] for group in episodes}),
        **totals,
        **cap_reached(job),
        "categories": [
            _category(category, [row for row in rows if row["category"] == category])
            for category in sorted(set(categories.values()))
        ],
        # What the agent said it used, over every trial of the job, an errored one too.
        "usage": usage_totals([v.usage for v in trials.values() if v.usage]),
        **grade_totals([group["tasks"][0] for group in episodes]),
        "tasks": rows,
    }  # fmt: skip
    if official:
        # Private task identities and raw artifacts stay with the maintainers.
        del job_report["tasks"], job_report["diagnostics"]
    return job_report if repeats == 1 else repeated_report(job_report, repeats)


def _folders_report(job: Path, trials: dict[Path, Verdict]) -> dict:
    """The report of a job over task folders, whose tasks are those of its command. For an agent that
    connects it adds the run options and what the agent said it used."""
    played = []
    for directory, verdict in trials.items():
        if verdict.request:
            played.append(_connected(verdict.request))
        elif metadata := (harbor_result(directory).get("agent_result") or {}).get("metadata"):
            played.append(metadata)
    if len({json.dumps([m["agent_id"], m.get("input"), m.get("options")]) for m in played}) > 1:
        raise ValueError("The job mixes agents, their versions, models, options or ways of input")
    planned = [trial["task"]["name"] for trial in read_json(job / "lock.json")["trials"]]
    repeats = trials_per_task(job)
    rows, strays = _rows(trials, dict.fromkeys(planned), repeats)
    player = played[0] if played else {}
    options, config = player.get("options") or {}, read_json(job / "config.json")
    used = [verdict.usage for verdict in trials.values() if verdict.usage]
    report = {
        "schema": "tide-folders-report-v1",
        **{k: player.get(k) for k in ("agent_id", "agent_name", "agent_card", "input")},
        **{k: player[k] for k in ("played_by", *_OF_TIDE_RUN) if k in player},
        "language": language_asked(config) or options.get("language"),
        **_totals(rows, strays),
        **({"usage": usage_totals(used)} if used else {}),
        **cap_reached(job),
        "categories": [],
        "tasks": rows,
    }
    return report if repeats == 1 else repeated_report(report, repeats)


# What the report of a job of ``tide run`` over task folders has of the run, beside a product's.
_OF_TIDE_RUN = ("options", "harness_version", "harness_hash")


def _connected(request: dict) -> dict:
    """Who played, as a product's trial says it, from the ``request`` of an agent that connects. Its time limit is
    the task's, and no option of the run."""
    task = request["task"]
    options = {k: v for k, v in task["options"].items() if k != "duration_minutes"}
    return {
        "agent_id": request["agent_id"],
        "agent_name": request["agent_name"],
        "agent_card": request["card"],
        **{k: task[k] for k in _OF_TIDE_RUN},
        "options": options,
    }


def _rows(trials: dict[Path, Verdict], categories: dict, repeats: int) -> tuple[list, list]:
    """A row for each trial the job was to run, ``repeats`` for each task of ``categories``, in the
    tasks' order; and beside them the trials, by name, that do not count and are none of those, as
    one of a task that the suite does not have. Trials that count take the rows first."""
    given = {task: [] for task in categories}
    strays = []
    for directory, verdict in sorted(trials.items(), key=lambda trial: trial[1].solved is None):
        if verdict.task in given and len(given[verdict.task]) < repeats:
            given[verdict.task].append((directory.name, verdict))
        elif verdict.solved is None:
            strays.append((directory.name, verdict))
        else:
            raise ValueError(
                "Unexpected or repeated task; a job takes one agent and "
                f"{'one trial' if repeats == 1 else f'{repeats} trials'} per task"
            )
    rows = [
        _row(task, category, *trial)
        for task, category in categories.items()
        for trial in given[task] + [(None, MISSING)] * (repeats - len(given[task]))
    ]
    return rows, strays


def _row(task: str, category: str | None, trial: str | None, verdict: Verdict) -> dict:
    counts = verdict.solved is not None
    status = "error" if verdict.outcome == "error" else "scored" if counts else verdict.state
    return {
        "task_id": task,
        **{name: verdict.made_by.get(name) for name in MADE_BY},
        **({} if category is None else {"category": category}),
        "trial": trial,
        "status": status,
        "solved": verdict.solved,
        "outcome": verdict.outcome,
        "ended": verdict.ended,
        "error_reason": verdict.reason,
        **({"broke": True} if verdict.broke else {}),
        **({"machine": verdict.machine} if verdict.machine else {}),
        **trial_progress(verdict),
    }


def _named(trial: str, state: str, reason: str) -> str:
    return f"{trial}: {state.replace('_', ' ')}: {reason}"


def _totals(rows: list[dict], strays: list[tuple[str, Verdict]]) -> dict:
    """What the rows add up to. An errored trial counts, as an unsolved one; the score needs every
    trial to count."""
    scored = sum(row["solved"] is not None for row in rows)
    left = [
        (row["trial"], row["status"], row["error_reason"]) for row in rows if row["solved"] is None
    ] + [(trial, verdict.state, verdict.reason) for trial, verdict in strays]
    states = Counter(state for _, state, _ in left)
    broke = [f"{row['trial']}: {row['error_reason']}" for row in rows if row.get("broke")]
    complete = not left
    return {
        "complete": complete,
        "expected": len(rows),
        "scored": scored,
        "outcomes": _outcomes(rows),
        "not_counted": {state: states[state] for state in NOT_COUNTED},
        "success_rate": sum(row["solved"] for row in rows) / len(rows) if complete else None,
        "progress": mean_progress(rows, complete=complete),
        **({"broke": broke} if broke else {}),
        # Each trial there is that does not count, and why.
        "diagnostics": [_named(*trial) for trial in left if trial[1] != "missing"],
    }


def _outcomes(rows: list[dict]) -> dict:
    return {name: sum(row["outcome"] == name for row in rows) for name in OUTCOMES}


def _category(category: str, rows: list[dict]) -> dict:
    counted = [row for row in rows if row["solved"] is not None]
    passed, complete = sum(row["solved"] for row in counted), len(counted) == len(rows)
    return {
        "category": category,
        "expected": len(rows),
        "scored": len(counted),
        "outcomes": _outcomes(rows),
        "passed": passed,
        "success_rate": passed / len(rows) if complete else None,
        "progress": mean_progress(rows, complete=complete),
    }


# Above the trials that did.
BROKE = "These broke through no fault of who played. They count as 0 until `tide resume JOB` plays them again:"


def harbor_report_main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--job", type=Path, required=True, action="append",
        help="repeated: jobs that differ in their task seed, or tempo, only (harbor/seeds.py), or jobs "
        "of task folders (harbor/products.py)",
    )  # fmt: skip
    parser.add_argument("--output", type=Path)
    parser.add_argument("--official", action="store_true", help="Maintainer-only private report")
    args = parser.parse_args(argv)
    if args.output is not None and args.output.parent.resolve() not in map(Path.resolve, args.job):
        try:
            check_outside(args.output.parent, args.job)
        except ValueError as exc:
            raise SystemExit(str(exc)) from None
    if len(args.job) > 1:
        from tide.evaluation.harbor.products import products_report_main
        from tide.evaluation.harbor.seeds import runs_of_one, seeds_report_main

        try:
            check_no_copies(args.job)
            check_same_tasks(args.job)
        except ValueError as exc:
            raise SystemExit(str(exc)) from None
        if not args.official and any(map(plays_folders, args.job)):
            return products_report_main(args.job, args.output)
        if not args.official and runs_of_one(args.job):
            return _runs_report_main(args.job, args.output)
        return seeds_report_main(args.job, args.output, official=args.official)
    try:
        report = aggregate(args.job[0], official=args.official)
    except ValueError as exc:
        raise SystemExit(f"{args.job[0]}: {exc}") from exc
    wrote = write_report(report, args.output)
    repeated = "trials_per_task" in report
    print(repeats_text(report) if repeated else progress_text(report))
    if report.get("broke"):
        print("", BROKE, sep="\n", end="")
        print("", *report["broke"], sep="\n  ")
    if not report["complete"]:
        print(
            f"Incomplete evaluation: {counted_note(report)}; no headline score{cap_note(report)}.{wrote}",
            *report.get("diagnostics", ()),
            sep="\n  ",
            file=sys.stderr,
        )
    return 0 if report["complete"] else 1


def _runs_report_main(jobs: list[Path], output: Path | None) -> int:
    """Over jobs that differ in nothing: more runs of the same, which the scores add up (scores.py show)."""
    reports = [{"job": job.name, **aggregate(job)} for job in jobs]
    complete = all(report["complete"] for report in reports)
    wrote = write_report(
        {"schema": "tide-runs-report-v1", "complete": complete, "jobs": reports}, output
    )
    print(f"{len(jobs)} jobs of one agent on one setup: the scores below add their runs up.{wrote}")
    for report in reports:
        if not report["complete"]:
            print(
                f"Incomplete: {report['job']}, {counted_note(report)}{cap_note(report)}",
                file=sys.stderr,
            )
    return 0 if complete else 1


def write_report(report: dict, output: Path | None) -> str:
    """Write the report to the file ``output``, if there is one; what to say of that."""
    if output is None:
        return ""
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2) + "\n")
    return f" Wrote {output}"


def counted_note(report: dict) -> str:
    """How many of a job's trials count, and how the others stand."""
    things = "trials" if "trials_per_task" in report else "tasks"
    others = [f"{n} {state.replace('_', ' ')}" for state, n in report["not_counted"].items() if n]
    return f"{report['scored']}/{report['expected']} {things} counted ({', '.join(others)})"
