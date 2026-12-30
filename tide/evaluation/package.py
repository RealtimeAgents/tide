"""What a team hands in: the episodes of an agent (``tide run``) in one folder, and that as an archive.

    mine-1.2-20261229-143052-a41c09e7/
      README.md              the score, for a person
      summary.json           what the episodes say together: what was tested, on what, and the score
      adapter/               what tide plays it with: a product's folder, or an agent.yaml alone
      runs/1/TASK/           an episode: the first run of the task TASK
        episode.json         who played, on what, and what came of it: it tells all of that by itself
        events.jsonl         what happened (tasks/conversation.py)
        usage.jsonl          its model's calls (records/model_calls.py), when they are known
        recording.mp4
        trajectory.json      its steps, as every harness of Harbor's writes them, with the images/ they show
        agent_output/        what the agent left itself, as it is

``pack`` makes it (``tide pack``) and ``verify`` adds the episodes up again (``tide verify``). What is not
known is left out, and never null or 0. docs/package.md has every field.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import tarfile
import tempfile
from collections import defaultdict
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from statistics import fmean

from tide.direct.course import note_first_presses
from tide.evaluation.harbor.results import trial_seconds
from tide.evaluation.harbor.scores import dollars, known_use, measures, shown, steps
from tide.evaluation.harbor.verdict import (
    AT_ONCE,
    NOT_COUNTED,
    check_outside,
    harbor_result,
    judge,
    kept_evaluation,
    language_asked,
    of_folders,
    shared_network,
    task_of,
    trial_dirs,
)
from tide.evaluation.records.model_calls import CALLS, together, total
from tide.evaluation.records.run_records import read_json
from tide.tasks.conversation import EVENTS
from tide.tasks.folder import fingerprint, folders_in, is_made_for

# As the protocol's: a field more changes nothing, a new name or one that is gone raises the middle number.
SCHEMA_VERSION = "0.1.0"
SUMMARY, RESULT, FILM, OUTPUT = "summary.json", "episode.json", "recording.mp4", "agent_output"
TRAJECTORY, IMAGES = "trajectory.json", "images"
# In a trial, its episode.json as it was registered (register.py): a later tide may write it another way.
REGISTERED = "registered.json"
# What tide keeps of an episode beside what the product left there; the rest of it is in the package.
_OWN = {
    "adapter", EVENTS, CALLS, FILM, "recording-metadata.json", TRAJECTORY, IMAGES,
    # and of an agent that connects (harbor/viewer.py export_episode)
    "benchmark", "request.json", "agent-context.json", "runner.log",
}  # fmt: skip
# What every episode of a package must have in common, or its score would be of several things.
# By its name in the package, what a trial calls it.
_SAME = {
    "agent": "agent_card",
    "sentences": "input",
    "system": "system",
    "computer": "computer",
    "user": "user_set",  # what a task says of its user is in the task's fingerprint
}
_CONNECTED = {
    "none": "lives in the machine and looks and clicks by itself",
    "http": "connects to tide over HTTP",
    "mcp": "connects to tide over MCP",
}
# Options of a run that stand elsewhere.
_NO_RULES = ("seed", "language")
_KEYS = re.compile(
    rb"(?<![A-Za-z0-9])(sk-[A-Za-z0-9_-]{20,}|AIza[A-Za-z0-9_-]{30,}|gh[pousr]_[A-Za-z0-9]{30,}"
    rb"|xox[abprs]-[A-Za-z0-9-]{20,}|AKIA[A-Z0-9]{16}|eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\."
    rb"|-----BEGIN [A-Z ]*PRIVATE KEY)"
)


class PackageError(ValueError):
    """No package can be made, or this one cannot be read; the message says why."""


# ---- making one ----------------------------------------------------------------------------------


def pack(jobs: Iterable[Path], output: Path) -> Path:
    """Put the episodes of ``jobs`` into a folder in ``output``, and that into an archive beside it. A task
    that was played several times, in one job or in several, has as many runs."""
    jobs = [Path(job) for job in jobs]
    found = {result["id"]: (trial, result) for trial, result in _trials(jobs)}  # each of them once
    trials = sorted(found.values(), key=lambda trial: trial[1]["started_at"])
    whole = [result for trial, result in trials if _metadata(trial, result)]
    played = [result["agent_result"]["metadata"] for result in whole]
    # Those that broke are of the same agent, too, where they say of which.
    noted = [result for trial, result in trials if _who(trial, result)]
    if not played:
        raise PackageError(f"{', '.join(map(str, jobs))}: no episode that was played to its end")
    _check_same(noted)
    try:
        check_outside(output, [job.parent if _alone(job) else job for job in jobs])
    except ValueError as error:
        raise PackageError(str(error)) from None
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output, prefix=".packing-") as work:
        folder = Path(work) / "package"
        runs: dict[str, int] = defaultdict(int)
        for trial, result in trials:
            task = task_of(result["config"], result["task_name"])
            runs[task] += 1
            _add_episode(trial, result, folder / "runs" / str(runs[task]) / task)
        _add_adapter([trial for trial, _ in trials], folder / "adapter")
        summary = {"schema_version": SCHEMA_VERSION} | _added_up(folder)
        if "usage" in summary:
            counted = {
                (metadata.get("usage") or {}).get("counted_by", "agent") for metadata in played
            }
            by = "tide" if counted == {"tide"} else "agent"
            summary["usage"] = {"counted_by": by} | summary["usage"]
        _write(folder / SUMMARY, summary)
        (folder / "README.md").write_text(readme(summary, folder), encoding="utf-8")
        _check_secrets(folder)
        if wrong := verify(
            folder
        ):  # such as an episode whose film failed: whoever packs it can still play it again
            raise PackageError("It would not hold:\n" + "\n".join(wrong))
        made = output / _name(summary, trials[0][1]["started_at"])
        shutil.rmtree(made, ignore_errors=True)  # by its id the same episodes, packed before
        folder.rename(made)
    _archive(made)
    return made


def _trials(jobs: list[Path]) -> Iterator[tuple[Path, dict]]:
    for job in jobs:
        if not (_alone(job) or (job / "config.json").is_file()):
            raise PackageError(f"{job}: there is no job, and no trial of one")
        for trial in [job] if _alone(job) else trial_dirs(job):
            if result := harbor_result(trial):
                yield trial, result


def _alone(folder: Path) -> bool:
    """Whether it is not a job but one trial of it."""
    return (folder / "agent").is_dir()


def _metadata(trial: Path, result: dict) -> dict | None:
    """What tide noted of the episode in ``trial``; None of one that broke, as the report has it (judge)."""
    kept_evaluation(trial)  # NewerFiles, which the verdict has as an episode that does not count
    verdict = judge(trial)
    if verdict.broke or verdict.state in NOT_COUNTED:
        return None
    metadata = (result.get("agent_result") or {}).get("metadata") or {}
    return metadata if "agent_card" in metadata and "input" in metadata else None


def _in_common(result: dict) -> dict:
    """What must be the same in every episode. Each task is played in a language of its own unless one was
    asked for: only that is a choice of whoever ran it."""
    metadata = result["agent_result"]["metadata"]
    own = {name: metadata.get(field) for name, field in _SAME.items()}
    options = metadata.get("options") or {}
    own["language"] = language_asked(result.get("config") or {}) or options.get("language")
    own["connection"] = metadata.get("connection") if options else "none"
    bench = metadata.get("bench")  # None of task folders that say none
    own["bench"] = bench and f"{bench}@{metadata['bench_version']}"
    own["bench_tasks"] = metadata.get("bench_tasks")  # all that it has, played or not
    rules = {name: value for name, value in options.items() if name not in _NO_RULES}
    if of_folders((result.get("config") or {}).get("agent") or {}):
        rules.pop(
            "duration_minutes", None
        )  # it follows from the task's sentences, and is nobody's choice
    if options:
        rules["observation"] = metadata["agent_card"].get("observation")
    return own | {"rules": _known(rules) or None}


def _who(trial: Path, result: dict) -> dict:
    """Who played the episode in ``trial`` and on what, by Harbor's ``result`` of it, as each episode says it by
    itself; {} for one that broke before tide noted that."""
    metadata = (result.get("agent_result") or {}).get("metadata") or {}
    if "agent_card" not in metadata or "input" not in metadata:
        return {}
    card, config = metadata["agent_card"], result.get("config") or {}
    models = [
        _known({"model": model["model"], "effort": model.get("reasoning_effort")})
        for model in card.get("models", [])
    ]
    agent = {name: card.get(name) for name in ("name", "version", "source")}
    agent |= {"models": models, "settings": card.get("settings") or None}
    setup = {"tide": metadata.get("tide")}
    setup |= {name: value for name, value in _in_common(result).items() if name != "agent"}
    job = read_json(trial.parent / "config.json")
    # Harbor leaves out what is as it has it by itself.
    setup["episodes_at_once"] = job.get("n_concurrent_trials", AT_ONCE)
    # It could reach what listens on the computer, as it cannot otherwise.
    setup["shared_network"] = shared_network(config) or None
    return {"agent": _known(agent), "setup": _known(setup)}


def _check_same(played: list[dict]) -> None:
    each = [_in_common(result) for result in played]
    for name in each[0]:
        values = {json.dumps(one[name], sort_keys=True) for one in each}
        if name == "connection":  # one that ended before the agent spoke has none
            values -= {"null"}
        if len(values) > 1:
            raise PackageError(
                f"The episodes differ in {name}: {' and '.join(sorted(values))[:400]}. A package is of "
                "one configuration"
            )
    tasks: dict[str, str] = {}
    for result in played:
        name = task_of(result["config"], result["task_name"])
        kept = result["agent_result"]["metadata"].get("task_fingerprint")
        if kept and tasks.setdefault(name, kept) != kept:
            raise PackageError(
                f"The task {name} was changed between two of its episodes (its sentences, limits, desktop "
                "or grade): run it again where it is the old one"
            )


def _result_of(trial: Path, result: dict) -> dict:
    """What came of the episode in ``trial``, by Harbor's ``result`` of it."""
    task = task_of(result["config"], result["task_name"])
    metadata, agent = _metadata(trial, result), trial / "agent"
    kept = {"schema_version": SCHEMA_VERSION, "id": result["id"], "task": {"id": task}}
    kept |= _who(trial, result)
    # What the agent itself failed by, such as agent_exited. It may have done so before the first sentence: then
    # there is no evaluation, and no time at which it began.
    verdict = judge(trial)
    failed = verdict.reason if verdict.outcome == "error" and not verdict.broke else None
    if metadata is None:
        kept |= {"started_at": _time(result["started_at"]), "passed": False, "progress": 0.0}
        if failed:
            kept["agent_failed"] = failed
        else:
            error = result.get("exception_info") or {}
            why = str(error.get("exception_message") or "it was not judged").strip().splitlines()[0]
            kept["error"] = f"{error.get('exception_type', 'Error')}: {why}"
    else:
        kept_files = failed or (agent / EVENTS).is_file()
        if not kept_files or "task_fingerprint" not in metadata:
            raise PackageError(
                f"{trial} was played with an older tide, which kept too little. Run it again"
            )
        evaluation = kept_evaluation(trial).get("evaluation") or {}
        loop = metadata.get("active_loop") or {}
        begun = loop.get("start_unix_s")
        if metadata.get("language"):
            kept["task"]["language"] = metadata["language"]
        seeds = evaluation.get("seed"), metadata.get("applied_seed")
        kept["task"] |= {"seed": one for one in seeds if one is not None}
        kept["task"]["fingerprint"] = metadata["task_fingerprint"]
        kept["started_at"] = _time(result["started_at"] if begun is None else begun)
        # Of an agent that connects: tide carried out what it did.
        if metadata.get("options") and "steps" in evaluation:
            _note_first_actions(evaluation["steps"], _lines(agent / EVENTS))
        if failed:  # it did none of it, as in the report
            kept |= {"passed": False, "progress": 0.0, "agent_failed": failed}
        else:
            solved = evaluation["solved"]  # all there is of a task that says no progress
            progress = float(solved) if verdict.progress is None else verdict.progress
            kept |= {"passed": solved, "progress": progress}
        if evaluation.get("scored_by_task"):
            kept["scored_by_task"] = True
        kept |= {
            name: evaluation[own]
            for name, own in {
                "steps": "steps",
                "faults": "faults",
                "details": "results",
                "problems": "problems",
                "computer_load": "computer_load",
                "machine_load": "machine_load",
            }.items()
            if evaluation.get(own)
        }
    # Of one that broke, too: the table after a job counts them, and the package is to say the same.
    if (seconds := trial_seconds(trial, result)[1]) is not None:
        kept["duration_s"] = round(seconds, 1)
    return kept | steps(trial)


