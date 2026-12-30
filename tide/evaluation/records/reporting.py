from __future__ import annotations

# Artifacts
"""Persist model-produced state before evaluation so inference and scoring stay decoupled."""

import hashlib as hashlib
import json as json
from pathlib import Path as Path

from tide.evaluation.launch import LAUNCH_FILE, Launch
from tide.evaluation.config import configuration_sha256
from tide.evaluation.records.run_records import write_json
from tide.evaluation.run_options import RunOptions, shown
from tide.interface.agent_card import AgentCard
from tide.evaluation.config import harness_fingerprint, harness_version
from tide.tasks.suites import SuiteManifest, bench_of


def run_identity(
    launch: Launch, suite: SuiteManifest, *, harness_hash=None, runtime_config_hash=None
) -> dict:
    """What tells the run ``launch`` starts from another (evaluation/launch.py): the task, the bench
    and the tide it runs, the agent and the run options. What was asked of a trial has the same names
    (harbor/integration.py resolve), so that the two compare as they are. ``played_by`` is there only
    where a person plays."""
    harness_hash = harness_hash or harness_fingerprint()
    return {
        "bench": bench_of(suite.suite_id),
        "bench_version": suite.version,
        "bench_hash": suite.hash,
        "task_id": launch.task,
        "public_category": suite.public_category(launch.task),
        "execution_kind": suite.execution_kind(launch.task),
        "harness_version": harness_version(harness_hash),
        "harness_hash": harness_hash,
        "agent_id": launch.agent_card.id,
        **({} if launch.played_by is None else {"played_by": launch.played_by}),
        "options": launch.options.record(),
        "runtime_config_hash": runtime_config_hash,
    }


def summary_options(options: RunOptions) -> dict:
    """The run options as a run summary lists them one by one beside ``options``, the whole record:
    those that are on, two of them under names of its own (docs/reference.md, Run summary)."""
    on = shown(options.record())
    return {
        "clock_mode": on.pop("clock"),
        "max_minutes": on.pop("duration_minutes"),
        **on,
        "tokens_per_frame": options.token_budget,
    }


def capture_generation_artifact(
    run_dir: Path, *, clock: Clock, identity: dict, ctask=None, runtime_config=None, snapshot=None
) -> dict:
    """Capture the episode's output/state before verifier code runs, with the run's ``identity``
    (run_identity).

    `snapshot` is the evaluation snapshot ALREADY taken by the caller at the exact inference
    boundary; it is written verbatim so the saved artifact and the run summary score the
    identical frozen state (re-sampling here would fold a second, later live read and let the two
    disagree). Without one, the run froze nothing, and the artifact has no state. Returns the
    manifest that is also atomically written to generation_artifact/manifest.json; its capture
    time is read on ``clock``, the episode's operational clock.
    """
    artifact_dir = Path(run_dir) / "generation_artifact"
    artifact_dir.mkdir(parents=True, exist_ok=True)
    manifest = {
        "artifact_version": 2,
        "captured_unix_s": clock.time(),
        **identity,
        "category": getattr(ctask, "category", None),
        "instance_id": getattr(ctask, "task_id", None),
        "runtime_config": runtime_config,
    }

    if snapshot is not None:
        state_file = artifact_dir / "task_state.json"
        state_file.write_text(json.dumps(snapshot, indent=2, default=str))
        manifest["payload"] = {
            "kind": "task_state",
            "state": state_file.name,
            "state_sha256": hashlib.sha256(state_file.read_bytes()).hexdigest(),
        }
    else:
        manifest["payload"] = {"kind": "none"}

    write_json(artifact_dir / "manifest.json", manifest)
    return manifest


def save_evaluation(run_dir: Path, evaluation, *, error=None) -> Path:
    """Persist evaluation separately from the generation artifact/run summary."""
    path = Path(run_dir) / "evaluation.json"
    write_json(path, {"evaluation": evaluation, "error": error})
    return path


# Spend accounting
"""What a run's model calls spent in tokens, the calls given up on included."""


def summarize_spend(spent: dict | None, *, given_up: int = 0) -> dict:
    """What a run's model calls spent, those given up on included, from the token
    totals of what every call spent (token_accounting.py TokenAccounting, ``spent``): the output
    tokens the agent reported. ``given_up`` of the responses are calls given up on whose usage
    came back late. A total is None unless every response has it; the known total sums those
    that do."""
    counts = ((spent or {}).get("counts") or {}).get("provider_output_tokens") or {}
    return {
        "schema": "tide.spend_accounting.v2",
        "scope": "inference_responses_including_given_up",
        "responses": (spent or {}).get("responses", 0),
        "given_up_responses": given_up,
        "tokens": {
            "output_tokens": {key: counts.get(key) for key in ("total", "known_total", "complete")}
        },
    }


# Run metrics
"""Aggregate publication-facing metrics for one completed benchmark run."""

from collections import Counter as Counter
import math as math

from tide.entity.records import percentile
from tide.evaluation.records.run_records import lifecycle_records


RUN_METRICS_SCHEMA = "tide.run_metrics.v1"


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    return value if math.isfinite(value) and value >= 0 else None


def _rounded(value):
    return None if value is None else round(float(value), 9)


