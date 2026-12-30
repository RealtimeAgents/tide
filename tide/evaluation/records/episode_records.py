"""What one decision leaves on the record: the result of a generation that raised or was given up
on at the deadline, by the watchdog or at the episode's end, what its result is annotated with, the
output tokens its clock is charged with and its token accounting, whether its result is usable, the
protocol of a DONE or FAIL landed as a wait, its frame's identity for the frozen-stream check, the
payloads of its trace events and its action lifecycle record.

The kernel's shell (shell.py) builds its records with these. Nothing here paces the episode, orders
the skips or waits: each function takes what its caller measured.

A generation's result ``r`` is settled in this order, each step reading what the ones before it
wrote: ``annotate_result`` (the observation id the result was decided on), ``account_tokens``,
the ``inference_completed`` payload and last ``result_invalid``. The clock's count is the result's
own: a result that names no count has none.

What the kernel's GenerationResult takes from a settled ``r``: ``action`` is ``r["action"]``, a
DONE or FAIL as it came; ``output_tokens`` the count before the allowance clamped it, which the
kernel clamps itself: ``r["unclamped_clock_output_tokens"]`` when ``account_tokens`` clamped it,
else ``r["clock_output_tokens"]``; ``latency`` is ``r["latency"]``;
``protocol_failure`` comes from ``r["action_protocol"]``, which a result the loop made up for a
failed or abandoned call has none of; ``invalid`` is ``result_invalid``.
"""

from __future__ import annotations

import hashlib

from tide.entity.actions import Action, Observation
from tide.evaluation.token_accounting import Settlement, token_record
from tide.evaluation.kernel.events import Invalidated


def generation_error(latency: float, detail: str) -> dict:
    """The result of a generation that raised: no action, and a provider failure that makes it
    unusable."""
    return {
        "action": None,
        "latency": latency,
        "error": True,
        "invalid_category": "provider",
        "invalid_reason": "generation_error",
        "invalid_detail": detail,
    }


def timed_out_result(latency: float, reason: str) -> dict:
    """The result of a call the loop gave up on at a bound (``reason``): no action, and no usage
    reported for it."""
    return {
        "action": None,
        "latency": latency,
        "timed_out": True,
        "harness_timeout_reason": reason,
        "provider_usage_missing_reason": "generation_aborted_at_wall_timeout",
    }


def abandoned_result(latency: float, reason: str) -> dict:
    """The result of a call given up on when the episode ended by ``reason`` (``task_end`` or
    ``invalid_run``) before the call came back: no action, and no usage reported for it. The
    runner never gave one up so: it checked nothing during a generation."""
    return {
        "action": None,
        "latency": latency,
        "stale": True,
        "harness_abort_reason": reason,
        "provider_usage_missing_reason": f"generation_aborted_at_{reason}",
    }


def watchdog_result(latency: float, seconds: float) -> dict:
    """The result of a token-clock call the provider watchdog gave up on after ``seconds``: no
    action, no usage reported for it, and an agent failure that makes the run invalid."""
    return {
        "action": None,
        "latency": latency,
        "invalid_category": "agent",
        "invalid_reason": "generation_watchdog_timeout",
        "invalid_detail": f"generation exceeded {seconds:g}s",
        "provider_usage_missing_reason": "generation_aborted_at_provider_watchdog",
    }


def _observation_batch(observation: Observation) -> list[dict]:
    """The frames a decision observes, as its records list them: the one it captured, last, after
    the earlier frames its look gave with it."""
    metadata = getattr(observation, "metadata", {}) or {}
    return [
        *_earlier_frames(observation),
        {
            "observation_id": metadata.get("observation_id"),
            "tick": observation.tick_number,
            "timestamp": observation.timestamp,
        },
    ]


def _earlier_frames(observation: Observation) -> list[dict]:
    return [
        {"observation_id": name, "tick": frame.tick_number, "timestamp": frame.timestamp}
        for name, frame in zip(observation.earlier_ids(), observation.earlier)
    ]


