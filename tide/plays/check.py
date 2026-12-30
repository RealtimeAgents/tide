"""``tide check``: play a task's scripted plays and compare how each ended with how it must end.

A task states its plays in ``tests/plays.py``, beside its scorer. No task server serves that
directory, so an agent never sees it. The file has two names:

    SEEDS = (42, 1, 2)
    PLAYS = {"reference": (reference, "pass"), "too-late": (too_late, "fail")}

A play is a function of the seed that returns its actions, ``(seconds, type, parameters)`` in order
of time (player.py), and the outcome it must end in: pass, fail or timeout. The function may import
the task's own engine to learn what the seed decides; nothing is read during the episode.

- A play that must pass is played at every seed, any other at the first.
- ``<play>-blind`` replays the first seed's actions of a play that must pass at each other seed. It
  must not pass: a task it solves does not need looking at.
- ``idle`` and ``random`` (player.py) are played at the first seed and must not pass.

Each task is one Harbor job of ``tide run``, with one agent per play and seed.
"""

from __future__ import annotations

import importlib.util
import json
import shlex
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import yaml
from pydantic import ValidationError

from tide.evaluation.harbor.job_file import CONNECTS
from tide.evaluation.harbor.results import job_results
from tide.protocol.act import DesktopAction
from tide.tasks.catalog import task_sources
from tide.tasks.folder import by_name, folders_in

NOT_PASS = "not pass"
EXPECTED = ("pass", "fail", "timeout")
# Frames per second handed to the player, which uses none after the first. An action waits for a
# capture under way, so there is next to none.
CAPTURE_FPS = 0.001


@dataclass(frozen=True)
class Play:
    name: str
    seed: int
    actions: str | None  # as JSON; None for the random player
    expected: str

    def ended_as_expected(self, outcome: str) -> bool:
        if self.expected == NOT_PASS:
            return outcome in ("fail", "timeout")
        return outcome == self.expected