def _distribution(
    values,
    *,
    total_decisions: int,
    unit: str,
    source: str,
    source_counts=None,
):
    values = [value for raw in values if (value := _number(raw)) is not None]
    sample_count = len(values)
    result = {
        "unit": unit,
        "source": source,
        "sample_count": sample_count,
        "total_decisions": total_decisions,
        "coverage": round(sample_count / total_decisions, 9) if total_decisions else None,
        "complete": bool(total_decisions and sample_count == total_decisions),
        "mean": _rounded(sum(values) / sample_count) if values else None,
        "p50": _rounded(percentile(values, 50)),
        "p90": _rounded(percentile(values, 90)),
        "p95": _rounded(percentile(values, 95)),
        "min": _rounded(min(values)) if values else None,
        "max": _rounded(max(values)) if values else None,
    }
    if source_counts:
        result["source_counts"] = dict(sorted(source_counts.items()))
    return result


def action_list_metrics(records) -> dict:
    """The action_lists section of a run whose turns listed several actions, from its lifecycle
    ``records``; no section for one that listed none."""
    lists = [record["actions"] for record in records if record.get("actions")]
    if not lists:
        return {}
    return {
        "action_lists": {
            "decisions": len(lists),
            "actions": sum(map(len, lists)),
            "actions_per_list": _distribution(
                [len(actions) for actions in lists],
                total_decisions=len(lists),
                unit="actions",
                source="action_lifecycle.jsonl actions",
            ),
            "by_status": dict(
                sorted(Counter(each["status"] for actions in lists for each in actions).items())
            ),
        }
    }


def summarize_run_metrics(
    lifecycle_path,
    *,
    total_decisions: int,
    solved,
    clock_mode: str,
    tokens_per_frame: int | None,
    fps: float,
    termination: dict | None,
    horizon_s: float,
    validate_decision_count: bool = True,
) -> dict:
    """Return run-level metrics derived from the authoritative decision lifecycle.

    Missing provider measurements remain missing. Rates use only decisions for which the relevant
    predicate is known and expose their denominator explicitly. ``fps`` is the model-input frame
    rate, whose frames ``tokens_per_frame`` is charged per.
    """
    records = lifecycle_records(lifecycle_path)
    if validate_decision_count and len(records) != total_decisions:
        raise ValueError(
            f"lifecycle decision count {len(records)} != timeline count {total_decisions}"
        )

    charged_tokens = []
    charged_sources = Counter()
    simulated_latencies = []
    wall_latencies = []
    wall_sources = Counter()
    cross_frame_decisions = 0
    cross_frame_eligible = 0
    parse_errors = 0
    parse_eligible = 0
    parse_error_reasons = Counter()

    finite_token_clock = (
        clock_mode == "token"
        and isinstance(tokens_per_frame, int)
        and not isinstance(tokens_per_frame, bool)
        and tokens_per_frame > 0
        and _number(fps) not in {None, 0}
    )
    tokens_per_world_second = tokens_per_frame * fps if finite_token_clock else None
    simulated_latency_source = (
        "clock_output_tokens/(tokens_per_frame*fps)"
        if finite_token_clock
        else "paused_environment_zero_generation_delay"
        if clock_mode == "token" and tokens_per_frame is None
        else "not_applicable_outside_token_clock"
    )

    for record in records:
        tokens = _number(record.get("clock_output_tokens"))
        if tokens is not None:
            charged_tokens.append(tokens)
            charged_sources[str(record.get("clock_output_tokens_source") or "unspecified")] += 1
            if finite_token_clock:
                simulated_latencies.append(tokens / tokens_per_world_second)
                cross_frame_eligible += 1
                cross_frame_decisions += tokens > tokens_per_frame
        if clock_mode == "token" and tokens_per_frame is None:
            simulated_latencies.append(0.0)

        wall_latency = _number(record.get("model_latency_s"))
        if wall_latency is not None:
            wall_latencies.append(wall_latency)
            wall_sources["model_latency_s"] += 1

        protocol = record.get("action_protocol")
        valid_action = protocol.get("valid_action") if isinstance(protocol, dict) else None
        if isinstance(valid_action, bool):
            parse_eligible += 1
            if not valid_action:
                parse_errors += 1
                parse_error_reasons[str(protocol.get("protocol_failure") or "unspecified")] += 1

    # Only an agent that declares each decision's status reports whether its actions were valid.
    parse_reported = parse_eligible > 0
    horizon = _number(horizon_s)
    # A solved run always has a termination record: only a finalized loop is scored.
    normalized_time_to_success = (
        termination["end_s"] / horizon
        if solved is True and termination is not None and horizon not in {None, 0}
        else None
    )

    return {
        "run_metrics_schema": RUN_METRICS_SCHEMA,
        # A run_summary describes one task instance, so its task-success rate is the Bernoulli
        # observation 1/0. Suite/category success rates are aggregated across these values.
        "task_success_rate": float(solved) if isinstance(solved, bool) else None,
        "decision_simulated_latency_s": _distribution(
            simulated_latencies,
            total_decisions=total_decisions,
            unit="seconds",
            source=simulated_latency_source,
        ),
        "decision_wall_latency_s": _distribution(
            wall_latencies,
            total_decisions=total_decisions,
            unit="seconds",
            source="observation_preparation_through_complete_response_processing",
            source_counts=wall_sources,
        ),
        "cross_frame_rate": (
            round(cross_frame_decisions / cross_frame_eligible, 9) if cross_frame_eligible else None
        ),
        "cross_frame_decisions": cross_frame_decisions,
        "cross_frame_eligible_decisions": cross_frame_eligible,
        "cross_frame_definition": "clock_output_tokens > tokens_per_frame",
        "charged_tokens_per_decision": _distribution(
            charged_tokens,
            total_decisions=total_decisions,
            unit="tokens",
            source="clock_output_tokens",
            source_counts=charged_sources,
        ),
        "action_parse_status": "reported" if parse_reported else "not_reported",
        "action_parse_error_rate": (
            round(parse_errors / parse_eligible, 9) if parse_reported else None
        ),
        "action_parse_errors": parse_errors if parse_reported else None,
        "action_parse_eligible_decisions": parse_eligible,
        "action_parse_error_reasons": dict(sorted(parse_error_reasons.items())),
        "action_parse_error_definition": (
            "as the agent declares it: action_protocol.valid_action == false, from the "
            "submission's status (format_broken, or a done or fail run as a wait), over the "
            "decisions whose submission declared a status"
        ),
        "normalized_time_to_success": _rounded(normalized_time_to_success),
        "normalized_time_to_success_definition": (
            "termination.end_s/(max_minutes*60), defined only when solved == true"
        ),
        **action_list_metrics(records),
    }