def _note_first_actions(steps: list[dict], events: list[dict]) -> None:
    """Add to each step when the agent first did something after it was said, from the ``events``."""
    timed = [{"said_until_s": None, "said_at_s": None} | step for step in steps]
    note_first_presses(timed, [event["at_s"] for event in events if event["kind"] == "input"])
    for step, its in zip(steps, timed, strict=True):
        if its["acted_s"] is not None:
            step["first_action_s"] = its["acted_s"]


def _add_episode(trial: Path, result: dict, place: Path) -> None:
    place.mkdir(parents=True)
    agent = trial / "agent"
    if (trial / REGISTERED).is_file():
        shutil.copyfile(trial / REGISTERED, place / RESULT)
    else:
        _write(place / RESULT, _result_of(trial, result))
    for name in (EVENTS, CALLS, FILM):
        if (agent / name).is_file():
            shutil.copyfile(agent / name, place / name)
    for name in (TRAJECTORY, IMAGES):  # which may name this computer's folders
        if (agent / name).exists():
            _copy(agent / name, place / name)
    if agent.is_dir():
        for path in sorted(agent.iterdir()):
            if path.name not in _OWN:
                _copy(path, place / OUTPUT / path.name)


def _add_adapter(trials: list[Path], place: Path) -> None:
    kept = [trial / "agent/adapter" for trial in trials if (trial / "agent/adapter").is_dir()]
    if len({_hash_of(folder) for folder in kept}) > 1:
        raise PackageError("The adapter was changed between the episodes: run all of them with one")
    if kept:
        _copy(kept[0], place)


