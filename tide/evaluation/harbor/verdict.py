"""What became of a trial, read from its directory: the one judgement that the report of a job,
``tide view`` and the reports over repeats, seeds and tempos share.

A trial of a suite's task counts once it recorded its request, as an unsolved one also when it ended
in an error (docs/evaluation.md, View results). Its verifier's reward is taken only when the report
it graded verifies here too. A trial of a task folder counts
unless the machine broke it, and its progress is its reward: the share of the sentences done
(docs/direct.md).
"""

from __future__ import annotations

import fcntl
import json
from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

from harbor.models.job.config import JobConfig

from tide.evaluation.harbor.verifier import SCHEMA_VERSION, verify
from tide.evaluation.records.run_records import SUMMARY, read_json
from tide.evaluation.records.usage import COUNTS, summarize_usage
from tide.sandbox.watch import LOADS, worst
from tide.tasks.conversation import on_record
from tide.tasks.folder import MADE_BY
from tide.tasks.progress import episode_progress

# Where a trial of an agent that connects keeps the report its verifier graded.
REPORT = "artifacts/logs/artifacts/report.json"
# The module whose classes play in the machine itself, as a product or a person, and the exceptions of the trials
# of task folders that say nothing about who played.
IN_THE_MACHINE = "tide.direct.harbor:"
BROKEN = ("EpisodeBroken", "GuestError")
NOT_COUNTED = ("invalid", "interrupted", "not_finished", "missing")
# How many trials a job runs at a time whose configuration does not say it: Harbor leaves out its own default.
AT_ONCE = JobConfig.model_fields["n_concurrent_trials"].default


@dataclass(frozen=True)
class Verdict:
    """``state`` is one of

    solved, unsolved  it counts; an unsolved one may have ended in an error
    invalid           the machine or the sandbox failed, or the trial never started. Of an episode that a product or a
                      person played that is unsolved, and says that it ``broke``
    interrupted       stopped, as by Ctrl-C
    not_finished      it still runs, or it was killed
    missing           there is no such trial
    """

    state: str
    task: str | None = None
    outcome: str | None = None  # pass, fail, timeout or error; None unless the trial counts
    reason: str | None = None  # of an error, and of a trial that does not count
    progress: float | None = None  # how far the agent got (tasks/progress.py)
    # How it ended, in a few words beside the score; None when that is not known, or it does not count.
    ended: str | None = None
    # What tide run asked of the trial (integration.py TideAgent.run); {} before it was recorded.
    request: dict = field(default_factory=dict)
    # Who made the task (tasks/folder.py), as the trial kept it.
    made_by: dict = field(default_factory=dict)
    usage: dict | None = None  # the agent's usage section (records/usage.py), whatever the state
    # How whatever it ran on fared (sandbox/watch.py worst); {} when nobody looked.
    machine: dict = field(default_factory=dict)
    # Whatever broke it was not who played. It counts as 0 all the same: left out, the trials that went well
    # would be all there are. To play it again replaces it.
    broke: bool = False

    @property
    def solved(self) -> bool | None:
        """None when the trial does not count."""
        return None if self.state in NOT_COUNTED else self.state == "solved"


MISSING = Verdict("missing", reason="missing_trial")
# A trial whose request has its run options in another form, or none: they are not guessed.
OTHER_TIDE = "recorded by another version of tide: use that one to read it"


def trial_dirs(job) -> list[Path]:
    """The trials of a job. Harbor keeps nothing else in the job's subdirectories."""
    return sorted(path for path in Path(job).iterdir() if path.is_dir())


def check_outside(output: Path, jobs) -> None:
    """ValueError for a folder to be made in the directory of one of the ``jobs``: Harbor takes every folder there for
    a trial, and removes one that is not finished when the job goes on."""
    for job in map(Path, jobs):
        if output.resolve().is_relative_to(job.resolve()):
            raise ValueError(
                f"{output} is in the job {job}, where only its trials may be: name another folder"
            )