STREAMING_SUMMARY_SCHEMA = "tide.streaming_summary.v3"


def summarize_streaming(trace_path) -> dict:
    """The streaming section of a streaming run's summary, from the records of its episode trace.

    Frames: those captured and pushed into the session, from the kernel's FrameCaptured and
    FramePushed, and those dropped by reason (FrameDropped), push_failed among them: a frame
    whose push failed once the episode ended, as the end's abort fails one, is dropped as ended
    (kernel/streaming.py). Of those pushed, the ones the agent's looks took (FrameGiven): how many,
    how many a second between the first and the last, and how old each was then. Actions: those that
    arrived, the age of the frame each found names when it arrived, and each one's outcome
    (ActionResolved), with the seconds an applied action waited from its arrival and ran.
    Replies: those started and those given up, by reason. Each distribution's total_decisions
    counts the frames or actions it is taken over."""
    kernel = {
        kind: []
        for kind in (
            "FrameCaptured",
            "FramePushed",
            "FrameDropped",
            "FrameGiven",
            "ActionArrived",
            "ActionResolved",
            TraceEvent.INFERENCE_STARTED.value,
            "GenerationAbandoned",
        )
    }
    for row in read_rows(trace_path, {"KernelRecord"}):
        payload = row["payload"]
        if payload["kind"] in kernel:
            kernel[payload["kind"]].append(payload["data"])
    captured = [d for d in kernel["FrameCaptured"] if d["error"] is None]
    pushed = [d for d in kernel["FramePushed"] if d["error"] is None]
    dropped = Counter(d["reason"] for d in kernel["FrameDropped"])
    given = kernel["FrameGiven"]
    looked_s = given[-1]["given_at"] - given[0]["given_at"] if given else 0.0
    arrived = kernel["ActionArrived"]
    located = [d for d in arrived if d["rejection"] is None]
    applied = [d for d in kernel["ActionResolved"] if d["status"] == "applied"]

    def seconds(values, total):
        return _distribution(
            values, total_decisions=total, unit="seconds", source="episode_trace.jsonl"
        )

    return {
        "schema": STREAMING_SUMMARY_SCHEMA,
        "frames": {
            "captured": len(captured),
            "pushed": len(pushed),
            "push_failed": dropped["push_failed"],
            "dropped": sum(dropped.values()),
            "dropped_by_reason": dict(sorted(dropped.items())),
            "given": len(given),
            "given_per_s": round((len(given) - 1) / looked_s, 3) if looked_s > 0 else None,
            "given_age_s": seconds([d["frame_age_s"] for d in given], len(given)),
        },
        "actions": {
            "arrived": len(arrived),
            "outcomes": dict(
                sorted(Counter(d["status"] for d in kernel["ActionResolved"]).items())
            ),
            "frame_age_s": seconds([d["frame_age_s"] for d in located], len(located)),
            "frame_age_frames": _distribution(
                [d["frame_age_frames"] for d in located],
                total_decisions=len(located),
                unit="frames",
                source="episode_trace.jsonl",
            ),
            "arrival_to_start_s": seconds(
                [d["started_at"] - d["arrived_at"] for d in applied], len(applied)
            ),
            "execution_s": seconds(
                [d["finished_at"] - d["started_at"] for d in applied], len(applied)
            ),
        },
        "replies": {
            "started": len(kernel[TraceEvent.INFERENCE_STARTED.value]),
            "abandoned": dict(
                sorted(Counter(d["reason"] for d in kernel["GenerationAbandoned"]).items())
            ),
        },
    }


# Summary
"""How a run concludes, and the check of its summary, which its report aggregates only when it is
scored and has the identity expected of it."""
from tide.entity.records import TraceEvent
from tide.evaluation.records.run_records import trace_matches_summary
from tide.evaluation.records.usage import usage_totals
from tide.tasks.contract import GRADES, malformed_result

# Every episode has exactly one outcome; only pass scores 1. An unsolved episode that reached the
# scored horizon (max_minutes, 5 by default) is a timeout, whatever the task reported at its end;
# any earlier, task-specific end is a fail. The end time is the termination record's, latched
# before teardown, so teardown never turns a fail into a timeout. The scorer input is frozen at
# the horizon, so a solved episode always passes. A task folder's has no timeout: its sentences have limits
# of their own, the run lasts longer than they do, and what ended each is in the evaluation
# (tasks/conversation.py).
OUTCOMES = ("pass", "fail", "timeout", "error")
HORIZON_STOP_REASONS = frozenset({"time_limit", "tick_limit"})


