"""The usage file of an agent that connects: ``agent/usage.jsonl`` in the episode's directory, which the agent
writes and tide reads after the episode, understanding nothing of the agent but this. It has a line of JSON for each
call of its model, in the words of model_calls.py, all of them optional, and one more:

    action_id  the agent's id of the action the call came to, a string, as it submitted it. Several calls may
               come to one action, and a call to none

What is not known is not there, or null: a call without ``output_tokens``, as one that was cut short, leaves the
totals open. An agent may write no file, as a third-party one may: its usage is then unknown, never 0. A line with
another field or a value of another type makes the whole file invalid; a last line cut short, by the agent being
stopped as it wrote it, is left out and leaves the totals open. Usage decides nothing of the run: a missing or
invalid file only says so in the run summary's usage section.

The output tokens the agent reported with each action run the clock (token_accounting.py); those of this file are
checked against them decision by decision (``decisions_by_action``), and the decisions where both are known and
differ are listed.
"""

from __future__ import annotations

import json
import math
from decimal import Decimal
from pathlib import Path

from tide.evaluation.records.model_calls import CALLS

USAGE_FILE = f"agent/{CALLS}"
USAGE_SCHEMA = "tide.usage.v1"
COUNTS = ("output_tokens", "input_tokens", "cost_usd")


def _is_amount(value: object) -> bool:
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


# What each field must be, and how that is called.
_TEXT = (lambda value: isinstance(value, str), "a string")
_COUNT = (lambda value: type(value) is int and value >= 0, "a count")
_FIELDS = {
    **dict.fromkeys(("action_id", "at", "model", "model_answered", "effort"), _TEXT),
    **dict.fromkeys(("input_tokens", "cached_input_tokens", "output_tokens", "status"), _COUNT),
    "cost_usd": (_is_amount, "an amount"),
    # In the place of ``at``, once tide has made it of that (from_outside.py).
    "at_s": (lambda value: type(value) in (int, float) and math.isfinite(value), "a time"),
}


class InvalidUsage(ValueError):
    """The usage file breaks its format; the message says where."""


def _call(line: str) -> dict:
    """The call that the line tells of, without what it leaves open."""
    row = json.loads(line)
    if not isinstance(row, dict):
        raise InvalidUsage("it is no JSON object")
    for name, value in row.items():
        if name not in _FIELDS:
            raise InvalidUsage(f"{name} is not one of {', '.join(_FIELDS)}")
        fits, kind = _FIELDS[name]
        if value is not None and not fits(value):
            raise InvalidUsage(f"{name} is not {kind}")
    return {name: value for name, value in row.items() if value is not None}


def read_usage(run_dir) -> tuple[list[dict] | None, bool]:
    """The calls in the episode's usage file, None when there is none, and whether its last line
    was cut short and left out. Raises InvalidUsage for a file that breaks its format."""
    path = Path(run_dir) / USAGE_FILE
    if not path.is_file():
        return None, False
    try:
        lines = path.read_text(encoding="utf-8").split("\n")
    except UnicodeDecodeError as error:
        raise InvalidUsage(f"not UTF-8: {error}") from None
    unterminated = lines.pop()  # empty when the file ends its last line
    if unterminated:
        lines.append(unterminated)
    calls = []
    for number, line in enumerate(lines, 1):
        try:
            calls.append(_call(line))
        except json.JSONDecodeError as error:
            if unterminated and number == len(lines):
                return calls, True
            raise InvalidUsage(f"line {number}: {error}") from None
        except InvalidUsage as error:
            raise InvalidUsage(f"line {number}: {error}") from None
    return calls, False


def by_decision(calls: list[dict], decisions: dict[str, str]) -> dict[str, list[dict]]:
    """The ``calls`` that came to an action the environment took, by the decision it was of; ``decisions`` gives
    those of the action ids."""
    of: dict[str, list[dict]] = {}
    for call in calls:
        if (decision := decisions.get(call.get("action_id"))) is not None:
            of.setdefault(decision, []).append(call)
    return of


def reported_output_tokens(settlements) -> dict[str, int | None]:
    """The output tokens the agent reported over the protocol, by the environment's decision id,
    for each decision whose result the episode settled (token_accounting.py Settlement): those of
    the result it handed back late for a call given up on, as what the call spent, else those of
    the result settled; None where it reported none."""
    reported = {}
    for settlement in settlements:
        decision = settlement.record.get("decision")
        if decision is not None:
            spent = settlement.spent or settlement.record
            reported[str(decision)] = spent.get("provider_output_tokens")
    return reported