RUNNING = ".running"  # a file in a job's directory, locked while the job runs


def is_running(job: Path) -> bool:
    """Whether some program plays the ``job`` now."""
    if not (job / RUNNING).is_file():
        return False
    with (job / RUNNING).open("r") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        except OSError:  # this file system has no locks, and so nobody can say
            return False
    return False


def check_goes_on(job: Path) -> None:
    """ValueError when the ``job`` must not go on as it is. While it still runs, Harbor would take the trial that is being
    played for a dead one, and remove it. Its tasks may be others by now: Harbor sees that only after it
    has removed the trials that it plays again, and not when it is a grade that several share, and one job would then
    judge by two. And a folder in it that is no trial Harbor would take for one that is not finished, and remove."""
    from harbor.publisher.packager import Packager

    from tide.tasks.folder import fingerprint

    if is_running(job):
        raise ValueError(f"{job} is still running: wait for its end, or stop it first")
    ours = {"agent", "verifier", "artifacts"}
    now: dict[Path, str] = {}

    def changed(folder: Path) -> ValueError:
        return ValueError(
            f"The task {folder.name} was changed since {job} began (its sentences, limits, desktop or "
            "grade): run it in a job of its own"
        )

    locked = {
        trial["task"].get("path"): trial["task"].get("digest")
        for trial in read_json(job / "lock.json").get("trials", [])
    }
    for path, digest in locked.items():
        if path and digest and (folder := Path(path)).is_dir():
            if f"sha256:{Packager.compute_content_hash(folder)[0]}" != digest:
                raise changed(folder)
    for trial in trial_dirs(job):
        inside = {path.name for path in trial.iterdir()}
        if inside and not inside & {"config.json", "result.json", *ours}:
            raise ValueError(
                f"{trial} is no trial, and would be removed: move it out of the job first"
            )
        result = harbor_result(trial)
        kept = ((result.get("agent_result") or {}).get("metadata") or {}).get("task_fingerprint")
        folder = Path(((result.get("config") or {}).get("task") or {}).get("path") or "")
        if not kept or not (folder / "task.toml").is_file():
            continue
        if folder not in now:
            now[folder] = fingerprint(folder)
        if now[folder] != kept:
            raise changed(folder)


def check_same_tasks(jobs) -> None:
    """ValueError when a task was changed between two of the ``jobs``. By tide's own hash of it, which has a grade
    that several tasks share, too; Harbor's, in a job's lock, stops at the task's folder."""
    first: dict[str, tuple[str, str]] = {}
    for job in map(Path, jobs):
        for trial in trial_dirs(job):
            result = harbor_result(trial)
            kept = ((result.get("agent_result") or {}).get("metadata") or {}).get(
                "task_fingerprint"
            )
            if kept is None:  # it broke before that was noted
                continue
            name = task_of(result.get("config") or {}, result.get("task_name") or trial.name)
            known, other = first.setdefault(name, (kept, job.name))
            if known != kept and other != job.name:
                raise ValueError(
                    f"The task {name} was changed between {other} and {job.name} (its sentences, "
                    "limits, desktop or grade): run it again where it is the old one"
                )


def check_no_copies(jobs) -> None:
    """ValueError when two of the ``jobs`` have an episode in common, as a job and its backup do: it would count
    twice."""
    first: dict[str, Path] = {}
    for job in {Path(job).resolve(): Path(job) for job in jobs}.values():
        for trial in trial_dirs(job):
            if (known := harbor_result(trial).get("id")) is None:
                continue
            if (other := first.setdefault(known, job)) != job:
                raise ValueError(f"{job} has an episode that {other} has, too: name one of the two")


def in_the_machine(agent: dict) -> bool:
    """Whether this ``agents`` entry of a job's configuration is a product or a person, and no agent that
    connects."""
    return (agent.get("import_path") or "").startswith(IN_THE_MACHINE)