def _copy(source: Path, target: Path) -> None:
    """Copy a file or a folder. What it says of this computer's folders loses whose they are."""
    if source.is_symlink():  # it may lead anywhere
        return
    if source.is_dir():
        for path in sorted(source.iterdir()):
            _copy(path, target / path.name)
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    data = source.read_bytes()
    target.write_bytes(data if b"\0" in data else data.replace(str(Path.home()).encode(), b"~"))


def _check_secrets(folder: Path) -> None:
    """tide takes its accounts' keys out of all it keeps. This is for others that a product may have."""
    files = [
        path
        for path in sorted(folder.rglob("*"))
        if path.is_file() and path.suffix not in (".mp4", ".webp")
    ]
    if found := [path for path in files if _KEYS.search(path.read_bytes())]:
        names = "\n  ".join(path.relative_to(folder).as_posix() for path in found)
        raise PackageError(
            f"These files have what looks like a key or a sign-in, and would be handed in:\n  {names}\n"
            "Take it out of the job's own file and pack again"
        )


def _models(folder: Path) -> list[dict]:
    """The models that the calls asked, as they named them. One that broke off may not say the effort, which
    makes it no call of another model."""
    asked = [
        {name: call[name] for name in ("model", "effort") if name in call}
        for place in episodes_in(folder)
        for call in _lines(place / CALLS)
    ]
    named = {json.dumps(one): one for one in asked if "model" in one}.values()
    with_effort = {one["model"] for one in named if "effort" in one}
    return [one for one in named if "effort" in one or one["model"] not in with_effort]


