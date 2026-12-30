"""The task sheet tide gives an agent for one episode.

It is built from the episode's run options, its task and the agent's card, which names the
observation level. The token clock's whole allowance is not on it: it is B times the input frames to
the horizon, and what is left of it comes with each look.
"""

from __future__ import annotations

from tide.evaluation.run_options import RunOptions
from tide.protocol.act import ACTION_TYPES
from tide.protocol.base import PROTOCOL_VERSION
from tide.protocol.sheet import (
    Actions,
    Frames,
    Limits,
    ObservationLevel,
    Rules,
    ScreenSize,
    TaskInfo,
    TaskSheet,
    Timeouts,
)
from tide.tasks.contract import Task


def task_sheet(
    options: RunOptions,
    task: Task,
    goal: str,
    observation: ObservationLevel,
    *,
    seat_id: str,
    desktop_size: tuple[int, int],
    turn_limit_s: float | None = None,
    first_look_s: float | None = None,
    exit_s: float | None = None,
    hears: bool = False,
) -> TaskSheet:
    """The sheet of an episode run with ``options`` on the registered ``task``, whose description is
    ``goal`` (sandbox/task_lifecycle.py provision gives it, after the seed). ``observation`` is
    the level the agent's card names (interface/agent_card.py), which the capture takes.
    ``desktop_size`` is the screen's, in desktop pixels, as the scene capture takes it.
    ``turn_limit_s`` is how long the referee waits for a turn-based agent, to act where the world
    stands still and to look again after a result; None: for ever. The other two are the sheet's
    timeouts, None for an agent that tide does not launch. ``hears``: its frames bring the sound."""
    if options.clock == "wall":
        clock = "wall"
    else:
        # The token clock with B unlimited is the pause clock: each action lands at the tick it
        # observed.
        clock = "token" if options.token_budget is not None else "paused"
    # The keys the task's [metadata.tide] declares: a game's controls, none when it is played with
    # the mouse alone, as its goal's Controls line gives them. A web task declares none and takes
    # any key.
    keys = task.keys
    agent_ends = getattr(task, "agent_ends", False)  # not every package's task is a Task
    width, height = desktop_size
    return TaskSheet(
        protocol_version=PROTOCOL_VERSION,
        seat_id=seat_id,
        task=TaskInfo(
            goal=goal,
            category=task.category,
            user_speaks=task.user_speaks or None,
            user_answers=getattr(task, "user_answers", False) or None,
        ),
        rules=Rules(
            mode=options.interaction_mode,
            clock=clock,
            tempo=options.tempo,
            tokens_per_frame=options.token_budget,
            env_fps=options.fps,
            ended_by="agent" if agent_ends else "referee",
        ),
        screen=ScreenSize(width=width, height=height),
        frames=Frames(
            input_fps=options.model_input_fps,
            observation=observation,
            per_look=options.frames_per_look,
        ),
        actions=Actions(
            # done and fail only where the task asks the agent to say that it has finished. The referee
            # runs one as a wait either way (evaluation/kernel/turns.py, kernel/streaming.py) and ends
            # the episode when the task does.
            # key_down and key_up only where the task's [metadata.tide] asks for them, so that the
            # prompts of the other tasks stay as they were; the referee runs them on any task.
            types=[
                name
                for name in ACTION_TYPES
                if (agent_ends or name not in ("done", "fail"))
                and (task.key_down_up or name not in ("key_down", "key_up"))
            ],
            keys=None if keys is None else list(keys),
            per_turn=options.actions_per_turn,
        ),
        limits=Limits(
            # World seconds, as the referee's horizon is (evaluation/runner.py kernel_config).
            time_s=options.duration_minutes * 60 - getattr(task, "untold_s", 0.0),
            actions=options.max_actions,
            cost_usd=options.max_cost_usd,
        ),
        timeouts=Timeouts(
            first_look_s=first_look_s,
            decision_s=None if clock == "wall" else turn_limit_s,
            next_look_s=turn_limit_s if options.interaction_mode == "turn_based" else None,
            exit_s=exit_s,
        ),
        channels=("hear",) if hears else None,
    )