def annotate_result(
    r: dict,
    *,
    decision: int,
    observation: Observation,
    remaining_clock_tokens: int | None,
    clock_mode: str,
    tokens_per_frame: int | None,
) -> None:
    """Add to a generation result what its decision was given: the observation, the output caps
    and how the clock delays the action. The one cap there is, on what the clock can charge, is the
    finite token clock's allowance left before the horizon; the fields for the other caps repeat
    it."""
    metadata = getattr(observation, "metadata", {}) or {}
    r.update(
        {
            "decision": decision,
            "observation_id": metadata.get("observation_id"),
            "observation_tick": observation.tick_number,
            "observation_batch": _observation_batch(observation),
            "observation_timestamp": observation.timestamp,
            "decision_output_cap": remaining_clock_tokens,
            "native_output_limit": None,
            "runtime_output_token_cap": remaining_clock_tokens,
            "provider_output_token_cap": remaining_clock_tokens,
            "transport_output_token_cap": remaining_clock_tokens,
            "handoff_token_cap": 0,
            "action_token_cap": remaining_clock_tokens or 0,
            "clock_delay_clock": (
                "simulated_token_clock" if clock_mode == "token" else "wall_clock"
            ),
            "clock_delay_definition": (
                "complete_clock_output_tokens_divided_by_tokens_per_frame"
                if clock_mode == "token" and tokens_per_frame is not None
                else "paused_environment_no_generation_delay"
                if clock_mode == "token"
                else "complete_decision_wall_latency"
            ),
        }
    )


def clock_output_tokens(r: dict) -> tuple[int | None, str | None]:
    """Return the output tokens the agent reported for the result and their clock source, or
    none. The count is not clamped to the episode's remaining allowance."""
    value = r.get("provider_output_tokens")
    if isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0:
        return int(value), "provider_reported_output_usage"
    return None, None


def account_tokens(r: dict, remaining_clock_tokens: int | None) -> Settlement:
    """Settle the result's clock output tokens and its token record, once per result, and return
    its settlement, which the episode's token accounting takes (token_accounting.py
    Settlement). Output past the remaining allowance is billed but not charged to the clock: the
    clock count stops at the allowance and the excess is kept as post-horizon tokens."""
    count, source = clock_output_tokens(r)
    if remaining_clock_tokens is not None and count is not None and count > remaining_clock_tokens:
        r["unclamped_clock_output_tokens"] = count
        r["post_horizon_output_tokens"] = count - remaining_clock_tokens
        count = remaining_clock_tokens
        source = f"episode_horizon_clamped:{source or 'unknown'}"
    r["clock_output_tokens"] = count
    r["clock_output_tokens_source"] = source
    r["action_output_tokens"] = count
    r["remaining_clock_tokens"] = remaining_clock_tokens
    r.setdefault("unclamped_clock_output_tokens", None)
    r.setdefault("post_horizon_output_tokens", 0)
    r["token_accounting"] = token_record(r)
    return Settlement(r["token_accounting"], action_id=r.get("action_id"))


def result_invalid(r: dict) -> Invalidated | None:
    """Why a generation result cannot be used, or None when it can: the failure on ``r``. A
    GenerationResult carries this as ``invalid`` (kernel/events.py)."""
    if r.get("invalid_reason"):
        return Invalidated(
            r.get("invalid_category") or "provider",
            r["invalid_reason"],
            r.get("invalid_detail"),
        )
    return None


def terminal_wait_protocol(action_protocol: dict) -> dict:
    """The action protocol of a DONE or FAIL that landed as a wait: the loop has no terminal
    actions. It is an invalid action only of an agent that declared the decision's status,
    whose protocol says whether the action was valid (interface/turns.py _result)."""
    protocol = {
        **action_protocol,
        "source": "invalid_action_fallback_wait",
        "protocol_failure": "unsupported_terminal_action",
    }
    if "valid_action" in action_protocol:
        protocol["valid_action"] = False
    return protocol


def observation_fingerprint(observation: Observation) -> tuple:
    """The producer's identity of a frame: its observation id, tick and screenshot digest. The
    same identity repeated while time moves on is a frozen stream."""
    metadata = getattr(observation, "metadata", {}) or {}
    digest = metadata.get("screenshot_sha256")
    if not digest:
        shot = getattr(observation, "screenshot", b"") or b""
        digest = hashlib.sha256(shot).hexdigest()
    return (
        metadata.get("observation_id"),
        getattr(observation, "tick_number", None),
        digest,
    )


# ---- trace payloads ---------------------------------------------------------------------------


def action_record(action: Action | None) -> dict | None:
    """An action as the trace and the lifecycle record keep it."""
    if action is None:
        return None
    return {
        "action_type": action.action_type.value,
        "parameters": action.parameters,
        "coordinate_space": action.coordinate_space,
        "coordinate_transform": action.coordinate_transform,
    }


