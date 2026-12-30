"""A run directory's records: which file holds what, which rows of them go together, and how
strictly each reader takes them.

runner.main() leaves an episode's records side by side in its run directory; an episode's ATIF
export keeps copies under the same names (harbor/viewer.py export_episode).

Scoring reads the decision lifecycle strictly, a line that is not a whole object failing a run's
metrics and its report, and counts a trace only once its hash chain verifies against what the run
summary declares. Everything else reads leniently: a writer killed mid-line leaves an incomplete
final line, which is skipped, and a record the run never wrote reads as empty.
"""

import json
import os
import uuid
from pathlib import Path

from tide.entity.records import EPISODE_TRACE_SCHEMA
from tide.entity.records import TraceEvent
from tide.entity.records import validate_episode_trace

SUMMARY = "run_summary.json"
TRACE = "episode_trace.jsonl"
LIFECYCLE = "action_lifecycle.jsonl"
ACTIVE_LOOP = "active-loop.json"
RECORDING_TIMING = "recording-timing.json"


def read_json(path) -> dict:
    """A JSON record, or {} when the run did not write it."""
    return json.loads(Path(path).read_text()) if Path(path).is_file() else {}


def write_json(path, value) -> None:
    """Write a JSON record at once: whoever reads it, also after a writer that was killed, finds the
    old one or the new one whole."""
    path = Path(path)
    # A name of its own: two runs may write the same file.
    pending = path.with_name(f"{path.name}.pending.{uuid.uuid4().hex}")
    try:
        with pending.open("w") as handle:
            json.dump(value, handle, indent=2, default=str)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        pending.replace(path)
    finally:
        pending.unlink(missing_ok=True)


def read_rows(path, events=None) -> list:
    """A JSONL record's rows, those of ``events`` only when given; none without the file. A writer
    killed mid-line leaves an incomplete final line, which is skipped; an incomplete line with
    another after it fails."""
    if not Path(path).is_file():
        return []
    result = []
    with Path(path).open() as handle:
        for line in handle:
            try:
                value = json.loads(line)
            except json.JSONDecodeError:
                if handle.read().strip():
                    raise
                break
            if events is None or value.get("event") in events:
                result.append(value)
    return result


def streamed_actions(trace) -> list[dict]:
    """The actions of a streaming episode in the order they arrived, from the rows of its trace: each
    as it arrived, and over that what came of it (kernel/streaming.py ActionArrived, ActionResolved).
    Their times are the world's seconds since the episode's start. ``status`` is None where no outcome
    is recorded. None of these for a turn-based episode, whose actions are lifecycle records."""
    records = [event["payload"] for event in trace if event["event"] == "KernelRecord"]
    came = {r["data"]["call_id"]: r["data"] for r in records if r["kind"] == "ActionResolved"}
    return [
        {**r["data"], "status": r["data"]["rejection"], **came.get(r["data"]["call_id"], {})}
        for r in records
        if r["kind"] == "ActionArrived"
    ]


def lifecycle_records(path) -> list[dict]:
    """The decision lifecycle as scoring reads it, one object per line, every line whole. A run
    that made no decision wrote no lifecycle: the sandbox creates the file with the first record
    (sandbox/actions.py record_lifecycle)."""
    path = Path(path)
    if not path.is_file():
        return []
    records = []
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            record = json.loads(line)
            if not isinstance(record, dict):
                raise ValueError(f"{path}:{line_number}: lifecycle record is not an object")
            records.append(record)
    return records


def trace_matches_summary(run_dir, declared) -> bool:
    """Whether the episode trace a run summary declares (``declared``, EpisodeTrace.describe) is
    a whole, scored episode's: a file of ``run_dir`` whose hash chain verifies, with the declared
    record count and head, that ends with EpisodeFinished after a frozen snapshot and a score."""
    if not isinstance(declared, dict) or declared.get("schema") != EPISODE_TRACE_SCHEMA:
        return False
    artifact = declared.get("artifact")
    if not isinstance(artifact, str) or not artifact or Path(artifact).name != artifact:
        return False
    try:
        verified = validate_episode_trace(Path(run_dir) / artifact)
    except Exception:
        return False
    required = {
        TraceEvent.SNAPSHOT_FROZEN.value,
        TraceEvent.SCORE_PRODUCED.value,
        TraceEvent.EPISODE_FINISHED.value,
    }
    return (
        verified["event_count"] == declared.get("event_count")
        and verified["head_event_sha256"] == declared.get("head_event_sha256")
        and verified["last_event"] == TraceEvent.EPISODE_FINISHED.value
        and required.issubset(verified["events"])
    )