def decisions_by_action(settlements) -> dict[str, str]:
    """The environment's decision id of each action the agent submitted, by the agent's action id, for
    the same decisions."""
    return {
        settlement.action_id: str(settlement.record["decision"])
        for settlement in settlements
        if settlement.action_id is not None
    }


def _json_amount(value: Decimal) -> float:
    return float(value.quantize(Decimal("0.000000001")))


def _total(calls: list[dict], name: str, whole: bool) -> dict:
    """One count over the calls: its total when every one has it and they are all there were (``whole``), the sum
    of those known otherwise. Costs add as decimals."""
    known = [call[name] for call in calls if name in call]
    if name == "cost_usd":
        amount = sum((Decimal(str(value)) for value in known), Decimal(0))
        known_total = _json_amount(amount) if known else None
    else:
        known_total = sum(known) if known else None
    complete = bool(calls) and whole and len(known) == len(calls)
    return {
        "total": known_total if complete else None,
        "known_total": known_total,
        "rows_with_count": len(known),
        "complete": complete,
    }


def summarize_usage(
    run_dir, reported: dict[str, int | None], decisions: dict[str, str] | None = None
) -> dict:
    """The run summary's usage section, from the episode's usage file. ``reported``: the output
    tokens the agent reported over the protocol, by decision id (reported_output_tokens), which
    those of its calls are checked against, and whose decisions they should cover but for one that
    used none. ``decisions``: the decision of each action id (decisions_by_action); a call of any
    other action is in the totals alone."""
    section = {"schema": USAGE_SCHEMA, "artifact": USAGE_FILE}
    try:
        rows, truncated = read_usage(run_dir)
    except InvalidUsage as error:
        rows, truncated = None, False
        section.update(status="invalid", reason=str(error))
    else:
        section.update(status="not_reported" if rows is None else "reported", reason=None)
    rows = rows or []
    named = by_decision(rows, decisions or {})
    without_row = [name for name, tokens in reported.items() if name not in named and tokens != 0]
    # A line with the cost alone is what all the calls cost together (model_calls.py).
    together = [row for row in rows if row.keys() == {"cost_usd"}]
    calls = [row for row in rows if row.keys() != {"cost_usd"}]
    whole = not truncated and not without_row and all("output_tokens" in call for call in calls)
    used = {
        decision: sum(call["output_tokens"] for call in of)
        for decision, of in named.items()
        if all("output_tokens" in call for call in of)
    }
    return {
        **section,
        "rows": len(rows),
        "truncated_last_line": truncated,
        "decisions_without_row": without_row if section["status"] == "reported" else [],
        **{name: _total(calls, name, whole) for name in COUNTS},
        **({"cost_usd": _total(together, "cost_usd", not truncated)} if together else {}),
        "output_tokens_mismatches": [
            decision
            for decision, tokens in used.items()
            if reported.get(decision) not in (None, tokens)
        ],
    }


def usage_totals(sections: list[dict]) -> dict:
    """A report group's usage, over the usage sections of its scored tasks' run summaries: how
    many tasks' agents reported their usage, the known output and input tokens and cost summed,
    the mean cost over the tasks whose cost is complete, how many tasks have it incomplete, and
    how many tasks have decisions whose two output counts differ."""

    def known(name: str) -> list:
        return [s[name]["known_total"] for s in sections if s[name]["known_total"] is not None]

    tokens = {name: known(name) for name in ("output_tokens", "input_tokens")}
    costs = [Decimal(str(value)) for value in known("cost_usd")]
    complete = [Decimal(str(s["cost_usd"]["total"])) for s in sections if s["cost_usd"]["complete"]]
    return {
        "reported_tasks": sum(s["status"] == "reported" for s in sections),
        **{f"known_{name}": sum(values) if values else None for name, values in tokens.items()},
        "known_cost_usd": _json_amount(sum(costs, Decimal(0))) if costs else None,
        "cost_tasks": len(complete),
        "cost_incomplete_tasks": len(sections) - len(complete),
        "mean_cost_usd": _json_amount(sum(complete, Decimal(0)) / len(complete))
        if complete
        else None,
        "output_tokens_mismatch_tasks": sum(bool(s["output_tokens_mismatches"]) for s in sections),
    }
