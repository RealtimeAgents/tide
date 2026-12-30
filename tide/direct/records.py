"""An episode's results in the files tide's other trials have, so that ``tide view`` and the reports
show both alike: the verdict (evaluation/harbor/verifier.py), Harbor's trajectory and the recording
with what was said over it (evaluation/harbor/viewer.py).
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

from harbor.models.trajectories import Trajectory

from tide.evaluation.harbor.verifier import SCHEMA_VERSION, timed_result_lines
from tide.evaluation.records.model_calls import CALLS
from tide.evaluation.records.reporting import timed_results
from tide.evaluation.records.run_records import read_rows
from tide.interface.agent_card import AgentCard
from tide.tasks.conversation import EVENTS, on_record


def write_verdict(folder: Path, evaluation: dict) -> float:
    """verifier/reward.json and evaluation.json; returns the reward: the share of the sentences that
    were done, of those the user said. The outcome is ``pass`` when all were, without a fault."""
    reward = float(evaluation["progress"])
    evaluation = on_record(evaluation)
    record = {
        "schema_version": SCHEMA_VERSION,
        "reward": reward,
        "outcome": "pass" if evaluation["solved"] else "fail",
        "error_category": None,
        "error_reason": None,
        "error": None,
        "evaluation": evaluation,
        "timed_results": timed_result_lines(timed_results(evaluation)),
    }
    folder.mkdir(parents=True, exist_ok=True)
    _write(folder / "evaluation.json", record)
    _write(folder / "reward.json", {"reward": reward})
    return reward


def write_trajectory(
    folder: Path, evaluation: dict, card: AgentCard, began: float, used: dict | None = None
) -> None:
    """agent/trajectory.json, in Harbor's own form: what the user said and what came of it, each click, key and turn
    of the wheel and each call of the model, which the ``folder`` has in its records; and what the model ``used``
    in all. Which call made it click nobody knows, so every one of them is a step of its own."""
    happened = [*_talk(evaluation), *_calls(folder), *_inputs(folder)]
    happened.sort(key=lambda one: one[0])  # what comes at the same time stays in this order
    model = card.main_model.model if card.main_model else None
    trajectory = Trajectory.model_validate(
        {
            "schema_version": "ATIF-v1.8",
            "session_id": folder.parent.name,
            "agent": {"name": card.name, "version": card.version, "model_name": model},
            "steps": [
                {
                    "step_id": number,
                    "timestamp": datetime.fromtimestamp(began + at_s, tz=UTC).isoformat(),
                    **step,
                    "extra": {"at_s": at_s},
                }
                for number, (at_s, step) in enumerate(happened, start=1)
            ],
            "final_metrics": {
                "total_prompt_tokens": used.get("input_tokens"),
                "total_cached_tokens": used.get("cached_input_tokens"),
                "total_completion_tokens": used.get("output_tokens"),
                "total_cost_usd": used.get("cost_usd"),
            }
            if used
            else None,
            "notes": "What the user said and when the screen showed it done, what the agent pressed, and the calls of "
            "its model. Which call led to which press is not known, nor when a call was made that is only in the "
            "totals. at_s: seconds since the first sentence.",
        }
    )
    _write(folder / "trajectory.json", trajectory.to_json_dict())


def _talk(evaluation: dict) -> Iterator[tuple[float, dict]]:
    """What was said and asked, and what came of it: each at its second, as a step."""
    for step in on_record(evaluation)["steps"]:
        if "said_at_s" not in step:
            continue
        yield step["said_at_s"], {"source": "user", "message": step["text"]}
        for one in step.get("confirmations", ()):
            yield one["asked_at_s"], {"source": "agent", "message": one["question"]}
            if "answer" in one:
                yield one["answered_at_s"], {"source": "user", "message": one["answer"]}
        for one in step.get("goals", ()):
            if "reached_at_s" in one:
                yield one["reached_at_s"], _noted(f"Reached {one['goal']}")
        if "done_at_s" in step:
            late = ", too late" if step["result"] == "missed" else ""
            yield step["done_at_s"], _noted(f"Done after {step['took_s']:.1f} s{late}")
        elif "cut_off_at_s" in step:
            yield step["cut_off_at_s"], _noted("The user said the next one instead")
        else:
            best = f"; the best was {step['best']}" if "best" in step else ""
            yield step["ended_at_s"], _noted(f"Not done: {step['why']}{best}")


def _noted(message: str) -> dict:
    return {"source": "system", "message": message}


def _calls(folder: Path) -> Iterator[tuple[float, dict]]:
    """The calls of its model. One without a time has no place among the steps."""
    for call in read_rows(folder / CALLS):
        if "at_s" in call:
            metrics = {
                "prompt_tokens": call.get("input_tokens"),
                "completion_tokens": call.get("output_tokens"),
                "cached_tokens": call.get("cached_input_tokens"),
                "cost_usd": call.get("cost_usd"),
            }
            yield (
                call["at_s"],
                {
                    "source": "agent",
                    "message": "",
                    "model_name": call.get("model"),
                    "llm_call_count": 1,
                    "metrics": metrics if any(n is not None for n in metrics.values()) else None,
                },
            )


def _inputs(folder: Path) -> Iterator[tuple[float, dict]]:
    """Each click, key and turn of the wheel."""
    inputs = (event for event in read_rows(folder / EVENTS) if event["kind"] == "input")
    for number, event in enumerate(inputs, start=1):
        press = {"tool_call_id": f"input-{number}", "function_name": event["type"], "arguments": {}}
        yield event["at_s"], {"source": "agent", "message": "", "tool_calls": [press]}


def write_recording_metadata(folder: Path, evaluation: dict, *, offset_s: float) -> None:
    """agent/recording-metadata.json for agent/recording.mp4: each sentence is shown from when it
    was said until it was done, one with goals anew after each. ``offset_s``: how far into the film
    the first look was."""
    said = [step for step in evaluation["steps"] if step["said_at_s"] is not None]
    captions = [(step["text"], *times) for step in said for times in _times(step)]
    events = [
        {
            "decision": number,
            "time": begin,
            "resolved_time": end,
            "status": status,
            "text": text,
            "action": {},
        }
        for number, (text, begin, end, status) in enumerate(captions, start=1)
    ]
    _write(
        folder / "recording-metadata.json",
        {
            "schema": "browser-overlay-v1",
            "state": "ready",
            "video_source": "original",
            "clip": {"start_s": 0, "end_s": None},
            "timeline_offset_s": offset_s,
            "events": events,
            "inferences": [],
        },
    )


def _times(step: dict) -> list[tuple[float, float, str]]:
    """From when to when the sentence is shown, and what became of it then."""
    begin = step["said_at_s"]
    if not step["goals"]:
        # Not before it was said, though what it asks for may have been there already.
        return [(begin, max(begin, step["done_at_s"] or 0), _status(step))]
    times = []
    for one in step["goals"]:
        if one["reached_at_s"] is not None:
            times.append((begin, max(begin, one["reached_at_s"]), f"reached {one['goal']}"))
            begin = times[-1][1]
    if step["done_at_s"] is None:
        times.append((begin, step["ended_at_s"], f"over, best {step['best']}"))
    return times


def _status(step: dict) -> str:
    if step["done_at_s"] is not None:
        return "done too late" if step["late"] else "done"
    if step["skipped"]:
        return "skipped"
    if step["failed"]:
        return "stopped by an error"
    return "not handed over" if step["not_handed_over"] else "not done"


def _write(file: Path, value: dict) -> None:
    file.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