def load_plays(directory: Path) -> list[Play]:
    """The plays of the task package ``directory``, tide's own among them."""
    path = directory / "tests/plays.py"
    if not path.is_file():
        raise SystemExit(f"{path}: no such file; a task states its plays there")
    spec = importlib.util.spec_from_file_location(f"plays_of_{directory.name}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    first, *others = module.SEEDS
    plays = []
    for name, (script, expected) in module.PLAYS.items():
        if expected not in EXPECTED:
            raise SystemExit(f"{path}: {name} must end in one of {EXPECTED}, not {expected!r}")
        actions = _actions(path, name, script(first))
        plays.append(Play(name, first, actions, expected))
        if expected == "pass":
            for seed in others:
                plays.append(Play(name, seed, _actions(path, name, script(seed)), expected))
            for seed in others:
                plays.append(Play(f"{name}-blind", seed, actions, NOT_PASS))
    plays.append(Play("idle", first, "[]", NOT_PASS))
    plays.append(Play("random", first, None, NOT_PASS))
    return plays


def _actions(path: Path, name: str, actions: list) -> str:
    """A play's actions as the player's file has them, each checked as the interface will."""
    last = 0
    for at, kind, parameters in actions:
        try:
            DesktopAction(type=kind, parameters=parameters)
        except ValidationError as exc:
            raise SystemExit(f"{path}: {name} at {at}: {exc}") from None
        if at < last:
            raise SystemExit(f"{path}: {name}: the action at {at} comes after the one at {last}")
        last = at
    return json.dumps(actions)


def check(
    tasks: list[str], options: list[str], run: Callable[[list[str], list[dict]], object]
) -> int:
    """Play the tasks' plays, one job of ``tide run`` after another, and print how each ended;
    1 when one did not end as it must. ``options`` go to ``tide run``, which ``run`` starts with all its arguments and
    the options of each agent that is to play: the job's file has the first alone, as tide run takes one."""
    if own := {"--jobs-dir", "-o", "--job-name"}.intersection(o.partition("=")[0] for o in options):
        raise SystemExit(f"tide check puts its jobs into temp/plays: leave out {', '.join(own)}")
    directories = {}  # by what tide run calls the task: its id, or its folder
    for task in map(by_name, tasks):
        if folders := folders_in(task):
            stated = [each for each in folders if (each / "tests/plays.py").is_file()]
            if len(folders) > 1 and len(stated) < len(folders):
                print(
                    f"{task}: {len(folders) - len(stated)} of {len(folders)} tasks state no plays"
                )
                folders = stated
            directories.update((str(folder), folder.resolve()) for folder in folders)
        elif task in task_sources():
            directories[task] = task_sources()[task].directory
        else:
            raise SystemExit(f"No registered task catalog has {task}, and it is no folder of tasks")
    # Every file is read before anything runs.
    planned = {task: load_plays(directory) for task, directory in directories.items()}
    met = True
    for task, plays in planned.items():
        text, as_stated = _report(task, plays, _play(task, plays, options, run))
        print(text, flush=True)
        met = met and as_stated
    return 0 if met else 1


def _play(task: str, plays: list[Play], options: list[str], run) -> dict[tuple, list[dict]]:
    """Run ``plays`` as one job in temp/plays; the trials of each seed and script."""
    scripts = Path.cwd() / "temp/plays-scripts"
    scripts.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix=f"{Path(task).name}-", dir=scripts))
    job = Path.cwd() / "temp/plays" / folder.name
    agents, cards = [], {}
    for play in plays:
        # A script that ignores the seed is its own blind replay: one trial tells of both.
        if (play.seed, play.actions) in cards.values():
            continue
        card = folder / f"{play.name}-{play.seed}.yaml"
        identity = {"name": play.name, "version": "1", "observation": "screenshot"}
        card.write_text(yaml.safe_dump(identity))
        cards[str(card)] = (play.seed, play.actions)
        command = [sys.executable, "-m", "tide.plays.player", "--address", "{address}"]
        command += ["--token", "{token}", "--run-dir", "{run_dir}"]
        if play.actions is None:
            command += ["--random", str(play.seed)]
        else:
            script = folder / f"{play.name}-{play.seed}.json"
            script.write_text(play.actions)
            command += ["--actions", str(script)]
        kwargs = {
            "agent_card": str(card),
            "agent_command": shlex.join(command),
            "seed": play.seed,
            "interaction_mode": "streaming",
            "model_input_fps": CAPTURE_FPS,
        }
        agents.append(kwargs)
    config = folder / "job.yaml"
    first = {"import_path": CONNECTS, "kwargs": agents[0]}
    # It reads as a job that Harbor kept, which leaves out what is as Harbor has it by itself: four at a time.
    ours = {"n_concurrent_trials": 1, "retry": {"max_retries": 1}}
    config.write_text(yaml.safe_dump({"agents": [first], **ours}, sort_keys=False))
    arguments = ["-c", str(config), "--task", task, *options]
    run([*arguments, "--jobs-dir", str(job.parent), "--job-name", job.name], agents)
    trials = {}
    for trial in job_results(job)["trials"]:
        directory = job / trial["name"]
        agent = json.loads((directory / "config.json").read_text())["agent"]
        outcome = {
            "outcome": trial["status"].lower(),
            "detail": _detail(directory, trial["error_reason"]),
        }
        trials.setdefault(cards[agent["kwargs"]["agent_card"]], []).append(outcome)
    lost = [{"outcome": "error", "detail": f"it was not played; see {job}"}]
    return {play: trials.get(play, lost) for play in cards.values()}


def _detail(trial: Path, error: str | None) -> str:
    """Why the episode stopped, and how the script's actions landed."""
    if error is not None:
        return f"{error}; see {trial}"
    records = trial / "agent/benchmark"
    stopped = json.loads((records / "run_summary.json").read_text())["stop_reason"]
    late, landed, refused = 0.0, 0, 0
    for line in (records / "episode_trace.jsonl").read_text().splitlines():
        record = json.loads(line)["payload"]
        if record.get("kind") != "ActionResolved":
            continue
        action = record["data"]
        if action["status"] in ("applied", "wait"):
            landed += 1
            late = max(late, action["started_at"] - float(action["call_id"].partition("@")[2]))
        else:
            refused += 1
    text = f"{stopped}; {landed} actions"
    if landed:
        text += f", at most {late:.3f} s late"
    if refused:
        text += f", {refused} not applied"
    return text


def _report(task: str, plays: list[Play], trials: dict[tuple, list[dict]]) -> tuple[str, bool]:
    """The task's table, and whether every play ended as it must."""
    lines, met = [task], True
    for play in plays:
        for trial in trials[play.seed, play.actions]:
            ok = play.ended_as_expected(trial["outcome"])
            met = met and ok
            lines.append(
                f"  {'ok      ' if ok else 'MISMATCH'}  {play.name:<24} seed {play.seed:<6} "
                f"expected {play.expected:<9} actual {trial['outcome']:<8} {trial['detail']}"
            )
    return "\n".join(lines), met
