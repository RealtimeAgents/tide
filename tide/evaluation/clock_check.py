"""``tide check --clock``: whether a desktop task's application keeps the time of its clock.

For the author of a task that defines app_time_s (tasks/desktop_app.py). It plays the task without
an agent, at each of TEMPOS and then on the pause clock with real pauses between the steps, through
the same start, pacer and checks as a scored run, and says how fast the application went by its own
count. At the end of each it asks the task what a run asks it then, episode_over and
evaluation_snapshot: one that needs the application running, and does not say so, fails here.
"""

from __future__ import annotations

import sys

from tide.clock import SystemClock
from tide.sandbox.actions import ENVIRONMENT_BUDGET
from tide.sandbox.budget import operation_budget
from tide.sandbox.lane import Lane
from tide.sandbox.task_lifecycle import TaskLifecycle
from tide.sandbox.tempo import pacer_class
from tide.tasks.catalog import adapter_of, load_task, task_sources
from tide.tasks.desktop_app import DesktopApp

TEMPOS = (0.5, 1.0, 2.0)
TEMPO_REAL_S = 20.0  # how long each tempo runs, real seconds
STEPS, STEP_WORLD_S, PAUSE_S = 20, 0.5, 0.5  # the pause clock's
FPS = 10
SEED = 0


def check(task_id: str, lane: Lane) -> int:
    """Try ``task_id`` out on ``lane``, which this process holds; 1 when something is wrong."""
    lane.set_task_variables()
    clock = SystemClock()
    machine = adapter_of(task_id).machine()
    refusal = _refusal(task_id, machine)
    if refusal is not None:
        print(refusal, file=sys.stderr)
        return 1
    machine.prepare()
    rows = []
    for tempo in (*TEMPOS, None):  # each on a fresh machine, as every run
        try:
            machine.start(lane)
            row = _measure(task_id, machine, tempo, clock)
        finally:
            machine.stop(lane)
        rows.append(row)
        print(_line(row), flush=True)
    print("\n" + "\n".join([HEADER, *map(_line, rows)]))
    return 1 if any(row["problems"] for row in rows) else 0


def _refusal(task_id: str, machine) -> str | None:
    task = load_task(task_sources()[task_id])
    if not isinstance(task, DesktopApp):
        return f"{task_id} is no desktop task: tide itself moves the time of a web page"
    return TaskLifecycle(task).clock_refusal("token", None, None, machine)


def _measure(task_id: str, machine, tempo: float | None, clock) -> dict:
    """One episode at ``tempo``, None for the pause clock: what was asked, what the application
    did, and what was wrong."""
    task = load_task(task_sources()[task_id])
    task.machine = machine
    lifecycle = TaskLifecycle(task)
    clock_mode = "token" if tempo is None else "wall"
    print(f"[check] {_setting(tempo)}", flush=True)
    lifecycle.provision(SEED, clock_mode, FPS, None, tempo=tempo)
    lifecycle.prepare_first_frame(clock_mode, clock)
    lifecycle.start_scored_episode(clock_mode, clock)
    problems = []
    if tempo is None:
        speed = None
        try:
            for _ in range(STEPS):
                task.advance_clock(STEP_WORLD_S * FPS)
                clock.sleep(PAUSE_S)
            task.world.check()
        except RuntimeError as exc:
            problems.append(str(exc))
    else:
        horizon_s = TEMPO_REAL_S * tempo
        origin = lifecycle.start_paced_world(horizon_s, clock)
        pacer = pacer_class(lifecycle)(
            lifecycle,
            clock=clock,
            tempo=tempo,
            fps=FPS,
            horizon_s=horizon_s,
            on_invalid=lambda record: problems.append(record["detail"]),
        )
        pacer.start(origin)
        clock.sleep(max(0.0, origin + TEMPO_REAL_S - clock.time()))
        pacer.stop(horizon_s)
        speed = pacer.stats()["measured_tempo"]
    problems += _unanswered(lifecycle, clock)
    return {"tempo": tempo, "speed": speed, "app": task.world.stats(), "problems": problems}


def _unanswered(lifecycle: TaskLifecycle, clock) -> list[str]:
    """What a run asks the task once its world stands, and gets no answer to in time."""
    problems = []
    for hook, seconds in (
        (lifecycle.end_check, ENVIRONMENT_BUDGET.wall_state_read_s),
        (lifecycle.snapshot_reader, ENVIRONMENT_BUDGET.snapshot_read_s),
    ):
        if hook is None:
            continue
        try:
            with operation_budget(hook.__name__, seconds, clock=clock):
                hook()
        except Exception as exc:  # noqa: BLE001 - what the author is told
            problems.append(f"{hook.__name__} failed in a world that stands: {exc!r}")
    return problems


HEADER = f"{'setting':<11}{'measured':>9}{'world s':>9}{'app s':>9}{'apart s':>9}  "


def _setting(tempo: float | None) -> str:
    return "pause clock" if tempo is None else f"tempo {tempo:g}"


def _line(row: dict) -> str:
    app = row["app"]
    apart = app["apart_s"]["max"] if app["apart_s"] else None
    figures = (row["speed"], app["world_s"], app["app_s"], apart)
    cells = "".join(f"{'-' if figure is None else format(figure, '.3f'):>9}" for figure in figures)
    timers = ", ".join(app["real_timers"])
    notes = [*(row["problems"] or ["ok"]), *([f"timers in real time: {timers}"] if timers else [])]
    return f"{_setting(row['tempo']):<11}{cells}  {'; '.join(notes)}"