def _reached_horizon(summary: dict) -> bool:
    """Whether the episode ran the whole scored horizon: the horizon stopped it, or it ended at
    or after the horizon whatever the task reported."""
    termination = summary["termination"]
    # The termination record keeps nine decimals.
    horizon_s = round(60 * summary["max_minutes"], 9)
    return termination["stop_reason"] in HORIZON_STOP_REASONS or termination["end_s"] >= horizon_s


def episode_outcome(summary: dict) -> dict:
    """Return ``{"outcome", "error_category", "error_reason"}`` for one run summary."""
    invalid = summary.get("invalid_run")
    if isinstance(invalid, dict):
        return {
            "outcome": "error",
            "error_category": invalid.get("category") or "unknown",
            "error_reason": invalid.get("reason") or "unknown",
        }
    solved = summary.get("solved")
    if type(solved) is not bool:
        return {"outcome": "error", "error_category": "evaluator", "error_reason": "missing_score"}
    if solved:
        outcome = "pass"
    elif summary["bench"] is not None and _reached_horizon(summary):
        outcome = "timeout"
    else:
        outcome = "fail"
    return {"outcome": outcome, "error_category": None, "error_reason": None}


def invalid_evaluation(result):
    """Why an evaluator's result is not safe to score, or None when it is: the first evaluation
    (runner.py main) and the check of a scored summary (summary_ok) judge it alike."""
    if not isinstance(result, dict):
        return "evaluation_not_an_object"
    if result.get("error"):
        return "evaluation_error"
    if result.get("evaluation_valid") is False:
        return "evaluation_declared_invalid"
    if result.get("ok") is False:
        return "evaluation_backend_unhealthy"
    if result.get("invalid_reasons"):
        return "evaluation_invalid_reasons"
    if result.get("baseline_suspect") is True:
        return "evaluation_baseline_suspect"
    if type(result.get("resolved")) is not bool:
        return "evaluation_missing_boolean_resolved"
    if type(result.get("evaluation_version")) is not int:
        return "evaluation_missing_version"
    if malformed := malformed_result(result):
        return f"evaluation_malformed_{malformed[0]}"
    return None


from dataclasses import dataclass as dataclass


@dataclass(frozen=True)
class Conclusion:
    """How a finished run concludes: whether it counts and, when not, the failure it is invalid
    for (conclude). main() (runner.py) and its emergency summary each write it into their own
    layout, from the same values."""

    invalid_run: dict | None  # the failure the run is invalid for; None when it counts
    failures: tuple[dict, ...]  # each different failure the run found, in the order found
    run_status: str  # invalid or scored
    solved: bool | None  # the evaluation's resolved when the run counts, None otherwise
    stop_reason: str | None  # invalid_run, or how the episode stopped when the run counts
    evaluation: object = None  # the evaluator's result of the frozen snapshot, if there is one

    @property
    def failure_attribution(self) -> str | None:
        return (self.invalid_run or {}).get("category") if self.invalid_run else None

    @property
    def progress(self):
        """Partial-credit progress, the evaluation's whether the run counts or not (None for
        games without partial credit)."""
        return (self.evaluation or {}).get("progress")

    def listed(self) -> dict:
        """The summary's invalid_runs: each failure after the run's too, only when there was more
        than one."""
        return {"invalid_runs": list(self.failures)} if len(self.failures) > 1 else {}

    def environment_valid(self, environment_invalid: bool) -> bool | None:
        """False when the run is invalid for its environment, or a check found the environment
        invalid as the run set up (``environment_invalid``); None otherwise, as nothing checks
        an environment valid."""
        return (
            False
            if (self.invalid_run or {}).get("category") == "environment" or environment_invalid
            else None
        )


def _distinct(failures: list[dict]) -> list[dict]:
    """The failures a run found, each once: a failed snapshot read is found by the kernel and
    again by main(), with the same category and reason."""
    found, distinct = set(), []
    for failure in failures:
        if (failure["category"], failure["reason"]) not in found:
            found.add((failure["category"], failure["reason"]))
            distinct.append(failure)
    return distinct


def evaluator_failure(evaluation) -> dict | None:
    """The evaluator's failure, when its result is not safe to score (invalid_evaluation), with
    the result as its detail, after what is wrong with a malformed one; None when it is safe."""
    reason = invalid_evaluation(evaluation)
    if reason is None:
        return None
    detail = json.dumps(evaluation, default=str)
    if reason.startswith("evaluation_malformed_"):
        detail = f"{malformed_result(evaluation)[1]}\n{detail}"
    return {"category": "evaluator", "reason": reason, "detail": detail[:2000]}


def conclude(failures, evaluation=None, *, stop_reason=None):
    """How a run concludes from what it found: ``failures`` in the order found, a failure the
    environment latched while the episode ran before those main() found after it (runner.py
    main), an evaluation not safe to score among them as the evaluator's (evaluator_failure).
    The run is invalid for the first. Without a failure it is scored, solved as ``evaluation``
    resolved and stopped as its episode stopped (``stop_reason``); those two are read only then,
    so a run known to be invalid is concluded from its failures alone."""
    failures = _distinct(failures)
    if failures:
        return Conclusion(failures[0], tuple(failures), "invalid", None, "invalid_run", evaluation)
    return Conclusion(None, (), "scored", evaluation["resolved"], stop_reason, evaluation)


