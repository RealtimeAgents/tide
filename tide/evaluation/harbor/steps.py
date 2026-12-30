"""What an agent did in an episode, as the steps of Harbor's trajectory (ATIF): each look with the
picture it gave, and each action with what came of it.

A turn-based episode has its looks in the trace and its decisions in the action lifecycle. A
streaming one has no decisions: the kernel's records in the trace have its looks and its actions.
Every time shown is real time, at which the record was written, on every clock and at every tempo.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

from PIL import Image

from tide.evaluation.records.run_records import LIFECYCLE, TRACE, read_rows, streamed_actions
from tide.evaluation.records.model_calls import total
from tide.evaluation.records.usage import InvalidUsage, by_decision, read_usage

# A picture is kept small: at most 1280 x 720 in WebP, 10 to 40 KB for games and web pages whose
# frames have some 500 KB, so that a trial of 300 looks grows by 3 to 12 MB.
PICTURE_SIZE, PICTURE_QUALITY = (1280, 720), 60


def episode_steps(run_dir: Path, logs_dir: Path, *, streaming: bool, said: list[dict]) -> list:
    """The steps after the task's instruction, without their numbers. ``said`` is what the user said
    in the middle of the task (the run summary's user_messages). The pictures are written to
    ``logs_dir``'s images/; a look whose frame the run directory does not have shows none."""
    trace = read_rows(run_dir / TRACE)
    if streaming:
        steps = list(_stream(trace, said))
    else:
        lifecycle = read_rows(run_dir / LIFECYCLE)
        steps = list(_turns(trace, lifecycle, _usage(run_dir, lifecycle), said))
    pictures = _pictures(
        run_dir / "frames",
        logs_dir / "images",
        {step["extra"].get("screenshot_sha256") for step in steps},
    )
    for step in steps:
        if name := pictures.get(step["extra"].get("screenshot_sha256")):
            image = {"media_type": "image/webp", "path": f"images/{name}"}
            text = {"type": "text", "text": step["message"]}
            step["message"] = [text, {"type": "image", "source": image}]
    return steps


def _turns(trace, lifecycle, usage, said) -> Iterator[dict]:
    """A look and what the agent decided on it. The last look may have no decision: the episode ended
    before the agent answered, or gave up on it."""
    looks = {
        event["payload"]["decision"]: event
        for event in trace
        if event["event"] == "ObservationCaptured"
    }
    decided = {row["decision"]: row for row in lifecycle}
    decisions = sorted(looks.keys() | decided.keys())
    for decision in decisions:
        yield from _spoken(message for message in said if message["decision"] == decision)
        if decision in looks:
            seen = looks[decision]["payload"]
            earlier = len(seen.get("earlier", ()))
            yield _look(
                looks[decision],
                f"Look {decision}: frame {seen['observation_id']}"
                + (f" and {earlier} earlier" if earlier else ""),
                seen["observation_id"],
                seen["screenshot_sha256"],
            )
        if decision in decided:
            row = decided[decision]
            listed = row.get("actions") or [row]
            tokens = (row.get("token_accounting") or {}).get("provider_output_tokens")
            yield _acts(
                row["action_resolved_unix_s"],
                [(f"gui-{decision}-{number}", act) for number, act in enumerate(listed, 1)],
                {
                    "decision": decision,
                    "observation_id": row["observation_id"],
                    "model_latency_s": row.get("model_latency_s"),
                    "frame_age_at_action_s": row.get("frame_age_at_action_s"),
                    # Kept out of Harbor's step metrics: scores on the wall clock do not depend on
                    # it, and Harbor would show a total of the known part.
                    "provider_tokens": {"provider_output_tokens": tokens},
                    "usage": usage.get(str(decision)),
                },
            )
    yield from _spoken(
        message
        for message in said
        if message["said_at_s"] is not None and message["decision"] not in decisions
    )


def _stream(trace, said) -> Iterator[dict]:
    """The looks and the actions as they came. An action names the frame it was aimed at, by the
    number of its push; a look that no action names shows no picture, as an agent may take hundreds."""
    records = [
        (event, event["payload"]["kind"], event["payload"]["data"])
        for event in trace
        if event["event"] == "KernelRecord"
    ]
    pushed = [
        d["observation_id"] for _, kind, d in records if kind == "FramePushed" and not d["error"]
    ]
    digests = {
        d["observation_id"]: d["fingerprint"][2]
        for _, kind, d in records
        if kind == "FrameCaptured" and not d["error"]
    }
    acts = {act["call_id"]: act for act in streamed_actions(trace)}
    aimed = {
        call_id: pushed[act["frame"] - 1]
        for call_id, act in acts.items()
        if act["frame"] is not None
    }
    shown = {frame: digests.get(frame) for frame in aimed.values()}
    unsaid = [message for message in said if message["said_at_s"] is not None]
    unsaid.sort(key=lambda m: m["received_at_s"] or m["said_at_s"])
    for event, kind, data in records:
        if kind not in ("FrameGiven", "ActionArrived"):
            continue
        at = data["given_at"] if kind == "FrameGiven" else data["arrived_at"]
        while unsaid and (unsaid[0]["received_at_s"] or unsaid[0]["said_at_s"]) <= at:
            yield from _spoken([unsaid.pop(0)])
        if kind == "FrameGiven":
            frame = data["observation_id"]
            yield _look(
                event,
                f"Look at {at:.2f} s: frame {frame}, {data['frame_age_s']:.2f} s old",
                frame,
                shown.get(frame),
            )
        else:
            call_id = data["call_id"]
            yield _acts(
                event["wall_time_ns"] / 1e9,
                [(call_id, acts[call_id])],
                {"observation_id": aimed.get(call_id), "frame_age_s": data["frame_age_s"]},
            )
    yield from _spoken(unsaid)


def _look(event: dict, text: str, observation_id: str, digest: str | None) -> dict:
    return {
        "source": "user",
        "timestamp": _timestamp(event["wall_time_ns"] / 1e9),
        "message": text,
        "extra": {"observation_id": observation_id, "screenshot_sha256": digest},
    }


# What a result says of an action, of the fields its record has.
_RESULT = (
    "status", "detail", "arrived_at", "started_at", "finished_at", "superseded_by",
    "action_clock_position", "action_arrived_unix_s", "action_resolved_unix_s",
    "terminal_after_action", "execution_result", "coordinate_trace",
)  # fmt: skip


def _acts(at: float, acts: list[tuple[str, dict]], extra: dict) -> dict:
    """An agent's step of one or several actions, each with its call and its result."""
    calls, results, lines = [], [], []
    for call_id, act in acts:
        action, status = act["action"], act["status"] or "no outcome recorded"
        words = (
            f"{action['action_type']} {json.dumps(action['parameters'])}" if action else "nothing"
        )
        lines.append(f"{words}: {status}")
        if action:
            calls.append(
                {"tool_call_id": call_id, "function_name": "gui_action", "arguments": action}
            )
        content = {key: act[key] for key in _RESULT if act.get(key) not in (None, "")}
        results.append(
            {
                "source_call_id": call_id if action else None,
                "content": json.dumps(content, ensure_ascii=False),
            }
        )
    return {
        "source": "agent",
        "timestamp": _timestamp(at),
        "message": "\n".join(lines),
        "tool_calls": calls or None,
        "observation": {"results": results},
        "extra": extra,
    }


def _spoken(messages) -> Iterator[dict]:
    """What the user said, before the look that brought it."""
    for message in messages:
        received = message["received_at_s"]
        heard = "never received" if received is None else f"received at {received:.1f} s"
        yield {
            "source": "user",
            "message": f"The user says at {message['said_at_s']:.1f} s ({heard}): "
            + message["text"],
            "extra": {"user_message": message},
        }


def _usage(run_dir: Path, lifecycle: list[dict]) -> dict[str, dict]:
    """What the calls of the agent's model used, by the decision they came to."""
    decisions = {row["action_id"]: str(row["decision"]) for row in lifecycle if "action_id" in row}
    try:
        calls = read_usage(run_dir)[0] or []
    except InvalidUsage:  # the run summary's usage section says why
        return {}
    return {decision: total(of) for decision, of in by_decision(calls, decisions).items()}


def _pictures(frames: Path, images: Path, wanted: set) -> dict[str, str]:
    """Write a small picture of each frame whose digest is ``wanted``; their names, by digest. Frames
    are matched by digest because their numbers are the captures', not the looks'."""
    images.mkdir(parents=True, exist_ok=True)

    def digest(frame: Path) -> str:
        return hashlib.sha256(frame.read_bytes()).hexdigest()

    def shrink(frame: Path) -> str:
        with Image.open(frame) as small:
            small.thumbnail(PICTURE_SIZE)
            small.save(images / f"{frame.stem}.webp", quality=PICTURE_QUALITY)
        return f"{frame.stem}.webp"

    sources = sorted(frames.glob("*.jpeg"))
    with ThreadPoolExecutor() as pool:
        # Of frames that look the same, one is kept.
        kept = {d: f for d, f in zip(pool.map(digest, sources), sources) if d in wanted}
        return dict(zip(kept, pool.map(shrink, kept.values())))


def _timestamp(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, tz=UTC).isoformat()
