"""The environment's configuration: task seeds, which task code imports from here, and the bounds of
the referee's loop and of each environment operation."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import ClassVar

DEFAULT_TASK_SEED = 42


def task_seed(value) -> int:
    """Validate a task seed without silently truncating floats or accepting booleans."""
    if isinstance(value, str):
        if not value.isascii() or not value.isdecimal():
            raise ValueError("seed must be an integer between 0 and 4294967295")
        value = int(value)
    if type(value) is not int or not 0 <= value <= 0xFFFFFFFF:
        raise ValueError("seed must be an integer between 0 and 4294967295")
    return value


# One request to the guest agent (sandbox/guest.py GuestClient), the key action of the wall clock
# among them, and so one key event of the token clock.
GUEST_REQUEST_S = 10.0


@dataclass(frozen=True)
class EnvironmentBudgetConfig:
    """Overall time budget in seconds of each environment operation (sandbox/budget.py).

    The loop's operations are in sandbox/actions.py; the snapshot read at the freeze is in the
    shells (evaluation/shell.py, evaluation/streaming_shell.py). Running past a budget fails the
    operation and, as a rule, invalidates the run. The exceptions: the guest's refusal of the
    model's action that comes after the action's budget is still a refusal; a state read the kernel
    counts fails only that read, and three failed reads in a row invalidate the run; at the cleanup
    after the outcome is latched (release_inputs), where only a game's key releases under the token
    clock have a budget, a failure is only logged.
    """

    # Execute one action through the guest or xdotool, from its checks to the page's action
    # barrier and the hold snapshot, a wait for the wall clock's key commands in flight included.
    # Text input gets the guest's longer request timeout (sandbox/guest.py
    # action_timeout); a valid timed action, at most 10 s, stays within 20 s. A game's key action
    # under the token clock goes over CDP and is timed per key event instead.
    action_s: float = 20.0
    # Send one key event of a game under the token clock over CDP, a press or a release: an
    # action's, a lease's end or the cleanup's. A tap's frame between its press and its release is
    # a clock advance. As long as the wall clock gives the guest's request for a key.
    key_event_s: float = GUEST_REQUEST_S
    # Capture one observation: the page probes, the guest's screenshots and the wait for the render
    # fence. As long as one CDP call may take by default.
    capture_s: float = 120.0
    state_read_s: float = 120.0  # ask the task whether the episode ended; the CDP call default
    # The same read when the kernel's shell asks on the wall clock, at the environment rate. Three
    # failed reads in a row invalidate the run, so a wedged environment ends it in about 30 s.
    wall_state_read_s: float = 10.0
    clock_advance_s: float = 120.0  # advance or render one token-clock step; the CDP call default
    # Read the scored snapshot at the freeze. The snapshot is valid when the whole read ends within
    # 16 s; no single read of it has a hard 8 s cap. How late it was is in the termination record.
    snapshot_read_s: float = 16.0


def _environ_fields(fields: dict, environ) -> dict:
    return {
        field: parse(environ[variable])
        for field, (variable, parse) in fields.items()
        if variable in environ
    }


def _at_least_two(value: str) -> int:
    return max(2, int(value))


@dataclass(frozen=True)
class RunnerTimingConfig:
    """Operational bounds of the decision loop (evaluation/runner.py)."""

    abandoned_drain_s: float = 30.0  # wait for the worker of a generation the end gave up on
    observation_freeze_n: int = 3  # identical observations that make a frozen stream, at least 2
    provider_watchdog_s: float = 300.0  # token-clock provider watchdog; off when <= 0

    ENVIRONMENT: ClassVar[dict] = {
        "abandoned_drain_s": ("STREAM_ABANDONED_DRAIN_S", float),
        "observation_freeze_n": ("STREAM_OBSERVATION_FREEZE_N", _at_least_two),
        "provider_watchdog_s": ("STREAM_PROVIDER_WATCHDOG_S", float),
    }

    @classmethod
    def from_environ(cls, environ=os.environ) -> RunnerTimingConfig:
        return cls(**_environ_fields(cls.ENVIRONMENT, environ))