def summary_ok(path, expected: dict | None = None) -> bool:
    """Whether the run summary at ``path`` is a scored run's, holds together with its trace, and has
    every field that was ``expected`` of it."""
    try:
        with open(path) as f:
            summary = json.load(f)
    except Exception:
        return False
    if not isinstance(summary, dict) or not summary.get("stop_reason"):
        return False
    if summary.get("run_status") != "scored":
        return False
    if summary.get("invalid_run") is not None or summary.get("error"):
        return False
    if type(summary.get("solved")) is not bool:
        return False
    outcome = episode_outcome(summary)
    if outcome["outcome"] == "error" or summary.get("outcome") != outcome["outcome"]:
        return False
    verification = summary.get("verification")
    if (
        invalid_evaluation(verification) is not None
        or verification["resolved"] is not summary["solved"]
    ):
        return False
    if not trace_matches_summary(Path(path).parent, summary.get("episode_trace")):
        return False
    return all(summary.get(field) == value for field, value in (expected or {}).items())


# Video
"""Evidence-aligned active-episode recordings, shared by runners and Harbor imports.

Postprocessing never edits scores, trajectories, or the trace hash chain. Recordings align on
the first X11 input PTS.
"""

from datetime import datetime as datetime
from datetime import timezone as timezone

from tide.evaluation.records.run_records import ACTIVE_LOOP
from tide.evaluation.records.run_records import LIFECYCLE
from tide.evaluation.records.run_records import RECORDING_TIMING
from tide.evaluation.records.run_records import SUMMARY
from tide.evaluation.records.run_records import TRACE
from tide.evaluation.records.run_records import read_json
from tide.evaluation.records.run_records import read_rows
from tide.evaluation.records.run_records import streamed_actions


def finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def recording_origin(run_dir):
    metadata = read_json(run_dir / RECORDING_TIMING)
    if not finite(metadata.get("first_frame_unix_s")):
        raise ValueError(
            "Missing/ambiguous screen-recorder timestamps or frame-composited recording"
        )
    return {
        "recording_start_unix_s": metadata["first_frame_unix_s"],
        "basis": "x11_first_input_pts",
        "precision": "ffmpeg input timestamp",
    }


# The trace records the timeline is drawn from.
_TIMELINE_EVENTS = frozenset(
    {"InferenceStarted", "InferenceCompleted", "ActionProposed", "ActionResolved", "KernelRecord"}
)


def active_interval(run_dir):
    """The agent's scored run as ``(start_unix_s, end_unix_s)``, which it recorded in
    ``active-loop.json``."""
    recorded = read_json(Path(run_dir) / ACTIVE_LOOP)
    start, end = recorded.get("start_unix_s"), recorded.get("end_unix_s")
    if not (finite(start) and finite(end)):
        raise ValueError("No reliable active-loop boundaries (setup-only/incomplete episode)")
    if not end > start:
        raise ValueError("Invalid active-loop interval")
    return start, end


def active_timeline(run_dir):
    run_dir = Path(run_dir)
    trace = read_rows(run_dir / TRACE, _TIMELINE_EVENTS)
    life = read_rows(run_dir / LIFECYCLE)
    start, end = active_interval(run_dir)
    alignment = recording_origin(run_dir)
    begin = start - alignment["recording_start_unix_s"]
    finish = end - alignment["recording_start_unix_s"]
    if begin < -0.5 or finish <= 0:
        raise ValueError("Active loop is outside recording clock")
    inference = []
    for e in trace:
        if e["event"] == "InferenceStarted":
            inference.append(
                {"decision": e["payload"].get("decision"), "start": e["wall_time_ns"] / 1e9}
            )
    # An action of a list is its decision's by its place in the list, which any other lacks.
    timestamps = {
        kind: {
            (e["payload"].get("decision"), e["payload"].get("action_index")): (
                e["wall_time_ns"] / 1e9
            )
            for e in trace
            if e["event"] == kind
        }
        for kind in ("InferenceCompleted", "ActionProposed", "ActionResolved")
    }
    events = []
    for r in ({**row, **each} for row in life for each in row.get("actions") or [{}]):
        at = r.get("action_resolved_unix_s")
        if not finite(at):
            continue
        action = r.get("action") or {}
        key = (r.get("decision"), r.get("action_index"))
        events.append(
            {
                "decision": r.get("decision"),
                **({"action_index": r["action_index"]} if "action_index" in r else {}),
                "time": at - start,
                "proposed_time": timestamps["ActionProposed"].get(key, at) - start,
                "resolved_time": timestamps["ActionResolved"].get(key, at) - start,
                "status": r.get("status", "unknown"),
                "action": action,
                "text": _in_words(action),
            }
        )
    # The film runs in real time, a streaming episode's records in the world's.
    tempo = read_json(run_dir / ACTIVE_LOOP).get("tempo") or 1.0
    for act in streamed_actions(trace):
        arrived = act["arrived_at"] / tempo
        # One that never ran is shown where it came in.
        ran = act.get("started_at") is not None
        events.append(
            {
                "decision": act["index"],
                "time": act["started_at"] / tempo if ran else arrived,
                "proposed_time": arrived,
                "resolved_time": act["finished_at"] / tempo if ran else arrived,
                "status": act["status"] or "unknown",
                "action": act["action"] or {},
                "text": _in_words(act["action"] or {}),
            }
        )
    spans = [
        {
            "decision": i["decision"],
            "start": max(0, i["start"] - start),
            "end": min(
                end,
                timestamps["InferenceCompleted"].get((i["decision"], None), end),
            )
            - start,
        }
        for i in inference
    ]
    return {
        "start_unix_s": start,
        "trim_start_s": max(0, begin),
        "trim_end_s": finish,
        "alignment": alignment,
        "inferences": spans,
        "events": events,
        "annotation_policy": {
            "action_anchor": "action_resolved_unix_s (dispatch entry, not completion)",
            "preview_lead_s": 0,
            "preview_is_retrospective": False,
            "thinking_end": "InferenceCompleted",
        },
        "note": "Thinking labels denote an outstanding model call, not verified internal reasoning. "
        "Actions are shown from dispatch entry without any preview or time offset. "
        "Token-clock video plays physical active time; its scored horizon remains simulated time.",
    }