def observation_captured(observation: Observation, decision: int) -> dict:
    """The ObservationCaptured payload of a captured frame."""
    metadata = getattr(observation, "metadata", {}) or {}
    return {
        "decision": decision,
        "observation_id": metadata.get("observation_id"),
        "tick": observation.tick_number,
        "timestamp": observation.timestamp,
        "screenshot_sha256": metadata.get("screenshot_sha256")
        or hashlib.sha256(observation.screenshot or b"").hexdigest(),
        "capture_latency_s": metadata.get("capture_latency_s"),
        "interactables_status": (metadata.get("interactables") or {})
        .get("scene", {})
        .get("status"),
        **({"earlier": _earlier_frames(observation)} if observation.earlier else {}),
    }


def inference_started(
    observation: Observation, decision: int, remaining_clock_tokens: int | None
) -> dict:
    """The InferenceStarted payload: the frame and the decision's output caps
    (``annotate_result``)."""
    metadata = getattr(observation, "metadata", {}) or {}
    return {
        "decision": decision,
        "observation_id": metadata.get("observation_id"),
        "observation_tick": observation.tick_number,
        "observation_batch": _observation_batch(observation),
        "runtime_output_token_cap": remaining_clock_tokens,
        "provider_output_token_cap": remaining_clock_tokens,
        "transport_output_token_cap": remaining_clock_tokens,
        "native_output_limit": None,
    }


def inference_completed(r: dict, decision: int, observation_id: str | None) -> dict:
    """The InferenceCompleted payload: the result's latency, usage, token accounting, caps and
    failure flags."""
    return {
        "decision": decision,
        "observation_id": observation_id,
        "latency_s": r.get("latency"),
        "latency_compatibility_scope": (
            "observation_preparation_through_complete_response_processing"
        ),
        "latency_clock": "wall_monotonic",
        "token_accounting": r.get("token_accounting"),
        "provider_output_tokens": r.get("provider_output_tokens"),
        "clock_output_tokens": r.get("clock_output_tokens"),
        "clock_output_tokens_source": r.get("clock_output_tokens_source"),
        "remaining_clock_tokens": r.get("remaining_clock_tokens"),
        "unclamped_clock_output_tokens": r.get("unclamped_clock_output_tokens"),
        "post_horizon_output_tokens": r.get("post_horizon_output_tokens", 0),
        "provider_output_token_cap": r.get("provider_output_token_cap"),
        "transport_output_token_cap": r.get("transport_output_token_cap"),
        "stale": bool(r.get("stale")),
        "timed_out": bool(r.get("timed_out")),
        "error": bool(r.get("error")),
        "invalid_reason": r.get("invalid_reason"),
        # Only the synthesized record of a call given up on at the episode's end has it.
        **({"harness_abort_reason": reason} if (reason := r.get("harness_abort_reason")) else {}),
    }


def action_proposed(
    r: dict, decision: int, observation_id: str | None, action_index: int | None = None
) -> dict:
    """The ActionProposed payload: the result's action with the model's thinking and the action
    protocol it was parsed under. ``action_index`` is the action's place in the result's list, whose
    actions each have a payload; the thinking and the tokens are the whole reply's."""
    action = r.get("action") if action_index is None else r["actions"][action_index]
    return {
        "decision": decision,
        "observation_id": observation_id,
        "action": action_record(action),
        "thinking": r.get("thinking"),
        "protocol": r.get("action_protocol") or {},
        "action_output_tokens": r.get("action_output_tokens"),
        **({} if action_index is None else {"action_index": action_index}),
    }


def action_resolved(
    *,
    decision: int,
    observation_id: str | None,
    action: Action | None,
    status: str,
    terminal_after_action: bool,
    action_clock_position: float,
    action_resolved_unix_s: float,
    environment_tick: float,
    execution_result,
    coordinate_trace,
    action_arrived_unix_s: float | None = None,
    action_index: int | None = None,
) -> dict:
    """The ActionResolved payload, which ActionApplied repeats for an action that landed. One the
    run's action delay held back also says when it came (``action_arrived_unix_s``).
    ``action_index`` is the action's place in its decision's list, None for a decision of one."""
    return {
        "decision": decision,
        "observation_id": observation_id,
        "action": action_record(action),
        "status": status,
        "terminal_after_action": terminal_after_action,
        "action_clock_position": action_clock_position,
        "action_resolved_unix_s": action_resolved_unix_s,
        "environment_tick": environment_tick,
        # Recorded as the environment returned it: a guest reply's "timestamp" is real time
        # inside the sandbox (sandbox/guest.py execute_action).
        "execution_result": execution_result,
        "coordinate_trace": coordinate_trace,
        **(
            {}
            if action_arrived_unix_s is None
            else {"action_arrived_unix_s": action_arrived_unix_s}
        ),
        **({} if action_index is None else {"action_index": action_index}),
    }


