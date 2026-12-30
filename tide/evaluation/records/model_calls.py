"""What an agent's model calls used: ``agent/usage.jsonl`` of a trial of tide run, a line of JSON for each call.

    at_s                 when it began, in seconds since the first sentence, by tide's clock
    model                the model that was asked for
    model_answered       the name that the one which answered gave itself, when it is another
    effort               how much it was asked to think
    input_tokens         its input tokens, cached ones included
    cached_input_tokens  those of them that were read from the cache
    output_tokens        its output tokens, reasoning included
    cost_usd             what the provider says it cost, in US dollars
    status               the HTTP status with which the provider refused it, such as 401 or 429

A line with ``cost_usd`` alone is what all of them cost together, of a product that knows no more.
What is not known is not there: it is never 0 for that. An episode of which no call is known has no file, as
nobody can tell whether a model was asked. An agent that connects writes its calls down itself, with the action each
came to (usage.py). Those of a finished product come from tide, when they went through it
(direct/model_proxy.py) or the Codex CLI told it of them (direct/codex_usage.py), or else from the
product's own log, by the ``usage.sh`` of its adapter (direct/product.py). That may print a provider's own
usage object instead, as ``usage`` beside ``model``: here every provider's becomes the words above. Whoever
writes a call down says when it began as ``at``, in ISO 8601 by the guest's clock: ``since`` makes at_s of it.
"""

from __future__ import annotations

import json
import math
from collections.abc import Collection, Iterable, Iterator
from datetime import datetime
from pathlib import Path

from harbor.models.agent.context import ModelUsage

CALLS = "usage.jsonl"  # among what the trial keeps of the agent
COUNTS = ("input_tokens", "cached_input_tokens", "output_tokens")


def call_of(row: dict) -> dict | None:
    """The line of the call that ``row`` tells of; None when it tells of none. One that names a model, the
    action it came to, or how it was refused, is a call, also without a count: it was made, and nobody knows what it used."""
    usage = row.get("usage") if isinstance(row.get("usage"), dict) else None
    counted = _counted(usage) if usage else {name: _count(row.get(name)) for name in COUNTS}
    cost = _cost(usage) if usage else row.get("cost_usd")
    counted["cost_usd"] = cost if _is_number(cost) and cost >= 0 else None
    words = "at", "action_id", "model", "model_answered", "effort"
    said = {name: row[name] for name in words if isinstance(row.get(name), str)}
    if isinstance(row.get("status"), int):
        said["status"] = row["status"]
    if not said.keys() & {"action_id", "model", "status"} and all(
        counted[name] is None for name in COUNTS
    ):
        return {"cost_usd": counted["cost_usd"]} if counted["cost_usd"] is not None else None
    return said | {name: value for name, value in counted.items() if value is not None}


def read_calls(text: str) -> list[dict]:
    """The calls that ``text`` tells of, a line each; it may have other lines, as a log has."""
    return [call for row in _rows(text) if (call := call_of(row))]


def proxied_calls(text: str) -> list[dict]:
    """The calls in what direct/model_proxy.py wrote down. One that was not over has no counts."""
    calls: dict[int, dict] = {}
    for row in _rows(text):
        calls[row["n"]] = calls.get(row["n"], {}) | row
    return [call_of(_named(row)) or {"at": row["at"]} for row in calls.values()]


def _named(row: dict) -> dict:
    """The call ``row`` with one name of its model where two would say the same. A request to Gemini has none."""
    asked, answered = row.get("model"), row.get("model_answered")
    return row | {
        "model": asked or answered,
        "model_answered": answered if asked != answered else None,
    }


def codex_calls(text: str) -> list[dict]:
    """The calls in what direct/codex_usage.py wrote down, in the order they were asked. An answer is that of
    the last request in its conversation still without one: a request that Codex broke off gets none, and has
    no counts. An answer without output is none either: with that request Codex only opens its connection. When
    a request was made that Codex told nothing of is not known."""
    waiting: dict[str, list[dict]] = {}
    answered = []
    for row in _rows(text):
        asked = waiting.setdefault(row["conversation"], [])
        if "output_tokens" in row:
            untimed = {name: value for name, value in row.items() if name != "at"}
            answered.append((row["at"], untimed | (asked.pop() if asked else {})))
        else:
            asked.append(row)
    calls = [(row.get("at", at), row) for at, row in answered if row["output_tokens"]]
    calls += [(row["at"], row) for asked in waiting.values() for row in asked]
    return [call_of(row) for _, row in sorted(calls, key=lambda call: call[0])]


def since(calls: Iterable[dict], begun: float) -> list[dict]:
    """The ``calls`` with their time in seconds since ``begun``, by the clock that noted them (time.time()).
    One without a time that can be read has none."""
    timed = []
    for call in calls:
        rest = {name: value for name, value in call.items() if name != "at"}
        try:
            at = datetime.fromisoformat(call.get("at", ""))
        except ValueError:
            at = None
        known = at is not None and at.tzinfo is not None
        timed.append(({"at_s": round(at.timestamp() - begun, 2)} if known else {}) | rest)
    return timed