def _archive(folder: Path) -> None:
    def nobodys(member: tarfile.TarInfo) -> tarfile.TarInfo:
        member.uid = member.gid = 0
        member.uname = member.gname = ""
        return member

    with tarfile.open(f"{folder}.tar.gz", "w:gz", compresslevel=1) as archive:
        archive.add(folder, arcname=folder.name, filter=nobodys)


def _name(summary: dict, started_at: str) -> str:
    agent = summary["agent"]
    named = "-".join(filter(None, (agent["name"], agent.get("version"))))
    # By this computer's clock, as the folder of a job is.
    at = datetime.fromisoformat(started_at).astimezone().strftime("%Y%m%d-%H%M%S")
    return f"{re.sub(r'[^A-Za-z0-9._-]+', '-', named)}-{at}-{summary['id']}"


# ---- adding it up --------------------------------------------------------------------------------


def episodes_in(folder: Path) -> list[Path]:
    """The folders of the episodes, by run and task."""
    found = (path for path in (folder / "runs").glob("*/*") if path.is_dir())
    return sorted(found, key=lambda path: (path.parent.name.zfill(6), path.name))


def _together(who: list[dict]) -> dict:
    """Who played and on what, for all the episodes, by what each says: the first of them, as they agree
    (_differing), and of what they need not agree in every version, the most at once, and whether any had it."""
    if not who:
        return {}
    setups = [one["setup"] for one in who]
    several = {
        "tide": ", ".join(sorted({setup["tide"] for setup in setups if "tide" in setup})) or None,
        # One that ended before the agent spoke has none.
        "connection": next((s["connection"] for s in setups if "connection" in s), None),
        "episodes_at_once": max(setup["episodes_at_once"] for setup in setups),
        "shared_network": any(setup.get("shared_network") for setup in setups) or None,
    }
    return {"agent": who[0]["agent"], "setup": _known(setups[0] | several)}


