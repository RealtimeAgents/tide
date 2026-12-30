"""What an action came to, as the agent is told it (protocol/act.py ActionSettled): one of three
statuses, and of an action that did not run the reason. tide's own records keep the referee's status,
which says more."""

from __future__ import annotations

from tide.evaluation.kernel.events import END_CAUSES, ListedOutcome, Outcome
from tide.evaluation.kernel.streaming import CANCELLED_CALL, SUPERSEDED
from tide.protocol.act import ActionSettled, DesktopAction, ExecutionResult

# By the referee's status of an action that did not run, the reason the agent gets.
REASONS = {
    "none": "no_action",
    "skipped_rejection": "after_rejected",
    SUPERSEDED: "superseded",
    CANCELLED_CALL: "cancelled",
    # An end keeps an action from running for the reason it is named by itself (look.py end_notice);
    # the task's own end names none.
    **{end.not_applied: end.stop_reason or "task_ended" for end in END_CAUSES.values()},
}


def action_settled(action_id: str, outcome: Outcome) -> ActionSettled:
    """The referee's outcome of a submission."""
    listed = outcome.listed
    return ActionSettled(
        action_id=action_id,
        execution=_execution(outcome),
        executions=None if listed is None else [_execution(each) for each in listed],
    )


def not_run(action_id: str, reason: str, detail: str | None = None) -> ActionSettled:
    """An action that never reaches the referee."""
    execution = ExecutionResult(status="not_run", reason=reason, detail=detail)
    return ActionSettled(action_id=action_id, execution=execution)


def _execution(outcome: Outcome | ListedOutcome) -> ExecutionResult:
    detail = outcome.detail or None
    if outcome.status == "wait" and outcome.protocol_failure is not None:
        # A done, a fail or a format-broken reply ran as this wait.
        wait = outcome.action
        ran = DesktopAction(type=wait.action_type.value, parameters=dict(wait.parameters))
        return ExecutionResult(status="applied", detail=detail, ran_instead=ran)
    if outcome.status in ("applied", "wait"):
        return ExecutionResult(status="applied", detail=detail)
    if outcome.status == "rejected":
        return ExecutionResult(status="rejected", detail=detail)
    return ExecutionResult(status="not_run", reason=REASONS[outcome.status], detail=detail)