def _in_words(action: dict) -> str:
    return json.dumps(
        {"action": action.get("action_type"), **(action.get("parameters") or {})},
        ensure_ascii=False,
    )


def browser_metadata(run_dir):
    """Describe a playback window and overlays without opening an encoder or editing media. Event
    times remain relative to the scored start; clip bounds use MP4 time."""
    try:
        timeline = active_timeline(run_dir)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return {
            "schema": "browser-overlay-v1",
            "state": "unavailable",
            "clip": None,
            "events": [],
            "inferences": [],
            "note": str(exc),
        }
    return {
        "schema": "browser-overlay-v1",
        "state": "ready",
        "clip": {"start_s": timeline["trim_start_s"], "end_s": timeline["trim_end_s"]},
        "timeline_offset_s": timeline["start_unix_s"]
        - timeline["alignment"]["recording_start_unix_s"],
        "events": timeline["events"],
        "inferences": timeline["inferences"],
        "alignment": timeline["alignment"],
        "annotation_policy": timeline["annotation_policy"],
        "note": timeline["note"],
    }


def finalize_video(run_dir):
    """Publish only browser playback metadata; never crop, encode, or replace a video."""
    try:
        if (Path(run_dir) / "video.mp4").is_file():
            metadata = browser_metadata(run_dir)
            write_json(Path(run_dir) / "recording-timeline.json", metadata)
    except Exception as exc:
        write_json(
            Path(run_dir) / "recording-timeline-error.json",
            {
                "error": str(exc),
                "schema": "browser-overlay-v1",
                "original_retained": True,
            },
        )
        print(f"[video] playback metadata unavailable; original retained: {exc}", flush=True)


# Report wall clock
"""Export validated wall-clock results, grouped by configuration and public category."""

from collections import defaultdict as defaultdict


def distribution(values, unit, total):
    return _distribution(
        values, total_decisions=total, unit=unit, source="validated action_lifecycle.jsonl"
    )


_FRAME_COUNTS = ("captured", "pushed", "push_failed", "dropped", "given")


def _streaming_totals(scored) -> dict:
    """A streaming group's counts, summed over its scored tasks' streaming sections
    (summarize_streaming)."""
    sections = [row["streaming"] for row in scored]
    frames, dropped, outcomes, abandoned = Counter(), Counter(), Counter(), Counter()
    arrived = started = 0
    for section in sections:
        frames.update({name: section["frames"][name] for name in _FRAME_COUNTS})
        dropped.update(section["frames"]["dropped_by_reason"])
        arrived += section["actions"]["arrived"]
        outcomes.update(section["actions"]["outcomes"])
        started += section["replies"]["started"]
        abandoned.update(section["replies"]["abandoned"])
    return {
        "frames": {
            **{name: frames[name] for name in _FRAME_COUNTS},
            "dropped_by_reason": dict(sorted(dropped.items())),
        },
        "actions": {"arrived": arrived, "outcomes": dict(sorted(outcomes.items()))},
        "replies": {"started": started, "abandoned": dict(sorted(abandoned.items()))},
    }


def timed_results(evaluation: dict) -> dict:
    """A scored task's row sections of the optional results its evaluation gives (tasks/contract.py):
    ``graded_decisions``, how many decisions have each grade and how long after its window opened
    each was acted on, ``checkpoints``, how many were reached and when, and its ``reward``."""
    sections = {}
    if decisions := evaluation.get("decisions"):
        sections["graded_decisions"] = {
            "grades": {grade: sum(d["grade"] == grade for d in decisions) for grade in GRADES},
            "reaction_s": {
                d["id"]: _rounded(d["acted_at_s"] - d["opens_at_s"])
                for d in decisions
                if d["acted_at_s"] is not None
            },
        }
    if checkpoints := evaluation.get("checkpoints"):
        reached = {c["id"]: c["reached_at_s"] for c in checkpoints if c["reached_at_s"] is not None}
        sections["checkpoints"] = {
            "reached": len(reached),
            "total": len(checkpoints),
            "reached_at_s": reached,
        }
    if "reward" in evaluation:
        sections["reward"] = evaluation["reward"]
    return sections


