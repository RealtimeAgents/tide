"""Grade a harness-produced local report.

Only a verified, solved episode earns reward 1, and any error earns 0. Every other outcome earns 0 too,
unless the task's evaluation gives a reward of its own, as a task folder does with the share of its
sentences done. The recorded outcome and error reason keep errors distinguishable from model failures.

Harbor's environment copies this file whole into each trial as /tests/verify.py
(evaluation/harbor/integration.py run_benchmark), which the task's tests/test.sh, or tide's own where
that is empty, runs with the sandbox image's python3 (Ubuntu 22.04.5: Python 3.10.12): it imports only
the standard library and keeps to Python 3.10. The host grades a job's reports again with the same verify (evaluation/harbor/verdict.py).
"""

import json
import sys
from pathlib import Path

# The version of the files that tide keeps of a trial, as a whole: evaluation.json, which has it, events.jsonl
# and usage.jsonl. Raise it when a reader has to know that they changed; one without it is from before tide's
# first release (verdict.py kept_evaluation).
SCHEMA_VERSION = 1


def verify(report, expected, request):
    if request.get("task") != expected:
        raise ValueError("Trial identity mismatch")
    integration = report.get("integration", {})
    if integration.get("agent_id") != request["agent_id"] or not integration.get(
        "configuration_sha256"
    ):
        raise ValueError("Report integration identity mismatch")
    if integration["configuration_sha256"] != request["configuration_sha256"]:
        raise ValueError("Agent configuration changed after resolution")
    groups = report.get("groups", [])
    rows = [row for group in groups for row in group.get("tasks", [])]
    if (
        len(groups) != 1
        or len(rows) != 1
        or rows[0].get("status") != "scored"
        or rows[0].get("task_id") != expected["task_id"]
        or type(rows[0].get("solved")) is not bool
        or rows[0].get("outcome") not in ("pass", "fail", "timeout")
        or (rows[0]["outcome"] == "pass") is not rows[0]["solved"]
    ):
        raise ValueError("Missing, duplicate, invalid or unscored task")
    group = groups[0]
    # Whatever was asked of the trial, by the names the run gives it (records/reporting.py
    # run_identity): the suite, tide's version, the run options.
    for name, value in expected.items():
        if name != "task_id" and group.get(name) != value:
            raise ValueError(f"Report {name} mismatch: {group.get(name)!r}, not {value!r}")
    if (
        group.get("expected") != 1
        or group.get("scored") != 1
        or group.get("invalid") != 0
        or group.get("missing") != 0
        or group.get("partial") is not False
        or not group.get("runtime_config_hash")
    ):
        raise ValueError("Report completeness mismatch")
    return {"reward": float(rows[0].get("reward", rows[0]["solved"]))}


def timed_result_lines(row):
    """A line for each optional result the task's evaluation gave (records/reporting.py
    timed_results), for the people who read the verifier's output and the viewer."""
    lines = []
    if "graded_decisions" in row:
        grades = row["graded_decisions"]["grades"]
        lines.append("decisions: " + ", ".join(f"{n} {grade}" for grade, n in grades.items()))
    if "checkpoints" in row:
        lines.append("checkpoints: {reached} of {total} reached".format(**row["checkpoints"]))
    return lines


def main(root="/"):
    """Grade the trial whose files are under root: / in the trial, a trial directory in tests."""
    root = Path(root)
    output = root / "logs/verifier/reward.json"
    details = output.with_name("evaluation.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.unlink(missing_ok=True)
    details.unlink(missing_ok=True)
    # Scoring details live with the verifier output; the reward alone stays authoritative.
    # outcome is pass, fail, timeout or error; only a verified pass earns reward 1.
    record = {
        "schema_version": SCHEMA_VERSION,
        "reward": None,
        "outcome": "error",
        "error_category": "infrastructure",
        "error_reason": "missing_report",
        "error": None,
        "evaluation": None,
    }
    try:
        record["evaluation"] = json.loads(
            (root / "logs/agent/benchmark/evaluation.json").read_text()
        ).get("evaluation")
    except (OSError, ValueError, AttributeError):
        pass
    try:
        report = json.loads((root / "workspace/report.json").read_text())
        rows = [row for group in report.get("groups", []) for row in group.get("tasks", [])]
        if len(rows) == 1:
            for key in ("outcome", "error_category", "error_reason"):
                record[key] = rows[0].get(key)
        expected = json.loads((root / "tests/task.json").read_text())
        request = json.loads((root / "workspace/request.json").read_text())
        reward = verify(report, expected, request)
        if lines := timed_result_lines(rows[0]):
            record["timed_results"] = lines
    except Exception as exc:
        # An error is scored as a failure.
        record["error"] = f"{type(exc).__name__}: {exc}"
        if record["outcome"] != "error":
            record.update(
                outcome="error",
                error_category="evaluator",
                error_reason="report_verification_failed",
            )
        reward = {"reward": 0.0}
    record["reward"] = reward["reward"]
    details.write_text(json.dumps(record, indent=2) + "\n")
    output.write_text(json.dumps(reward) + "\n")
    reason = f" ({record['error_reason']})" if record["outcome"] == "error" else ""
    print(f"{record['outcome']}{reason}: reward={reward['reward']} (details: evaluation.json)")
    for line in record.get("timed_results", ()):
        print(line)


if __name__ == "__main__":
    # tests/test.sh passes no root.
    main(*sys.argv[1:])
