"""One report over jobs of the same task folders (``tide report A B``): the products
side by side, how far each got in each task and which of its sentences it did. An agent that connects and a
person (``tide human``) have a row too. Each job is
aggregated on its own (report.py); the trials of two jobs of one product are added up. ``tide view``
shows the same tables on its page that compares jobs.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path
from statistics import fmean, median

from tide.evaluation.harbor.progress import (
    counted_cell,
    given_progress,
    machine_cell,
    mean_progress,
    percent,
    table,
)
from tide.evaluation.harbor.report import BROKE, aggregate, write_report
from tide.evaluation.harbor.verdict import (
    ends_of,
    harbor_result,
    kept_evaluation,
    plays_folders,
    shared_network,
    task_of,
    trial_dirs,
)
from tide.evaluation.records.run_records import read_json
from tide.evaluation.run_options import RunOptions, shown
from tide.sandbox.places import ELSEWHERE, HERE, PLACES
from tide.sandbox.watch import worst
from tide.tasks.conversation import on_record

PRESSED = "of the system's mouse and keyboard, the median trial; what goes straight into Chrome is not seen"


def products_report(jobs) -> dict:
    """The report over ``jobs``. In ``tasks`` each list has one entry a product, in the order of
    ``products``: as the jobs were given, but those that were spoken to after the others, and people
    last; and in each of these groups by the language they were told."""
    # One that is given twice counts once.
    jobs = list(dict.fromkeys(Path(job).resolve() for job in jobs))
    if others := [job.name for job in jobs if not plays_folders(job)]:
        raise ValueError(
            f"Not a job of task folders, and not comparable with one: {', '.join(others)}"
        )
    tasks = _tasks(jobs)
    _check_voices(jobs)
    _check_users(jobs)
    reports = [{"job": job.name, **aggregate(job)} for job in jobs]
    played = by_setup(jobs, reports)
    products = sorted((_product(own, tasks) for own in played), key=_group)
    trials = [product.pop("trials") for product in products]
    return {
        "schema": "tide-products-report-v1",
        "complete": all(report["complete"] for report in reports),
        "products": products,
        "tasks": [_task(task, [own[task] for own in trials]) for task in tasks],
        "jobs": reports,
    }


def by_setup(jobs: list[Path], reports: list[dict]) -> list[list[tuple[Path, dict, dict]]]:
    """The ``jobs``, each with its configuration and its report, by who played and how: those of one entry are
    the same agent on the same setup, and are added up."""
    played: dict[tuple, list[tuple[Path, dict, dict]]] = {}
    for job, report in zip(jobs, reports, strict=True):
        config = read_json(job / "config.json")
        agent = config["agents"][0]
        # A trial records the product at its end, so a job in which none got to the first sentence
        # does not say which version it was: it has a row of its own.
        how = agent["kwargs"].get("input") or json.dumps(shown(report.get("options") or {}))
        # The card says nothing of the system, on which a product may be another program, nor of what it
        # could reach there.
        system = agent["kwargs"].get("system"), _machine(config), shared_network(config)
        user = agent["kwargs"].get("user")
        who = report["agent_id"] or job, how, system, report["language"], user
        played.setdefault(who, []).append((job, config, report))
    return list(played.values())


def _machine(config: dict) -> str:
    """The kind of machine that a job of task folders ran its connected agent on (sandbox/places.py)."""
    where = (config.get("environment") or {}).get("kwargs") or {}
    return where.get("machine", HERE).partition(":")[0]


def _tasks(jobs: list[Path]) -> list[str]:
    """The tasks of all the jobs. One that two jobs share must be the same in both: Harbor notes the
    hash of the task's folder, with its sentences, their limits, the desktop and the grade."""
    first: dict[str, tuple[str, str]] = {}
    for job in jobs:
        for trial in read_json(job / "lock.json")["trials"]:
            name, digest = trial["task"]["name"], trial["task"]["digest"]
            known, other = first.setdefault(name, (digest, job.name))
            if known != digest:
                raise ValueError(
                    f"The task {name} was changed between {other} and {job.name} (its sentences, "
                    "limits, desktop or grade): run it again where it is the old one"
                )
    return list(first)


def _check_voices(jobs: list[Path]) -> None:
    """ValueError when a task was said to two products by different voices, or in sounds that were made
    anew in between: they did not hear the same. Harbor's hash of a task leaves its sounds out."""
    first: dict[tuple, tuple[dict | None, str]] = {}
    for job in jobs:
        for trial in trial_dirs(job):
            result = harbor_result(trial)
            played = (result.get("agent_result") or {}).get("metadata") or {}
            if played.get("input") != "speech":
                continue
            task, voice = task_of(result["config"], result["task_name"]), played.get("voice")
            known, other = first.setdefault((task, played.get("language")), (voice, job.name))
            if known != voice:
                was, now = (
                    one["name"] if one else "a voice that was not noted" for one in (known, voice)
                )
                how = f"by {was} in {other} and by {now} in {job.name}"
                if was == now:
                    how = f"by {was} in {other}, and its sounds were made anew before {job.name}"
                raise ValueError(
                    f"The task {task} was said {how}: run it again where it is the old one"
                )


