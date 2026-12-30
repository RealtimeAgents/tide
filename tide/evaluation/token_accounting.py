from __future__ import annotations

# Token accounting
"""Model-independent token audit records; unknown usage is never treated as zero."""
from collections import Counter as Counter
from dataclasses import dataclass as dataclass

# The counts a response's token record carries: the output tokens the agent reported, and what
# the episode's clock is charged with of them.
COUNTS = (
    "clock_output_tokens",
    "unclamped_clock_output_tokens",
    "post_horizon_output_tokens",
    "provider_output_tokens",
)


def _number(data, *keys):
    if not isinstance(data, dict):
        return None
    for key in keys:
        value = data.get(key)
        if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
            return value
    return None


def token_record(result):
    """The token record of one result: the counts it carries, the output tokens the agent
    reported among them. Unknown usage is never treated as zero: a result without the agent's
    count has none, and says why."""
    record = {key: result.get(key) for key in COUNTS}
    reported = _number(result, "provider_output_tokens") is not None
    missing_reason = (
        None
        if reported
        else result.get("provider_usage_missing_reason", "backend_did_not_return_usage")
    )
    record.update(
        {
            "schema": "tide.token_accounting.v2",
            "scope": "inference_response",
            "remaining_clock_tokens": result.get("remaining_clock_tokens"),
            "provider_usage_status": "reported" if reported else "unavailable",
            "provider_usage_missing_reason": missing_reason,
            "clock_output_tokens_source": result.get("clock_output_tokens_source"),
            "decision": result.get("decision"),
            "observation_id": result.get("observation_id"),
            "clock_delay_clock": result.get("clock_delay_clock"),
            "clock_delay_definition": result.get("clock_delay_definition"),
        }
    )
    if result.get("harness_abort_reason"):
        record["harness_abort_reason"] = result["harness_abort_reason"]
    return record


@dataclass
class Settlement:
    """One settled generation result as its episode accounts it (episode_records.py
    account_tokens): its token record and what came of it. The token totals and the subtotal of
    reported decisions are taken from the episode's settlements, in the order they were settled,
    once it is over (TokenAccounting).

    ``reported``: its decision is reported, which the lifecycle records; it counts in both.
    ``unreported``: the kernel gave its generation up, or the episode ended without
    its decision; the totals count it, the subtotal does not. ``abandoned``: synthesized for a
    call given up on at the episode's end, which counts in neither."""

    record: dict
    outcome: str = "reported"
    # The agent's id of the action it submitted; None where it submitted none in time.
    action_id: str | None = None
    # Of a call the kernel gave up on before a result of its own was settled, so that ``record``
    # is synthesized: the token record of the result its worker handed back all the same
    # (shell.py _take_late_results).
    late: dict | None = None

    @property
    def spent(self) -> dict | None:
        """The token record of what its call spent, as far as it is known: that of
        the late result when it reported usage, else its own, which an abandoned settlement has
        none of."""
        if self.late is not None and self.late["provider_usage_status"] != "unavailable":
            return self.late
        return None if self.outcome == "abandoned" else self.record


class TokenAccounting:
    """The token totals of an episode's settlements, and the subtotal of its reported
    decisions; with ``spent``, the totals of what every call spent, the calls given up on
    included (Settlement.spent), and no subtotal."""

    def __init__(self, settlements=(), *, spent=False):
        self.responses = 0
        self.sums = Counter()
        self.coverage = Counter()
        self.missing_reasons = Counter()
        self.clock_sources = set()
        # The responses counted above whose decision goes unreported, and their clock counts.
        self.unreported = Counter()
        self.given_up = 0  # spent: the responses counted with the usage of a late result
        for settlement in settlements:
            if spent:
                record = settlement.spent
                if record is not None:
                    self._add(record)
                    self.given_up += record is settlement.late
                continue
            # A call given up on at the episode's end has a synthesized record and no usage: the
            # totals stay those of the calls made. One given up on at a bound counts, and
            # leaves them incomplete.
            if settlement.outcome == "abandoned":
                continue
            self._add(settlement.record)
            if settlement.outcome == "unreported":
                self._leave_unreported(settlement.record)

    def _add(self, record):
        self.responses += 1
        for key in COUNTS:
            value = _number(record, key)
            if value is not None:
                self.sums[key] += value
                self.coverage[key] += 1
        if record.get("provider_usage_missing_reason"):
            self.missing_reasons[record["provider_usage_missing_reason"]] += 1
        if record.get("clock_output_tokens_source"):
            self.clock_sources.add(record["clock_output_tokens_source"])

    def _leave_unreported(self, record):
        """Keep ``record``, added already, out of the reported decisions' subtotal: no lifecycle
        record reports its decision (shell.py _given_up). The totals keep it."""
        self.unreported["responses"] += 1
        value = _number(record, "clock_output_tokens")
        if value is not None:
            self.unreported["responses_with_count"] += 1
            self.unreported["clock_output_tokens"] += value

    def _reported_decisions(self):
        responses = self.responses - self.unreported["responses"]
        coverage = self.coverage["clock_output_tokens"] - self.unreported["responses_with_count"]
        known = self.sums["clock_output_tokens"] - self.unreported["clock_output_tokens"]
        complete = bool(responses and coverage == responses)
        return {
            "responses": responses,
            "counts": {
                "clock_output_tokens": {
                    "total": known if complete else None,
                    "known_total": known if coverage else None,
                    "responses_with_count": coverage,
                    "complete": complete,
                }
            },
        }

    def summary(self):
        counts = {}
        for key in COUNTS:
            counts[key] = {
                "total": (
                    self.sums[key]
                    if self.responses and self.coverage[key] == self.responses
                    else None
                ),
                "known_total": self.sums[key] if self.coverage[key] else None,
                "responses_with_count": self.coverage[key],
                "complete": bool(self.responses and self.coverage[key] == self.responses),
            }
        return {
            "schema": "tide.token_accounting.v2",
            "scope": "inference_responses_excludes_session_prefill_and_replay",
            "responses": self.responses,
            "clock_sources": sorted(self.clock_sources),
            "provider_usage_missing_reasons": dict(self.missing_reasons),
            "counts": counts,
            # The clock counts of the responses the lifecycle reports, once one goes unreported
            # (reporting.py report); without it, every response is a reported decision's.
            **(
                {"reported_decisions": self._reported_decisions()}
                if self.unreported["responses"]
                else {}
            ),
        }