def of_folders(agent: dict) -> bool:
    """Whether trials with this ``agents`` entry of a job's configuration play task folders: those of
    a product or a person, and those of an agent that connects whose ``bench``, or ``suite`` as older
    results call it, is None."""
    given = agent.get("kwargs") or {}
    return in_the_machine(agent) or given.get("bench", given.get("suite", "")) is None


def plays_folders(job) -> bool:
    """Whether the job plays task folders, so that it can be compared with others over them."""
    return of_folders((read_json(Path(job) / "config.json").get("agents") or [{}])[0])


def task_of(config: dict, harbors: str) -> str:
    """What tide and the plan of a job (lock.json) call the task of a trial with this ``config``: the name of its
    folder. ``harbors`` is Harbor's name for it, which is another when the task has a table [task]."""
    return Path((config.get("task") or {}).get("path") or harbors).name


def language_asked(config: dict) -> str | None:
    """The ``--language`` that a product or a person was asked to play in, by the configuration of the job or of a
    trial; None when each task was played in its own. An agent that connects has it in its run options."""
    return ((config.get("environment") or {}).get("kwargs") or {}).get("language")


def shared_network(config: dict) -> bool:
    """Whether a product on Linux had this computer's network (``tide run --shared-network``), by the
    configuration of the job or of a trial."""
    return bool(((config.get("environment") or {}).get("kwargs") or {}).get("shared_network"))


class NewerFiles(ValueError):
    """A newer tide kept the files of a trial, in a form that this one does not know."""


def kept_evaluation(trial: Path) -> dict:
    """The verifier's evaluation.json of the ``trial``, {} without one. NewerFiles when its files are of a later
    version than this tide knows."""
    details = read_json(trial / "verifier/evaluation.json")
    if (version := details.get("schema_version", 0)) > SCHEMA_VERSION:
        raise NewerFiles(
            f"recorded by a newer tide: its files are of version {version}, and this tide reads them up to "
            f"version {SCHEMA_VERSION}. Update tide"
        )
    return details


def judge(trial) -> Verdict:
    trial = Path(trial)
    if not trial.is_dir():
        return MISSING
    request = read_json(trial / "agent/request.json")
    if request and "options" not in request["task"]:
        return Verdict("invalid", request["task"]["task_id"], reason=OTHER_TIDE)
    result = harbor_result(trial)
    report = read_json(trial / REPORT)
    config = result.get("config") or read_json(trial / "config.json")
    kept = request or (result.get("agent_result") or {}).get("metadata") or {}
    verdict = {
        "task": (request.get("task") or {}).get("task_id")
        or task_of(config, result.get("task_name") or trial.name),
        "made_by": {name: kept[name] for name in MADE_BY if name in kept},
        "usage": _usage(trial, report),
        "request": request,
    }
    if not result:
        return Verdict("not_finished", reason="no result yet: it runs, or was killed", **verdict)
    exception = result.get("exception_info") or {}
    if exception.get("exception_type") == "CancelledError":
        return Verdict("interrupted", reason="stopped before its end", **verdict)

    try:
        details = kept_evaluation(trial)
    except NewerFiles as newer:
        return Verdict("invalid", reason=str(newer), **verdict)
    folders = of_folders(config.get("agent") or {})
    broken = exception.get("exception_type") in BROKEN
    if in_the_machine(config.get("agent") or {}):
        outcome, failure = details.get("outcome"), "no verdict"
        counts, verdict["broke"] = True, bool(broken and not outcome)
    else:
        outcome, failure = _verified(trial, report, request)
        counts = request and not broken
    if not counts:
        return Verdict("invalid", reason=_in_words(exception), **verdict)
    if outcome:
        # What the verifier found stands, though something failed after it.
        evaluation = details.get("evaluation") or {}
        progress = episode_progress(evaluation)
        state = "solved" if outcome == "pass" else "unsolved"
        ended = _stopped(trial)
        if folders:
            ended = "passed" if outcome == "pass" else counted(ends_of(evaluation)) or ended
        verdict["machine"] = worst(evaluation[name] for name in LOADS if name in evaluation)
        return Verdict(state, outcome=outcome, progress=progress, ended=ended, **verdict)
    reason = details.get("error_reason")
    if exception and reason in (None, "missing_report"):
        reason = _in_words(exception)
    # Who failed did none of the sentences; Harbor counts it as 0 too.
    progress = 0.0 if folders else None
    reason = reason or f"unverified_trial: {failure}"
    return Verdict(
        "unsolved", outcome="error", reason=reason, progress=progress, ended=reason, **verdict
    )