def _check_users(jobs: list[Path]) -> None:
    """ValueError when what a task's products asked was answered by different simulated users
    (tasks/user.py), but for those that --simulated-user chose: a job of these has a row of its own."""
    first: dict[tuple, tuple[dict, str]] = {}
    for job in jobs:
        chosen = read_json(job / "config.json")["agents"][0]["kwargs"].get("user")
        for trial in trial_dirs(job):
            result = harbor_result(trial)
            user = ((result.get("agent_result") or {}).get("metadata") or {}).get("user")
            if user is None:
                continue
            task = task_of(result["config"], result["task_name"])
            known, other = first.setdefault((task, chosen), (user, job.name))
            if known != user:
                raise ValueError(
                    f"In the task {task} another simulated user answered in {job.name} "
                    f"({_described(user)}) than in {other} ({_described(known)}): run it again where it "
                    "is the wrong one"
                )


def _described(user: dict) -> str:
    return ", ".join(f"{name}={value}" for name, value in user.items())


def _product(own: list[tuple[Path, dict, dict]], tasks: list[str]) -> dict:
    """The row of a product, or of a person, from its jobs; and under ``trials`` its trials that
    count, by task, each with its evaluation."""
    _, config, report = own[0]
    agent = config["agents"][0]
    options = agent["kwargs"]
    product = options.get("product")
    if product:
        kind = {"input": options.get("input")}
        if options.get("system") in ELSEWHERE:  # and not on a Mac
            kind["system"] = options["system"]
        if shared_network(config):
            kind["shared_network"] = True
        if options.get("user"):  # and not the user each task has
            kind["user"] = options["user"]
    else:
        # None of an agent's trials may have got as far as to say what it was asked.
        person = agent.get("import_path", "").endswith(":DirectHuman")
        given = {name: options[name] for name in RunOptions.model_fields if name in options}
        asked = report.get("options") or RunOptions(**given).record()
        kind = {"played_by": "human"} if person else {"options": asked}
        if (machine := _machine(config)) != HERE:
            kind["machine"] = machine
    called = Path(product).name if product else agent.get("name") or "human"
    card = report["agent_card"] or {"name": called, "version": None}
    trials: dict[str, list[dict]] = {task: [] for task in tasks}
    counted = []
    for job, _, report in own:
        for row in report["tasks"]:
            for trial in row.get("trials", [row]):
                if trial["solved"] is not None:
                    verdict = kept_evaluation(job / trial["trial"])
                    # Without an evaluation the product failed before the first sentence.
                    # One from before the words of a step (conversation.py RESULTS) is read as well.
                    evaluation = verdict.get("evaluation") and on_record(verdict["evaluation"])
                    trials[row["task_id"]].append({**trial, "evaluation": evaluation})
                    if evaluation:
                        counted.append((job, trial))
    used = _used([job / trial["trial"] for job, trial in counted])
    played = [own for own in trials.values() if own]
    means = [{"progress": given_progress(own)} for own in trials.values()]
    return {
        "name": card["name"],
        "version": card["version"],
        "model": agent.get("model_name"),
        "settings": card.get("settings", {}),
        **kind,
        "language": report["language"],
        "agent_id": report["agent_id"],
        "jobs": [job.name for job, _, _ in own],
        **{name: sum(report[name] for _, _, report in own) for name in ("expected", "scored")},
        # No mean for a product that lacks a task: it would be over other tasks than the others'.
        "progress": mean_progress(means, complete=len(played) == len(tasks)),
        "solved_every_trial": sum(all(trial["solved"] for trial in own) for own in played),
        **({"used": used} if used else {}),
        "trials": trials,
    }


def _used(trials: list[Path]) -> dict:
    """What the model used in the mean trial that began, by Harbor's own result of each; without what is
    not known of one of them, as the mean of the others would be over other tasks."""
    results = [harbor_result(trial).get("agent_result") or {} for trial in trials]
    fields = {
        "input_tokens": "n_input_tokens",
        "output_tokens": "n_output_tokens",
        "cost_usd": "cost_usd",
    }
    given = {name: [result.get(field) for result in results] for name, field in fields.items()}
    return {
        name: round(fmean(counts), 6)
        for name, counts in given.items()
        if counts and None not in counts
    }