# Of the setup, what may differ from episode to episode (_together).
_MAY_DIFFER = ("tide", "episodes_at_once", "shared_network")


def _differing(places: list[Path]) -> Iterator[str]:
    """Which episodes in ``places`` were played by another agent than the first that says it, or on something
    else; and those that do not say it, though they did not break."""
    first, its, tasks = None, {}, {}
    for place in places:
        result = read_json(place / RESULT)
        if kept := result["task"].get("fingerprint"):
            other, known = tasks.setdefault(place.name, (place, kept))
            if known != kept:
                yield f"{_named(place)}: the task is not the same as in {_named(other)}"
        if "agent" not in result:
            if _was_played(result):
                yield f"{_named(place)}: does not say who played it"
            continue
        said = {f"agent.{name}": value for name, value in result["agent"].items()}
        said |= {f"setup.{n}": v for n, v in result["setup"].items() if n not in _MAY_DIFFER}
        if first is None:
            first, its = place, said
        for name in sorted(said.keys() | its.keys()):
            if name == "setup.connection" and not (name in said and name in its):
                continue
            if said.get(name) != its.get(name):
                yield (
                    f"{_named(place)}: {name} is {json.dumps(said.get(name))}, and in {_named(first)} "
                    f"{json.dumps(its.get(name))}"
                )


def _added_up(folder: Path) -> dict:
    """What summary.json says, from the episodes alone."""
    episodes, passed, took, used, who = [], 0, [], [], []
    for place in episodes_in(folder):
        result, calls = read_json(place / RESULT), _lines(place / CALLS)
        spent = total(calls) if calls else None  # nobody counted them
        row = {"run": int(place.parent.name), "task": place.name}
        said = (
            "id",
            "passed",
            "progress",
            "duration_s",
            "actions",
            "time_per_step_s",
            "error",
            "agent_failed",
        )
        row |= {name: result.get(name) for name in said}
        episodes.append(_known(row) | known_use(spent or {}))
        passed += result["passed"]
        done = [step for step in result.get("steps", []) if step["result"] == "done"]
        took += [step["took_s"] for step in done if "took_s" in step]
        if "error" not in result or spent is not None:  # what one that broke has used was used
            used.append(spent)
        if "agent" in result:
            who.append(result)
    errors = sum("error" in episode for episode in episodes)
    score = {"passed": passed, "episodes": len(episodes), "errors": errors or None}
    score["progress"] = round(fmean(episode["progress"] for episode in episodes), 4)
    own = sorted(episode.get("id", "") for episode in episodes)
    tasks, runs = (
        {one["task"] for one in episodes},
        max((one["run"] for one in episodes), default=0),
    )
    usage = together(used)
    if models := _models(folder):
        usage = (usage or {}) | {"models": models}
    sums = {
        # Of these episodes alone, whatever came of them: packed again they have it again.
        "id": hashlib.sha256("\n".join(own).encode()).hexdigest()[:8],
        **_together(who),
        "score": _known(score),
        "leaderboard": measures(episodes, len(tasks), runs),
        "time": _known({"took_s": _mean(took)}),
        "usage": usage,
        "episodes": episodes,
    }
    return {name: value for name, value in sums.items() if value}


