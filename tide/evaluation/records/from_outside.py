"""What an episode of an agent that connects to tide keeps under the names that a finished product's trial has
(direct/course.py), by which a package takes it (evaluation/package.py):

    events.jsonl       what the task noted (tasks/conversation.py), or of an installed bench, whose tasks note
                       none, what the user said; and the agent's clicks, keys and turns of the wheel among it
    usage.jsonl        its model's calls (model_calls.py), when it told of any (usage.py)
    adapter/agent.yaml its card and the command that starts it, and none of its code: ``source`` says where that is
    agent.log          what it printed
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Iterator
from pathlib import Path

import yaml

from tide.direct.course import add_inputs
from tide.evaluation.agents import PROGRAM
from tide.evaluation.records.model_calls import CALLS, since
from tide.evaluation.records.run_records import (
    ACTIVE_LOOP,
    LIFECYCLE,
    SUMMARY,
    TRACE,
    lifecycle_records,
    read_json,
    read_rows,
    streamed_actions,
)
from tide.evaluation.records.usage import InvalidUsage, read_usage
from tide.interface.agent_card import AgentCard
from tide.tasks.conversation import EVENTS

ADAPTER, LOG = "adapter", "agent.log"
# The actions that press or turn something, by what a product's episode notes of the same.
_INPUTS = {
    **dict.fromkeys(
        ("click", "right_click", "double_click", "triple_click", "mouse_down", "drag"), "click"
    ),
    **dict.fromkeys(("key", "hold_key", "key_down", "type"), "key"),
    "scroll": "wheel",
}


def keep(run_dir: Path, folder: Path, card: AgentCard, command: str | None) -> None:
    """Put all but the calls into ``folder``, from what the episode left in ``run_dir``."""
    if (run_dir / EVENTS).is_file():
        shutil.copyfile(run_dir / EVENTS, folder / EVENTS)
    else:
        lines = "".join(json.dumps(event) + "\n" for event in _said(read_json(run_dir / SUMMARY)))
        (folder / EVENTS).write_text(lines, encoding="utf-8")
    add_inputs(folder / EVENTS, list(_inputs(run_dir)))
    if (run_dir / LOG).is_file():
        shutil.copyfile(run_dir / LOG, folder / LOG)
    said = card.model_dump(mode="json", exclude_defaults=True)
    if command is not None:
        said["command"] = command
    (folder / ADAPTER).mkdir(exist_ok=True)
    (folder / ADAPTER / PROGRAM).write_text(
        yaml.safe_dump(said, sort_keys=False, allow_unicode=True), encoding="utf-8"
    )


def _said(summary: dict) -> Iterator[dict]:
    """What the user said in an episode of an installed bench: its task, and what they told the agent later."""
    if text := summary.get("task_description"):
        yield {"at_s": 0.0, "kind": "said", "id": "task", "text": text}
    for number, message in enumerate(summary.get("user_messages") or [], start=1):
        if (at := message["said_at_s"]) is not None:
            yield {"at_s": at, "kind": "said", "id": f"message-{number}", "text": message["text"]}


def _inputs(run_dir: Path) -> Iterator[tuple[float, str]]:
    """When each action that was carried out pressed or turned something, in seconds since the first sentence,
    and what."""
    for one, at in actions(run_dir):
        kind = _INPUTS.get((one.get("action") or {}).get("action_type"))
        if one.get("status") == "applied" and kind:
            yield at, kind


def actions(run_dir: Path) -> Iterator[tuple[dict, float]]:
    """The records of what the agent answered in the episode ``run_dir``, or in the copy of its records that a trial
    keeps, each with when it was dealt with, in seconds since the first sentence. Its ``status`` says how."""
    if not (loop := read_json(run_dir / ACTIVE_LOOP)):
        return  # the runner was killed before it noted when the first sentence was said
    # Streamed ones are in the world's seconds, which the user's clock is not when the world has a tempo.
    streamed = streamed_actions(read_rows(run_dir / TRACE, {"KernelRecord"}))
    done = [(one, one.get("started_at"), loop.get("tempo") or 1.0) for one in streamed]
    for row in lifecycle_records(run_dir / LIFECYCLE):
        for one in ({**row, **each} for each in row.get("actions") or [{}]):
            done.append((one, one["action_resolved_unix_s"] - loop["start_unix_s"], 1.0))
    for one, at, tempo in done:
        if at is not None:
            yield one, at / tempo


def keep_calls(run_dir: Path, folder: Path, card: AgentCard) -> None:
    """Put the calls that the agent told of into ``folder``, each at its time since the first sentence when it said
    one. Those that name no other model are of its main one. Of a file that cannot be read there is nothing: the run
    summary says why."""
    try:
        calls, _ = read_usage(run_dir)
    except InvalidUsage:
        return
    if not calls:
        return
    main = card.main_model
    model = {} if main is None else {"model": main.model, "effort": main.reasoning_effort}
    model = {name: value for name, value in model.items() if value is not None}
    of_main = {None, model.get("model")}
    named = [
        model | call
        if call.keys() != {"cost_usd"}
        and call.get("model") in of_main  # not what all cost together
        else call
        for call in calls
    ]
    began = read_json(run_dir / ACTIVE_LOOP).get("start_unix_s")
    if began is None:  # it never did
        named = [{name: value for name, value in call.items() if name != "at"} for call in named]
    lines = "".join(json.dumps(call) + "\n" for call in since(named, began or 0.0))
    (folder / CALLS).write_text(lines, encoding="utf-8")
