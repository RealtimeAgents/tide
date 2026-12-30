"""Episodes that Harbor does not run: for agents connected by hand (``tide serve``), for a person
(``tide human``), and the check of a task's clock (``tide check --clock``)."""

from __future__ import annotations

import os
import signal
import subprocess
import tempfile
import threading
from pathlib import Path

from tide.evaluation.launch import make_launch, start_command
from tide.evaluation.run_options import RunOptions
from tide.interface.agent_card import AgentCard
from tide.sandbox.lane import take_lane
from tide.sandbox.places import HERE
from tide.tasks.catalog import task_ports, task_sources
from tide.tasks.suites import named_tasks


def serve(
    tasks: list[str],
    *,
    suite: str | None,
    options: RunOptions,
    card: AgentCard,
    human: bool = False,
    place: str = HERE,
) -> int:
    """Run one episode per task, an id of ``suite`` or a folder that is played at ``place`` (suites.py
    named_tasks), each on a free lane, for agents connected by hand, or for a person (``human``); print each episode's run
    directory and its interface's address and token as they come, and return once all have ended.
    Ctrl-C stops them all, as Harbor stops a trial, and so does a SIGTERM."""
    # SIGINT too, by name: a shell's background job has it ignored, and so would its episodes.
    for stops in (signal.SIGINT, signal.SIGTERM):
        signal.signal(stops, signal.default_int_handler)
    planned = []
    try:
        for chosen, found in [named_tasks(task, suite, place) for task in tasks]:
            for task in found:
                lane, lock = take_lane(task_ports=task_ports())
                launch = make_launch(chosen, task, lane, options, card, human=human)
                planned.append((launch, lock))
    except (ValueError, RuntimeError) as exc:
        raise SystemExit(str(exc)) from None
    (Path.cwd() / "temp").mkdir(exist_ok=True)
    logs = Path(tempfile.mkdtemp(prefix="tide-serve-", dir=Path.cwd() / "temp"))
    print(f"Logs: {logs}", flush=True)
    episodes = []
    for launch, lock in planned:
        root, command = start_command(launch)
        print(f"{launch.task}\tEpisode: {card.display_name}; {launch.task}; {root}", flush=True)
        process = subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            # The episode's process alone holds the lane from here on (sandbox/lane.py).
            pass_fds=[lock.fileno()],
            # Its own process group, stopped as a whole, as Harbor stops a trial.
            start_new_session=True,
        )
        lock.close()
        relay = threading.Thread(
            target=_relay,
            args=(launch.task, process.stdout, logs / f"{launch.task}.log"),
            daemon=True,
        )
        relay.start()
        episodes.append((launch.task, process, relay))
    try:
        codes = [process.wait() for _, process, _ in episodes]
    except KeyboardInterrupt:
        print("Stopping...", flush=True)
        codes = [_stop(process) for _, process, _ in episodes]
    for (task, _, relay), code in zip(episodes, codes):
        relay.join()
        if code:
            print(f"{task}\texited with code {code}; see {logs / f'{task}.log'}", flush=True)
    return 1 if any(codes) else 0


def check_clock(task: str) -> int:
    """Run clock_check.py for ``task`` on a free lane, its output shown as it comes."""
    from tide.evaluation.clock_check import check

    if task not in task_sources():
        raise SystemExit(f"Unknown task {task}; tide list has the benches")
    try:
        lane, lock = take_lane(task_ports=task_ports())
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from None
    with lock:
        return check(task, lane)


def _relay(task: str, stream, log_path: Path) -> None:
    """Copy one episode's output into its log; show its interface's address and token (the runner's
    ``Interface:`` line), or a person's page and result (``Play:`` and ``Result:``). The token stays
    out of the log."""
    with log_path.open("w") as log:
        for line in stream:
            if line.startswith(("Interface:", "Play:", "Result:")):
                print(f"{task}\t{line.rstrip()}", flush=True)
            if not line.startswith("Interface:"):
                log.write(line)
                log.flush()


def _stop(process) -> int:
    """Stop an episode's process group: SIGINT, then SIGTERM, then SIGKILL (the bounds of Harbor's
    _terminate in harbor/integration.py); its exit code."""
    for sig, seconds in ((signal.SIGINT, 45), (signal.SIGTERM, 10), (signal.SIGKILL, None)):
        try:
            os.killpg(process.pid, sig)
        except (ProcessLookupError, PermissionError):  # macOS refuses it where all have ended
            break
        try:
            return process.wait(seconds)
        except subprocess.TimeoutExpired:
            continue
    return process.wait()