def readme(summary: dict, folder: Path) -> str:
    agent, setup, score = summary["agent"], summary["setup"], summary["score"]
    usage, time = summary.get("usage", {}), summary.get("time", {})
    set_to, asked = (
        [m["model"] + (f" (effort {m['effort']})" if "effort" in m else "") for m in models]
        for models in (agent.get("models", []), usage.get("models", []))
    )
    tokens = ", ".join(
        f"{usage[f'{way}_tokens']:,} {way}"
        for way in ("input", "output")
        if f"{way}_tokens" in usage
    )
    cost, least = dollars(usage["cost_usd"]) if "cost_usd" in usage else "", ""
    if tokens and (uncounted := usage["uncounted_calls"]):
        least = "at least "
        tokens += f": {uncounted} of {usage['calls']} calls did not say"
    if uncounted := usage.get("uncounted_episodes"):
        least = "at least "
        tokens = tokens and f"{tokens}; not known of {uncounted} of {score['episodes']} episodes"
    facts = {
        "Passed": f"{score['passed']} of {score['episodes']} episodes",
        **shown(summary["leaderboard"], max(episode["run"] for episode in summary["episodes"])),
        "Progress": f"{score['progress']:.0%}",
        "Model": ", ".join(set_to) or "—",
        **({"Its calls asked": ", ".join(asked)} if asked and asked != set_to else {}),
        "Computer": f"{setup.get('computer', '—')}, {setup['system']}, {setup['episodes_at_once']} at once",
        "Sentences came as": setup["sentences"],
        "The agent": _CONNECTED[setup["connection"]] if "connection" in setup else "never spoke",
        "Time for a sentence that was done": f"{time['took_s']:.1f} s" if "took_s" in time else "—",
        "Tokens": least + tokens if tokens else "—",
        "Cost": least + cost if cost else "—",
    }
    lines = [
        f"# {' '.join(filter(None, (agent['name'], agent.get('version'))))}",
        "",
        "| | |",
        "| --- | --- |",
    ]
    lines += [f"| {name} | {value} |" for name, value in facts.items()]
    lines += ["", "| Run | Task | | Progress | Why |", "| --- | --- | --- | --- | --- |"]
    for episode in summary["episodes"]:
        result = read_json(folder / "runs" / str(episode["run"]) / episode["task"] / RESULT)
        mark, why = ("passed", "") if episode["passed"] else ("—", _why(result))
        lines.append(
            f"| {episode['run']} | {episode['task']} | {mark} | {episode['progress']:.0%} | {why} |"
        )
    return "\n".join(lines) + "\n"


def _why(result: dict) -> str:
    """What an episode did not pass for, in a line."""
    if "error" in result:
        return _cell(result["error"])
    if "agent_failed" in result:
        return _cell(f"the agent failed: {result['agent_failed']}")
    undone = [
        _undone(step) for step in result["steps"] if step["result"] not in ("done", "not_counted")
    ]
    return _cell("; ".join([*undone, *result.get("faults", [])]))


def _undone(step: dict) -> str:
    text = step["text"] if len(step["text"]) < 60 else f"{step['text'][:57]}..."
    was = "done in part" if step["result"] == "partly" else "missed"
    return f"`{text}` was {was}" + (f" ({step['why']})" if "why" in step else "")


def _cell(text: str) -> str:
    return " ".join(text.split()).replace("|", "\\|")


# ---- what an episode is held against -------------------------------------------------------------


def episode_record(trial: Path) -> dict | None:
    """What tells the episode in ``trial`` from any other, and from itself after a change: its id and hashes. Its
    result is kept there as it was hashed. None when Harbor has no result of it."""
    if not (result := harbor_result(trial)):
        return None
    _write(trial / REGISTERED, _result_of(trial, result))
    agent = trial / "agent"
    files = {RESULT: trial / REGISTERED} | {name: agent / name for name in (FILM, EVENTS, CALLS)}
    with tempfile.TemporaryDirectory() as work:
        adapter = Path(work) / "adapter"
        if (agent / "adapter").is_dir():
            _copy(agent / "adapter", adapter)  # as it is in a package
        return _record(files, adapter) | {"finished_at": _time(result["finished_at"])}


def records_in(package: Path) -> Iterator[tuple[str, dict]]:
    """Of each episode in the ``package`` where it is, and the same record made from what is there."""
    with opened(Path(package)) as folder:
        for place in episodes_in(folder):
            if not (place / RESULT).is_file():  # which verify says
                continue
            files = {name: place / name for name in (RESULT, FILM, EVENTS, CALLS)}
            yield _named(place), _record(files, folder / "adapter")