def _group(product: dict) -> tuple:
    aloud = product.get("input") == "speech"
    return "played_by" in product, "options" in product, aloud, product["language"] or ""


def _task(task: str, played: list[list[dict]]) -> dict:
    """A task over the trials of each product."""
    evaluations = [[trial["evaluation"] for trial in own] for own in played]
    return {
        "task_id": task,
        "progress": [given_progress(own) for own in played],
        "trials": [[trial["progress"] for trial in own] for own in played],
        "ended": [
            dict(Counter(end for trial in own for end in _ends(trial)).most_common())
            for own in played
        ],
        "steps": _steps(evaluations),
        **{
            # What a connected agent pressed is not counted.
            pressed: [
                _median(e["presses"][pressed] for e in own if e and "presses" in e)
                for own in evaluations
            ]
            for pressed in ("clicks", "keys")
        },
        "machine": [worst(trial.get("machine", {}) for trial in own) for own in played],
        # None for one of which it is not known whether it asked.
        "confirmed": [
            _median(e["confirmed"] for e in own if e and "confirmed" in e) for own in evaluations
        ],
        "first_action_s": [
            _median(
                step["first_action_s"]
                for evaluation in filter(None, own)
                for step in evaluation["steps"]
                if "first_action_s" in step
            )
            for own in evaluations
        ],
    }


def _ends(trial: dict) -> list[str]:
    """How a trial ended, without the task's own words, as they are counted over several."""
    if trial["solved"]:
        return ["passed"]
    if trial["outcome"] == "error":
        return ["error"]
    # Without any, what stopped the run before a sentence was over, such as a limit on its actions.
    return [*ends_of(trial["evaluation"], in_full=False)] or [*filter(None, [trial["ended"]])]


def _steps(evaluations: list[list[dict | None]]) -> list[dict]:
    """The steps of the score, a sentence or one of its goals: in how many trials each product did
    it, of how many, and the median of the seconds that took."""
    names = {
        name: step["text"]
        for own in evaluations
        for evaluation in filter(None, own)
        for step in evaluation["steps"]
        for name in _took(step)
    }
    # By product and trial; None for a trial that ended before the first sentence, which did none.
    took = [[evaluation and _took_all(evaluation) for evaluation in own] for own in evaluations]
    steps = []
    for name, text in names.items():
        seconds = [
            [trial and trial[name] for trial in own if trial is None or name in trial]
            for own in took
        ]
        done = [[each for each in own if each is not None] for own in seconds]
        steps.append(
            {
                "id": name,
                "text": text,
                "done": [len(own) for own in done],
                "trials": [len(own) for own in seconds],
                "took_s": [_median(own) for own in done],
            }
        )
    return steps


def _took_all(evaluation: dict) -> dict[str, float | None]:
    """As _took, over the sentences that the user had to say."""
    needed = (step for step in evaluation["steps"] if step["result"] != "not_counted")
    return {name: seconds for step in needed for name, seconds in _took(step).items()}


def _took(step: dict) -> dict[str, float | None]:
    """The seconds from a sentence until it was done, or each of its goals reached; None for what
    was not done in time."""
    if "goals" not in step:
        return {step["id"]: step["took_s"] if step["result"] == "done" else None}
    said = step.get("said_until_s", step.get("said_at_s"))
    return {
        f"{step['id']} {one['goal']}": None
        if "reached_at_s" not in one
        else round(max(0.0, one["reached_at_s"] - said), 2)
        for one in step["goals"]
    }


def _median(numbers) -> float | None:
    numbers = list(numbers)
    return median(numbers) if numbers else None


# ---- to look at ----------------------------------------------------------------------------------