def grade_totals(rows: list[dict]) -> dict:
    """The ``graded_decisions`` section of a report over scored tasks' rows: how many tasks grade
    their decisions, and the grades summed over them. Empty when none does."""
    graded = [row["graded_decisions"]["grades"] for row in rows if "graded_decisions" in row]
    if not graded:
        return {}
    grades = {grade: sum(counts[grade] for counts in graded) for grade in GRADES}
    return {"graded_decisions": {"tasks": len(graded), "grades": grades}}


def prepare_episode_report(launch: Launch, suite: SuiteManifest, *, results_dir):
    """Record what the run ``launch`` starts must say of itself (evaluation/launch.py), before it
    runs and independently of the resulting summary."""
    from tide.evaluation.config import config_fingerprint, run_config
    from tide.interface import look

    source = suite.source(launch.task, launch.options.language)
    runtime_hash = config_fingerprint(run_config(launch.options, source))
    expected = {
        **run_identity(launch, suite, runtime_config_hash=runtime_hash),
        "interactables_protocol": look.INTERACTABLES_PROTOCOL,
        "agent_name": launch.agent_card.display_name,
    }
    path = Path(results_dir) / "summary.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"runs": [expected]}, indent=2) + "\n")


def finish_episode_report(root, output=None):
    """Validate one episode without repairing or stamping its runner-owned summary."""
    result = report(root)
    destinations = [Path(root) / "report.json"]
    if output:
        destinations.append(Path(output))
    for path in destinations:
        path.parent.mkdir(parents=True, exist_ok=True)
        write_json(path, result)
    print(f"Validated report: {destinations[0]}", flush=True)
    return int(
        not result["groups"]
        or any(group["invalid"] or group["missing"] for group in result["groups"])
    )


def report(root):
    root = Path(root)
    groups = defaultdict(list)
    for cell_path in sorted(root.glob("*/summary.json")):
        cell = json.loads(cell_path.read_text())
        for expected in cell["runs"]:
            path = cell_path.parent / expected["task_id"].replace("/", "_") / SUMMARY
            identity = {field: value for field, value in expected.items() if field != "task_id"}
            row = {
                "task_id": expected["task_id"],
                "summary": str(path),
                "status": "missing",
                "outcome": "error",
                "error_category": "runner",
                "error_reason": "missing_result",
            }
            if path.is_file():
                row["status"] = "invalid"
                try:
                    summary = json.loads(path.read_text())
                    row.update(episode_outcome(summary))
                    # The agent's usage, read from its own file (records/usage.py).
                    row["usage"] = summary.get("usage")
                    if not summary_ok(path, expected):
                        raise ValueError("Unscored result or identity mismatch")
                    streaming = expected["options"]["interaction_mode"] == "streaming"
                    if streaming:
                        # A streaming episode has no turns, so it writes no decision lifecycle
                        # (runner.py run_stream): its run summary's streaming section stands in,
                        # which must be the one its own trace, checked above, gives.
                        section = summary["streaming"]
                        trace = summary["episode_trace"]
                        if section != summarize_streaming(path.parent / trace["artifact"]):
                            raise ValueError("Streaming section does not match the episode trace")
                        records = []
                    else:
                        # A run that made no decision wrote no lifecycle; read it as the run's
                        # own metrics did (summarize_run_metrics).
                        records = lifecycle_records(path.parent / LIFECYCLE)
                    if len(records) != summary["decisions"] or len(
                        {r["decision"] for r in records}
                    ) != len(records):
                        raise ValueError("Decision count mismatch")
                    tokens = [record.get("clock_output_tokens") for record in records]
                    if any(
                        value is not None and (type(value) is not int or value < 0)
                        for value in tokens
                    ):
                        raise ValueError("Invalid charged-token value")
                    known = [value for value in tokens if value is not None]
                    accounting = summary.get("token_accounting") or {}
                    # A decision the kernel gave up on has no lifecycle record, and its response
                    # no place in the reported decisions' subtotal (clock.py TokenAccounting),
                    # whose responses are then the lifecycle's records.
                    reported = accounting.get("reported_decisions", accounting)
                    counts = (reported.get("counts") or {}).get("clock_output_tokens", {})
                    complete = bool(tokens and len(known) == len(tokens))
                    if (
                        (reported is not accounting and reported["responses"] != len(records))
                        or counts.get("responses_with_count", 0) != len(known)
                        or (known and sum(known) != counts.get("known_total", counts.get("total")))
                        or (not known and counts.get("known_total") not in (None, 0))
                        or (counts.get("complete", False) != complete)
                        or (complete and sum(known) != counts.get("total"))
                    ):
                        raise ValueError("Charged-token accounting mismatch")
                    row.update(
                        status="scored",
                        solved=summary["solved"],
                        decisions=len(records),
                        world_time_s=summary.get("world_time_s"),
                        # Exclude partially recorded tasks from pooled token distributions.
                        charged_tokens=known if len(known) == len(tokens) else [],
                        charged_tokens_complete=complete,
                        **({"streaming": section} if streaming else {}),
                        **timed_results(summary["verification"]),
                    )
                except (OSError, ValueError, KeyError, TypeError) as exc:
                    row["error"] = str(exc)
                    if row["outcome"] != "error":
                        # A summary that fails validation is never scored, whatever it claims.
                        row.update(
                            outcome="error",
                            error_category="evaluator",
                            error_reason="result_validation_failed",
                        )
            groups[json.dumps(identity, sort_keys=True)].append(row)
    # Outside any episode: over finished runs, after runner main() has returned.
    output = {"snapshot_utc": datetime.now(timezone.utc).isoformat(), "groups": []}  # noqa: TID251
    for identity_json, rows in groups.items():
        identity = json.loads(identity_json)
        scored = [row for row in rows if row["status"] == "scored"]
        passed = sum(row["solved"] for row in scored)
        tokens = [value for row in scored for value in row["charged_tokens"]]
        total_decisions = sum(row["decisions"] for row in scored)
        token_distribution = distribution(tokens, "tokens", total_decisions)
        token_distribution["budget_relative_bins"] = (
            "not_applicable_wall_clock"
            if identity["options"]["clock"] == "wall"
            else "absolute_token_counts"
        )
        token_distribution["bins"] = []
        for lower, upper in ((-1, 64), (64, 128), (128, 256), (256, 512), (512, float("inf"))):
            count = sum(lower < value <= upper for value in tokens)
            token_distribution["bins"].append(
                {
                    "range": f"{max(0, lower + 1)}..{upper}",
                    "count": count,
                    "percentage": 100 * count / len(tokens) if tokens else None,
                }
            )
        output["groups"].append(
            {
                **identity,
                "expected": len(rows),
                "scored": len(scored),
                "passed": passed,
                # Errored and missing runs count as unsolved.
                "success_percentage": 100 * passed / len(rows) if rows else None,
                "outcomes": {
                    name: sum(row["outcome"] == name for row in rows) for name in OUTCOMES
                },
                "error_reasons": dict(
                    sorted(
                        Counter(
                            row["error_reason"] for row in rows if row["outcome"] == "error"
                        ).items()
                    )
                ),
                "invalid": sum(row["status"] == "invalid" for row in rows),
                "missing": sum(row["status"] == "missing" for row in rows),
                "partial": len(scored) != len(rows),
                "charged_tokens": token_distribution,
                "usage": usage_totals([row["usage"] for row in scored if row.get("usage")]),
                **grade_totals(scored),
                **(
                    {"streaming": _streaming_totals(scored)}
                    if identity["options"]["interaction_mode"] == "streaming"
                    else {}
                ),
                "tasks": rows,
            }
        )
    launch_path = root / LAUNCH_FILE
    if launch_path.is_file():
        launch = json.loads(launch_path.read_text())
        output["integration"] = {
            "agent_id": AgentCard.model_validate(launch["agent"]["card"]).id,
            "configuration_sha256": configuration_sha256(launch),
        }
    return output