def _record(files: dict[str, Path], adapter: Path) -> dict:
    digest = hashlib.sha256()
    for name, file in sorted(files.items()):
        if file.is_file():
            digest.update(name.encode() + b"\0" + hashlib.sha256(file.read_bytes()).digest())
    result = read_json(files[RESULT])
    record = {"id": result["id"], "result_hash": f"sha256:{digest.hexdigest()}"}
    record["task_fingerprint"] = result["task"].get("fingerprint")
    record["adapter_hash"] = f"sha256:{_hash_of(adapter)}" if adapter.is_dir() else None
    return _known(record)


# ---- looking at one ------------------------------------------------------------------------------


def verify(package: Path, *, tasks: Path | None = None) -> list[str]:
    """What is wrong with the ``package``, its folder or its archive, a line each; empty when its score is
    what its episodes make. With ``tasks``, a folder of them, they must be those, all of them in each run.

    It finds what does not fit together, and not what was made up to fit: only to play some of it again
    does."""
    with opened(Path(package)) as folder:
        summary = _read(folder / SUMMARY)
        _check_form(summary)
        places = episodes_in(folder)
        wrong = [
            f"{_named(place)}: no {name}"
            for place in places
            for name in (RESULT, *((EVENTS, FILM) if _was_played(_read(place / RESULT)) else ()))
            if not (place / name).is_file()
        ]
        if wrong or not places:
            return wrong or ["There is no episode in runs/"]
        first: dict[str, Path] = {}
        for place in places:
            result = read_json(place / RESULT)
            wrong += [f"{_named(place)}: {why}" for why in _contradictions(result)]
            if (of := result["task"]["id"]) != place.name:
                wrong.append(f"{_named(place)}: is an episode of {of}")
            same = first.setdefault(result.get("id") or _named(place), place)
            if same != place:
                wrong.append(f"{_named(place)}: the same episode as {_named(same)}")
        if tasks is not None:
            ours = {task.name: task for task in folders_in(tasks)}
            wrong += _other_tasks(places, {name: fingerprint(own) for name, own in ours.items()})
            wrong += _not_in_each_run(places, ours, summary["setup"]["system"])
        made, alike = _added_up(folder), summary["schema_version"] == SCHEMA_VERSION
        wrong += _differing(places)
        for part in ("id", "agent", "setup", "score", "leaderboard", "time", "usage", "episodes"):
            if not alike and (part not in summary or part not in made):
                continue
            said = summary.get(part)
            if part == "usage" and said:
                said = {name: value for name, value in said.items() if name != "counted_by"}
            differences = _differences(part, said, made.get(part), alike=alike)
            wrong += [f"{SUMMARY}: {why}" for why in differences]
        return wrong


@contextmanager
def opened(package: Path) -> Iterator[Path]:
    """The folder of the ``package``, which is that or its archive. PackageError when it is neither."""
    if package.is_dir():
        yield package
        return
    with tempfile.TemporaryDirectory() as work:
        try:
            with tarfile.open(package) as archive:
                archive.extractall(work, filter="data")  # nothing outside of it, and no link out
        except (OSError, EOFError, tarfile.TarError) as error:  # EOFError: it was cut off
            raise PackageError(f"{package}: {error}") from None
        (folder, *more) = [*Path(work).iterdir()] or [None]
        if folder is None or more or not folder.is_dir():
            raise PackageError(f"{package}: a package is one folder")
        yield folder


def summary_of(folder: Path) -> dict:
    """What the package in ``folder`` says of its episodes together."""
    return _read(folder / SUMMARY)


def _check_form(summary: dict) -> None:
    form = str(summary.get("schema_version"))
    if form.split(".")[:2] != SCHEMA_VERSION.split(".")[:2]:
        raise PackageError(
            f"The package is of form {form}, and this tide reads {SCHEMA_VERSION.rpartition('.')[0]}"
        )


def _was_played(result: dict) -> bool:
    """Whether it came to its end: it did not break, and nor did the agent."""
    return "error" not in result and "agent_failed" not in result