def ends_of(evaluation: dict, *, in_full: bool = True) -> Iterator[str]:
    """What ended each sentence that was not done, by the ``evaluation`` of an episode of a task folder that was not
    solved; for one with all of them done, its fault. ``in_full``: with the task's own words for it, or those of
    what broke. Nothing for an episode that does not say it, as those of an older tide do not."""
    undone = [s for s in on_record(evaluation)["steps"] if s["result"] in ("missed", "partly")]
    if not undone and (faults := evaluation.get("faults")):
        yield "; ".join(faults) if in_full else "fault"
    if undone and not any("said_at_s" in step for step in undone):
        yield "not said"  # the user never had a reason to
    for step in undone:
        if ended := step.get("ended", "").replace("_", " "):
            told = in_full and step["ended"] in ("task_over", "error")
            yield f"{ended}: {step['why']}" if told else ended


def counted(ends: Iterable[str]) -> str:
    """``time limit`` for one end, and for several how many there are of each: ``2 time limit, 1 task over``."""
    each = Counter(ends)
    if each.total() == 1:
        return next(iter(each))
    return ", ".join(f"{times} {end}" for end, times in each.most_common())


def _stopped(trial: Path) -> str | None:
    """How the run of a trial of ``tide run`` stopped, by its summary. That the conversation was over says nothing:
    what ended it is in the evaluation."""
    reason = read_json(trial / "agent/benchmark" / SUMMARY).get("stop_reason")
    return None if reason in (None, "conversation_over") else reason.replace("_", " ")


def harbor_result(trial: Path) -> dict:
    """What Harbor writes last of a trial, whatever happened to it; {} until then."""
    try:
        return read_json(trial / "result.json")
    except json.JSONDecodeError:  # Harbor is writing it
        return {}


def _verified(trial: Path, report: dict, request: dict) -> tuple[str | None, str | None]:
    """The outcome of a report that the verifier's checks pass here too, with the reward it
    recorded; else None and what is wrong."""
    if not report:
        return None, "no report"
    try:
        if verify(report, request["task"], request) != read_json(trial / "verifier/reward.json"):
            return None, "the verifier did not record the report's reward"
    except (ValueError, KeyError, TypeError) as exc:
        return None, str(exc)
    return report["groups"][0]["tasks"][0]["outcome"], None


def _in_words(exception: dict) -> str:
    """Harbor's exception in one line: the last one of a traceback says what happened."""
    lines = str(exception.get("exception_message") or "").strip().splitlines()
    said = " ... ".join(dict.fromkeys(line.strip() for line in (*lines[:1], *lines[-1:])))
    return ": ".join(filter(None, (exception.get("exception_type"), said)))


def _usage(trial: Path, report: dict) -> dict | None:
    """The usage the trial's report carries, else what the calls it kept add up to; None for a
    trial that has neither, as one without an episode."""
    rows = [row for group in report.get("groups", ()) for row in group["tasks"]]
    if rows and rows[0].get("usage"):
        return rows[0]["usage"]
    if not (trial / "agent/benchmark").is_dir():
        return None
    usage = summarize_usage(trial, {})
    # The episode was cut short, so its last decisions may have no line.
    return usage | {name: usage[name] | {"total": None, "complete": False} for name in COUNTS}