# ---- the action lifecycle record --------------------------------------------------------------


def lifecycle_record(
    r: dict,
    *,
    decision: int,
    clock_mode: str,
    frame_age_s: float | None,
    action_clock_position: float,
    action_resolved_unix_s: float,
    frame_output_tokens: int | None,
    action_output_tokens: int | None,
    token_delay_frames: float | None,
    next_observation_tick: float,
    post_action_rendered: bool,
    dropped_intermediate_frames: int,
    status: str,
    terminal_after_action: bool,
    action: Action | None,
    execution_result,
    coordinate_trace,
    clock_advance,
    recorded_unix_s: float,
    tempo: float | None = None,
    action_arrived_unix_s: float | None = None,
    actions: list[dict] | None = None,
) -> dict:
    """One decision's action lifecycle record: its frame, latencies, token accounting and caps from
    the settled result ``r``, and what became of its action. Under a world ``tempo`` the frame's age
    and the action's clock position are world time, which the age's clock says. An action delay is
    part of the frame's age when the action lands, not of the model's latency
    (``action_resolved``). A list stays one record, as the reports count decisions and add up tokens
    by record: ``actions`` are its actions' ActionResolved payloads."""
    return {
        "decision": decision,
        "observation_id": r.get("observation_id"),
        "observation_batch": r.get("observation_batch"),
        "observation_tick": r["observation_tick"],
        "observation_timestamp": r.get("observation_timestamp"),
        "frame_age_at_action_s": round(frame_age_s, 6) if frame_age_s is not None else None,
        "frame_age_clock": (
            "simulated_token_clock"
            if clock_mode == "token"
            else "wall_clock"
            if tempo is None
            else "world_tempo_clock"
        ),
        "frame_age_definition": (
            "action_simulated_time_minus_observation_simulated_time"
            if clock_mode == "token"
            else "action_resolution_wall_time_minus_observation_wall_time"
            if tempo is None
            else "action_world_time_minus_observation_world_time"
        ),
        # Compatibility field: this is the complete adapter decision duration, not pure provider
        # compute and not time to first token.
        "model_latency_s": r.get("latency"),
        "harness_timeout_reason": r.get("harness_timeout_reason"),
        "model_latency_scope": "observation_preparation_through_complete_response_processing",
        "latency_clock": "wall_monotonic",
        "action_clock_position": action_clock_position,
        "action_resolved_unix_s": action_resolved_unix_s,
        "frame_output_tokens": frame_output_tokens,
        "token_accounting": r.get("token_accounting"),
        "action_output_tokens": action_output_tokens,
        "provider_output_tokens": r.get("provider_output_tokens"),
        "clock_output_tokens": r.get("clock_output_tokens"),
        "clock_output_tokens_source": r.get("clock_output_tokens_source"),
        "remaining_clock_tokens": r.get("remaining_clock_tokens"),
        "unclamped_clock_output_tokens": r.get("unclamped_clock_output_tokens"),
        "post_horizon_output_tokens": r.get("post_horizon_output_tokens", 0),
        "action_protocol": r.get("action_protocol"),
        "token_accounting_source": r.get("clock_output_tokens_source"),
        "token_delay_frames": token_delay_frames,
        "next_observation_tick": next_observation_tick,
        "post_action_rendered": post_action_rendered,
        "dropped_intermediate_frames": dropped_intermediate_frames,
        "decision_output_cap": r.get("decision_output_cap"),
        "native_output_limit": r.get("native_output_limit"),
        "runtime_output_token_cap": r.get("runtime_output_token_cap"),
        "provider_output_token_cap": r.get("provider_output_token_cap"),
        "transport_output_token_cap": r.get("transport_output_token_cap"),
        "handoff_token_cap": r.get("handoff_token_cap"),
        "action_token_cap": r.get("action_token_cap"),
        "status": status,
        "terminal_after_action": terminal_after_action,
        "action": action_record(action),
        # As in action_resolved: a guest reply's "timestamp" is real time inside the sandbox.
        "execution_result": execution_result,
        "coordinate_trace": coordinate_trace,
        "clock_advance": clock_advance,
        "recorded_unix_s": recorded_unix_s,
        **(
            {}
            if action_arrived_unix_s is None
            else {"action_arrived_unix_s": action_arrived_unix_s}
        ),
        **({"actions": actions} if actions else {}),
        # The agent's own, by which its usage file names the decision (usage.py).
        **({} if (action_id := r.get("action_id")) is None else {"action_id": action_id}),
    }