def products_tables(report: dict) -> dict:
    """The report as ``tables``, each its rows of cells with the heads first: one with a row for each
    product, then for each task one with a column for each. ``notes`` say how to read them, ``broke`` which
    trials count as 0 though who played did not fail, under a head, and ``not_counted`` which are not in them."""
    products, tasks = report["products"], report["tasks"]
    heads = [f"{number} {product['name']}" for number, product in enumerate(products, 1)]
    names = [task["task_id"] for task in tasks]
    spent = ["tokens", "cost"] if any("used" in product for product in products) else []
    rows = [
        [
            "product",
            "version",
            "model",
            *names,
            "mean",
            "whole",
            "confirmed",
            "counted",
            *spent,
            "settings",
        ]
    ]
    for number, product in enumerate(products):
        progress = product["progress"]
        confirmed = [task["confirmed"][number] for task in tasks]
        rows.append(
            [
                heads[number],
                product["version"] or "-",
                product["model"] or "-",
                *(_share(task["progress"][number], task["trials"][number]) for task in tasks),
                percent(progress["mean"]),
                f"{product['solved_every_trial']}/{progress['tasks']}",
                "-" if None in confirmed else f"{sum(confirmed):g}",
                counted_cell(product),
                *(_spent(product.get("used", {})) if spent else ()),
                _settings(product),
            ]
        )
    tables = [rows]
    for task in tasks:
        rows = [[task["task_id"], *heads, ""]]
        for step in task["steps"]:
            cells = map(_done, step["done"], step["trials"], step["took_s"])
            rows.append([step["id"], *cells, step["text"]])
        cells = (", ".join(f"{n} {end}" for end, n in ends.items()) for ends in task["ended"])
        meaning = "trials that passed, and what ended each sentence not done in the others"
        rows.append(["(ended)", *(cell or "-" for cell in cells), meaning])
        for pressed in ("clicks", "keys"):
            cells = ("-" if times is None else f"{times:g}" for times in task[pressed])
            rows.append([f"({pressed})", *cells, PRESSED])
        cells = ("-" if times is None else f"{times:g}" for times in task["confirmed"])
        rows.append(["(confirmed)", *cells, "times the user confirmed something, the median trial"])
        cells = ("-" if seconds is None else f"{seconds:.1f}" for seconds in task["first_action_s"])
        rows.append(["(acted)", *cells, "s to the first click or key, the median sentence"])
        if any(task["machine"]):
            cells = (machine_cell(machine) if machine else "-" for machine in task["machine"])
            meaning = "all processors taken, least memory left, longest time it stood still: the worst trial"
            rows.append(["(machine)", *cells, meaning])
        tables.append(rows)
    several = any(len(own) > 1 for task in tasks for own in task["trials"])
    broke = [f"{job['job']}: {why}" for job in report["jobs"] for why in job.get("broke", ())]
    return {
        "tables": tables,
        "notes": [
            "A product: the mean share of each task's sentences done, and over the tasks.",
            "Whole: how many tasks were done to the end, without a fault, in every trial.",
            "Confirmed: how often the user confirmed something for it; not in the score. A dash: unknown.",
            "Counted: the trials that count.",
            *(["Tokens, in and out, and cost: the mean trial."] if spent else ()),
            "A sentence: in how many of its trials it was done, and the median seconds that took.",
            "In brackets: the lowest and the highest trial; without them there is one."
            if several
            else "One trial of each task: how much the next would differ is not known.",
        ],
        "broke": [BROKE, *broke] if broke else [],
        "not_counted": [
            f"{job['job']}: {why}" for job in report["jobs"] for why in job["diagnostics"]
        ],
    }


def _share(mean: float | None, trials: list[float]) -> str:
    if len(trials) < 2:
        return percent(mean)
    return f"{percent(mean)} ({min(trials):.0%}-{max(trials):.0%})"


def _spent(used: dict) -> tuple[str, str]:
    counts = [used.get(name) for name in ("input_tokens", "output_tokens")]
    cells = ["-" if n is None else f"{n / 1000:.0f}k" if n >= 1000 else f"{n:.0f}" for n in counts]
    cost = f"${used['cost_usd']:.2f}" if "cost_usd" in used else "-"
    return "-" if counts == [None, None] else "/".join(cells), cost


def _done(done: int, trials: int, took_s: float | None) -> str:
    if not trials:
        return "-"
    return f"{done}/{trials} {'-' if took_s is None else f'{took_s:.1f}':>5}"


def _settings(product: dict) -> str:
    settings = ", ".join(f"{name}={value}" for name, value in product["settings"].items())
    how = [
        "a person" if "played_by" in product else "",
        "spoken to" if product.get("input") == "speech" else "",
        ELSEWHERE.get(product.get("system"), ""),
        "shared network" if product.get("shared_network") else "",
        f"user {product['user']}" if product.get("user") else "",
        f"connected, on {PLACES[product.get('machine', HERE)].called}, "
        f"{product['options']['interaction_mode']}, {product['options']['fps']:g} fps, "
        f"{product['options']['actions_per_turn'] or 1} actions a turn at most"
        if "options" in product
        else "",
        f"language {product['language']}" if product["language"] else "",
    ]
    return " · ".join(filter(None, [*how, settings]))


def products_report_main(jobs, output: Path | None) -> int:
    try:
        report = products_report(jobs)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    wrote = write_report(report, output)
    shown = products_tables(report)
    products, *tasks = shown["tables"]
    print(table(products, left=3), *(table(task, left=1) for task in tasks), sep="\n\n")
    print("", *shown["notes"], sep="\n")
    if shown["broke"]:
        print("\n" + "\n  ".join(shown["broke"]))
    if not report["complete"]:
        print(
            f"Incomplete evaluation: some trials do not count.{wrote}",
            *shown["not_counted"],
            sep="\n  ",
            file=sys.stderr,
        )
    return 0 if report["complete"] else 1
