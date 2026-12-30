"""The course of an episode in which somebody plays past tide, on whatever machine (guest.py) and whoever
it is (player.py): the desktop is set up, the player gets ready for it, the conversation is held
(talk.py) while the screen is filmed, and what came of it is written down (records.py)."""

from __future__ import annotations

import json
import math
import time
from collections import Counter
from collections.abc import Sequence
from contextlib import closing
from itertools import zip_longest
from pathlib import Path
from typing import NamedTuple

from tide.direct.guest import Guest
from tide.direct.player import Player
from tide.direct.product import ProductFailed
from tide.direct.records import write_recording_metadata, write_trajectory
from tide.direct.talk import hold
from tide.entity.config import DEFAULT_TASK_SEED
from tide.evaluation.records.model_calls import CALLS, since, total
from tide.sandbox.watch import stood_still
from tide.tasks.conversation import EVENTS, Conversation, EpisodeBroken, Line
from tide.tasks.folder import Task
from tide.tasks.stage import set_stage


class Played(NamedTuple):
    evaluation: dict
    used: dict | None  # by the player's model, and who counted it; None when nobody knows
    began: float  # when the first sentence was said, and the last one over, by time.time()
    ended: float


def play(
    task: Task, guest: Guest, player: Player, folder: Path, *, seed: int = DEFAULT_TASK_SEED
) -> Played:
    """Play ``task`` on the ``guest``, which has started, with a ``player`` who got ready on it. What a
    trial keeps of it goes to ``folder``."""
    with (
        set_stage(task, guest.system(task), player.applications, seed=seed) as stage,
        closing(task.grade(stage)) as grade,
        (folder / EVENTS).open("w", encoding="utf-8") as record,
    ):
        conversation = Conversation(
            task.card.say,
            grade,
            now=time.monotonic,
            aloud=player.aloud,
            gives_up=player.gives_up,
            user=player.user,
            off_clock_s=task.card.off_clock_s,
            record=record,
        )

        def tell(line: Line) -> tuple[float, float] | None:
            left_s = task.card.longest_s - conversation.seconds()
            if line.judged == "once":  # nobody waits for it longer than that
                left_s = min(left_s, line.limit_s)
            return player.hear(line, max(1.0, left_s))

        with (
            player.ready_for(task, guest, conversation),
            guest.allows(player.allows_after_s) as asked,
        ):
            film, load, presses = guest.film(), guest.load(), guest.presses()
            began, first = time.time(), time.monotonic()  # by two clocks
            try:
                evaluation = hold(
                    conversation,
                    tell,
                    midway=player.midway,
                    by_button=player.gives_up is not None,
                )
                ended, pressed = time.time(), presses.end()
                # The time that its events are told in: what the task made ready before is no part of it.
                began, first = began + (conversation.began - first), conversation.began
            finally:
                presses.close()
                loads = load.end()
                film.save(folder / "recording.mp4")
            if stopped := stood_still(loads):
                raise EpisodeBroken(stopped)
            used = keep_calls(player, guest, folder, evaluation, began)
            evaluation["notes"] += [one.note(first) for one in asked]
    every = list(presses.seen)
    seen = without_ours(every, player.pressed_for_them, player.clicked_for_them)
    for name, kind in (("clicks", "click"), ("keys", "key")):
        pressed[name] -= sum(k == kind for _, k in every) - sum(k == kind for _, k in seen)
    inputs = [(at - first, kind) for at, kind in seen]
    add_inputs(folder / EVENTS, inputs)
    note_first_presses(evaluation["steps"], [at for at, _ in inputs])
    write_trajectory(folder, evaluation, player.card, began, used)
    write_recording_metadata(folder, evaluation, offset_s=began - film.started_at)
    evaluation |= {**loads, "presses": pressed}
    if stage.server is not None:  # what its world was made from, when the server says so
        evaluation["seed"] = stage.server.begun.get("seed")
    return Played(evaluation, used, began, ended)


def keep_calls(
    player: Player, guest: Guest, folder: Path, evaluation: dict, began: float
) -> dict | None:
    """Write what the ``player``'s model was asked to usage.jsonl in ``folder``, each call at its time since the
    first sentence, which ``began`` by time.time(); the sum of it. When nobody knows there is no file."""
    try:
        counted = player.model_calls()
    except ProductFailed as error:
        evaluation["notes"].append(str(error))
        return None
    if counted is None:
        return None
    counted_by, calls = counted
    refused = Counter(call["status"] for call in calls if "status" in call)
    for status, times in refused.items():
        evaluation["notes"].append(
            f"Its model's service answered {times} of {len(calls)} calls with HTTP {status}"
        )
    calls = since(calls, began + guest.ahead_s())  # their times are by the guest's clock
    lines = "".join(json.dumps(call) + "\n" for call in calls)
    (folder / CALLS).write_text(lines, encoding="utf-8")
    return {"counted_by": counted_by, **total(calls)}


def without_ours(
    seen: list[tuple[float, str]],
    held: Sequence[tuple[float, float]],
    clicked: Sequence[tuple[float, float]] = (),
) -> list[tuple[float, str]]:
    """What was ``seen`` of clicks, keys and the wheel, without the keys that came while tide ``held`` the
    product's talk key for the user, and without all that came while it ``clicked`` for them."""

    def ours(at: float, spans: Sequence[tuple[float, float]]) -> bool:
        return any(start <= at <= end for start, end in spans)

    return [
        (at, kind)
        for at, kind in seen
        if not (ours(at, clicked) or (kind == "key" and ours(at, held)))
    ]


def add_inputs(file: Path, inputs: list[tuple[float, str]]) -> None:
    """Put the ``inputs``, each a click, a key or a turn of the wheel at so many seconds since the first
    look, among the events of the ``file``. What came before that, while the player was got ready, is
    none of the episode."""
    # Not splitlines, which also ends a line at a separator within a text of the screen.
    lines = file.read_text(encoding="utf-8").split("\n")
    events = [(json.loads(line)["at_s"], line) for line in lines if line]
    for at, kind in inputs:
        if at >= 0:
            event = {"at_s": round(at, 2), "kind": "input", "type": kind}
            events.append((event["at_s"], json.dumps(event)))
    events.sort(key=lambda event: event[0])
    file.write_text("".join(f"{line}\n" for _, line in events), encoding="utf-8")


def note_first_presses(steps: list[dict], presses: list[float]) -> None:
    """Note as ``acted_s`` of each of the ``steps`` how long after its sentence the first of the
    ``presses`` came, both in seconds since the first sentence: 0 before it was said to its end, None
    when none came before the next one."""
    said = [step for step in steps if step["said_at_s"] is not None]
    for step in steps:
        step["acted_s"] = None
    for step, following in zip_longest(said, said[1:]):
        until = following["said_at_s"] if following else math.inf
        clock = step["said_at_s"] if step["said_until_s"] is None else step["said_until_s"]
        came = (at for at in presses if step["said_at_s"] <= at < until)
        step["acted_s"] = next((round(max(0.0, at - clock), 2) for at in came), None)