def total(calls: Collection[dict]) -> dict:
    """What the ``calls`` of one episode, at least one, used together. ``uncounted_calls`` did not say all of it, as one that
    was under way when the episode ended, which makes the counts and the cost the least it can have been. The
    cost is there when every other call has one, or a line says what all of them cost; a call that has a cost and no
    count is in it, too."""
    whole_costs = [call["cost_usd"] for call in calls if call.keys() == {"cost_usd"}]
    calls = [call for call in calls if call.keys() != {"cost_usd"}]
    if not calls:
        return {"cost_usd": round(math.fsum(whole_costs), 6)}
    known = {name: [call[name] for call in calls if name in call] for name in COUNTS}
    whole = [call for call in calls if "input_tokens" in call and "output_tokens" in call]
    priced = [call["cost_usd"] for call in calls if "cost_usd" in call]
    used = {"calls": len(calls), "uncounted_calls": len(calls) - len(whole)}
    used |= {name: sum(counts) for name, counts in known.items() if counts}
    if whole_costs:
        used["cost_usd"] = round(math.fsum(whole_costs), 6)
    elif priced and all("cost_usd" in call for call in whole):
        used["cost_usd"] = round(math.fsum(priced), 6)
    return used


def per_model(calls: Iterable[dict]) -> dict[str, ModelUsage] | None:
    """What each model used, for Harbor's own record of a trial. None when a call does not say its model or what it
    used, as the rest would be taken for all there was."""
    own: dict[str, list[dict]] = {}
    for call in calls:
        if call.keys() == {"cost_usd"}:
            continue  # what all of them cost, of whichever model
        if not {"model", "input_tokens", "output_tokens"} <= call.keys():
            return None
        own.setdefault(call["model"], []).append(call)
    used = {model: total(of) for model, of in own.items()}
    return {
        model: ModelUsage(
            n_input_tokens=one["input_tokens"],
            n_cache_tokens=one.get("cached_input_tokens", 0),
            n_output_tokens=one["output_tokens"],
            cost_usd=one.get("cost_usd"),
        )
        for model, one in used.items()
    } or None


def model_usage(folder: Path) -> dict[str, ModelUsage] | None:
    """The same of the calls that a trial keeps in ``folder``."""
    file = folder / CALLS
    return per_model(read_calls(file.read_text(encoding="utf-8"))) if file.is_file() else None


def together(episodes: Collection[dict | None]) -> dict | None:
    """What several ``episodes`` used, each by its own ``total``; None when that of none is known. How many have
    none is in ``uncounted_episodes``, and the sums are then the least it can have been. What one of the
    others does not say is left out, as the sum of the rest would be taken for that of all."""
    uncounted = sum(used is None for used in episodes)
    episodes = [used for used in episodes if used is not None]
    if not episodes:
        return None
    said = {name for used in episodes for name in used}
    names = (
        ["calls", "uncounted_calls", *COUNTS] if all("calls" in used for used in episodes) else []
    )
    sums = {name: sum(used.get(name, 0) for used in episodes) for name in names if name in said}
    # One whose calls are all uncounted has no cost to say, unless a line said it of all together.
    priced = [
        used
        for used in episodes
        if "cost_usd" in used or used.get("calls", 1) != used.get("uncounted_calls", 0)
    ]
    if priced and all("cost_usd" in used for used in priced):
        sums["cost_usd"] = round(math.fsum(used["cost_usd"] for used in priced), 6)
    if sums and uncounted:
        sums["uncounted_episodes"] = uncounted
    return sums or None


def _rows(text: str) -> Iterator[dict]:
    """The lines of ``text`` that are JSON objects. The last one of a guest that was stopped may be cut."""
    for line in text.splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            yield row


def _counted(usage: dict) -> dict:
    """OpenAI's, Anthropic's, Gemini's and OpenRouter's usage in tide's words. The names are those that
    the launcher in Realtime-Bench (its examples/desktop_agents/launch.py) knows them by."""

    def first(*names: str) -> int | None:
        return next((n for name in names if (n := _count(usage.get(name))) is not None), None)

    def detail(name: str, *places: str) -> int | None:
        found = (usage[p].get(name) for p in places if isinstance(usage.get(p), dict))
        return next((n for value in found if (n := _count(value)) is not None), None)

    read, written = first("cache_read_input_tokens"), first("cache_creation_input_tokens")
    given = first("prompt_tokens", "input_tokens", "promptTokenCount")
    answer = first(
        "completion_tokens", "output_tokens", "candidatesTokenCount", "responseTokenCount"
    )
    # Beside the input at Anthropic, and beside the answer at Gemini; within them at the others.
    beside, thought = first("toolUsePromptTokenCount"), first("thoughtsTokenCount")
    cached = read if read is not None else first("cachedContentTokenCount", "cached_input_tokens")
    if cached is None:
        cached = detail("cached_tokens", "prompt_tokens_details", "input_tokens_details")
    return {
        "input_tokens": _sum(given, read, written, beside),
        "cached_input_tokens": cached,
        "output_tokens": _sum(answer, thought),
    }


def _cost(usage: dict) -> object:
    """What OpenRouter says a call cost. With a provider's own key its ``cost`` is only its fee, and what the
    provider takes stands beside it; without that the cost is not known."""
    cost, details = usage.get("cost"), usage.get("cost_details")
    if usage.get("is_byok") is not True:
        return cost
    taken = details.get("upstream_inference_cost") if isinstance(details, dict) else None
    return round(cost + taken, 9) if _is_number(cost) and _is_number(taken) else None


def _sum(first: int | None, *others: int | None) -> int | None:
    return None if first is None else first + sum(other or 0 for other in others)


def _count(value: object) -> int | None:
    return value if type(value) is int and value >= 0 else None


def _is_number(value: object) -> bool:
    return type(value) in (int, float) and math.isfinite(value)