def _contradictions(result: dict) -> Iterator[str]:
    if not _was_played(result):
        if result["passed"] or result["progress"]:
            how = "it broke" if "error" in result else "the agent failed"
            yield f"has a score, though {how}"
        return
    steps = [step for step in result["steps"] if step["result"] != "not_counted"]
    undone = [step for step in steps if step["result"] != "done"]
    faults = result.get("faults", [])
    if result["passed"] and undone:
        yield f"passed, though {_undone(undone[0])}"
    if result["passed"] and faults:
        yield f"passed, though it has a fault: {faults[0]}"
    if not result["passed"] and not undone and not faults:
        yield "not passed, though every sentence was done and it has no fault"
    if result.get("scored_by_task"):  # in a way of its own, which only the task knows
        return
    reached = [point for step in steps for point in _points(step)]
    if abs(result["progress"] - sum(reached) / len(reached)) > 0.001:
        yield f"its progress is {result['progress']:.0%}, and its sentences make it {fmean(reached):.0%}"


def _points(step: dict) -> list[bool]:
    """Of each point the step can earn, whether it did: one for a sentence, or one for each goal."""
    if "goals" in step:
        return ["reached_at_s" in goal for goal in step["goals"]]
    return [step["result"] == "done"]


def _other_tasks(places: list[Path], ours: dict[str, str]) -> Iterator[str]:
    """Which episodes in ``places`` are of none of the tasks ``ours``, each with its fingerprint."""
    for place in places:
        kept = read_json(place / RESULT)["task"].get("fingerprint")
        if place.name not in ours:
            yield f"{_named(place)}: there is no such task here"
        elif kept not in (None, ours[place.name]):
            yield (
                f"{_named(place)}: the task is not the same as here: its sentences, limits, desktop or grade"
            )


def _not_in_each_run(places: list[Path], ours: dict[str, Path], system: str) -> Iterator[str]:
    """Which of the tasks ``ours`` that are made for ``system`` a run in ``places`` lacks."""
    due = {name for name, folder in ours.items() if is_made_for(folder, system)}
    runs: dict[str, set[str]] = defaultdict(set)
    for place in places:
        runs[place.parent.name].add(place.name)
    for run, played in runs.items():
        yield from (f"{name}: not played in run {run}" for name in sorted(due - played))


def _differences(name: str, said: object, made: object, *, alike: bool) -> Iterator[str]:
    """Where the two are not the same. Unless their forms are ``alike``, one may have fields that the other
    does not know: those are passed over."""
    if isinstance(said, dict) and isinstance(made, dict):
        keys = made.keys() | said.keys() if alike else made.keys() & said.keys()
        for key in sorted(keys):
            yield from _differences(f"{name}.{key}", said.get(key), made.get(key), alike=alike)
    elif isinstance(said, list) and isinstance(made, list) and len(said) == len(made):
        for number, both in enumerate(zip(said, made, strict=True), start=1):
            yield from _differences(f"{name} {number}", *both, alike=alike)
    elif said != made:
        yield f"{name} is {json.dumps(said)}, and the episodes make it {json.dumps(made)}"


# ---- small things --------------------------------------------------------------------------------


def _named(place: Path) -> str:
    return "/".join(place.parts[-3:])


def _known(values: dict) -> dict:
    return {name: value for name, value in values.items() if value is not None}


def _mean(numbers: list[float]) -> float | None:
    return round(fmean(numbers), 3) if numbers else None


def _time(at: float | str) -> str:
    when = (
        datetime.fromtimestamp(at, tz=UTC)
        if isinstance(at, (int, float))
        else datetime.fromisoformat(at)
    )
    return when.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _hash_of(folder: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(folder.rglob("*")):
        if path.is_file():
            digest.update(path.relative_to(folder).as_posix().encode() + b"\0" + path.read_bytes())
    return digest.hexdigest()


def _lines(file: Path) -> list[dict]:
    if not file.is_file():
        return []
    # Not splitlines, which also ends a line at a separator within a text of the screen.
    return [json.loads(line) for line in file.read_text(encoding="utf-8").split("\n") if line]


def _read(file: Path) -> dict:
    """The JSON in ``file``; empty when there is none."""
    try:
        content = json.loads(file.read_text(encoding="utf-8")) if file.is_file() else {}
    except ValueError as error:
        raise PackageError(f"{file.name}: {error}") from None
    if not isinstance(content, dict):
        raise PackageError(f"{file.name} is no JSON object")
    return content


def _write(file: Path, value: dict) -> None:
    file.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