import os
import threading
import uuid
from tide.clock import Clock
from tide.entity.records import (
    EPISODE_TRACE_SCHEMA,
    GENESIS_HASH,
    _jsonable,
    canonical_json_bytes,
    canonical_sha256,
)


class EpisodeTrace:
    """Thread-safe JSONL writer with monotonic sequence numbers and a SHA-256 hash chain.

    A trace is one episode's: it opens no file that is there already. Each record's wall and
    monotonic times are read on ``clock``, the episode's operational clock.
    """

    def __init__(
        self,
        path: str | Path,
        *,
        clock: Clock,
        run_id: str | None = None,
        attempt_id: str | None = None,
    ):
        self.path = Path(path)
        self.clock = clock
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.run_id = run_id
        self.attempt_id = attempt_id or uuid.uuid4().hex
        self._lock = threading.Lock()
        self._closed = False
        self._sequence, self._head_hash = 0, GENESIS_HASH
        self._fd = os.open(self.path, os.O_APPEND | os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)

    def emit(self, event: TraceEvent | str, payload: dict | None = None, **fields) -> dict:
        event_name = event.value if isinstance(event, TraceEvent) else str(event)
        with self._lock:
            if self._closed:
                raise RuntimeError("episode trace is closed")
            record = {
                "schema": EPISODE_TRACE_SCHEMA,
                "sequence": self._sequence + 1,
                "event_id": uuid.uuid4().hex,
                "event": event_name,
                "run_id": self.run_id,
                "attempt_id": self.attempt_id,
                "wall_time_ns": self.clock.time_ns(),
                "monotonic_ns": self.clock.monotonic_ns(),
                "previous_event_sha256": self._head_hash,
                "payload": _jsonable(payload or {}),
                **_jsonable(fields),
            }
            record["event_sha256"] = canonical_sha256(record)
            encoded = canonical_json_bytes(record) + b"\n"
            # Append under the process-local lock to prevent event interleaving. The events stay in
            # the page cache, which a killed process leaves behind, until the episode is over: on a
            # busy disk an fsync takes seconds, which the world would not wait for. close() always
            # fsyncs the canonical audit trail.
            remaining = memoryview(encoded)
            while remaining:
                written = os.write(self._fd, remaining)
                if written <= 0:
                    raise OSError("episode trace append made no progress")
                remaining = remaining[written:]
            self._sequence = record["sequence"]
            self._head_hash = record["event_sha256"]
            return record

    def describe(self) -> dict:
        with self._lock:
            return {
                "schema": EPISODE_TRACE_SCHEMA,
                "artifact": self.path.name,
                "attempt_id": self.attempt_id,
                "event_count": self._sequence,
                "attempt_event_count": self._sequence,
                "head_event_sha256": self._head_hash,
            }

    def checkpoint(self) -> None:
        """Durably flush all events written so far without closing the append-only stream."""
        with self._lock:
            if self._closed:
                raise RuntimeError("episode trace is closed")
            os.fsync(self._fd)

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            os.fsync(self._fd)
            os.close(self._fd)
            self._closed = True

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()
