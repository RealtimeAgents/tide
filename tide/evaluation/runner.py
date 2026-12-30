from __future__ import annotations

# Loop
"""The decision loop main() runs: run_stream drives one episode on the event kernel's shell
(evaluation/shell.py), or a streaming one on the streaming shell (evaluation/streaming_shell.py), with
what the kernel takes of the run's options (kernel_config)."""
import traceback as traceback
from dataclasses import fields

from tide.clock import episode_clocks
from tide.evaluation.kernel.messages import Message
from tide.evaluation.kernel.streaming import StreamingConfig
from tide.evaluation.kernel.turns import TurnConfig
from tide.evaluation.run_options import RunOptions
from tide.evaluation.shell import run_episode
from tide.evaluation.streaming_shell import run_streaming_episode

from tide.entity.config import RunnerTimingConfig
from tide.entity.records import TraceEvent


def kernel_config(options: RunOptions, *, messages=()) -> TurnConfig | StreamingConfig:
    """What the kernel runs of a run's ``options``, and ``messages``, what the user says in the middle
    of the task (kernel/messages.py). A field of its configuration that has an option's name gets the
    option, so that a new one is written there and not here; the others are the kernel's own names
    and units. The two frame rates stay rates: tick lengths would give them back only to within an
    ulp."""
    config = StreamingConfig if options.interaction_mode == "streaming" else TurnConfig
    values = {
        **options.record(),
        "clock_mode": options.clock,
        "duration_s": options.duration_minutes * 60,
        "env_fps": options.fps,
        "input_fps": options.model_input_fps,
        "tokens_per_frame": options.token_budget,
        "timing": RunnerTimingConfig.from_environ(),
        "messages": messages,
    }
    return config(**{f.name: values[f.name] for f in fields(config) if f.name in values})


def run_stream(agent, env, config, *, clocks, log=print, trace=None, inputs_log=None):
    """Run one episode as ``config`` says (kernel_config) and return how it came out
    (episode_end.py EpisodeResult), its timeline with it. ``clocks`` are the episode's
    (tide/clock.py). ``inputs_log`` is where the shell records what the kernel was given, to replay
    it; the streaming shell keeps none, and its episode has no turns, so its timeline is empty: its
    run summary's streaming section stands in."""
    if isinstance(config, StreamingConfig):
        return run_streaming_episode(agent, env, config, clocks=clocks, log=log, trace=trace)
    return run_episode(
        agent, env, config, clocks=clocks, log=log, trace=trace, inputs_log=inputs_log
    )


# Episode runner
"""End-to-end runner of one agent's episode on the real desktop container. The agent is another
process, which plays through the episode's interface (interface/agent_process.py); its card
identifies the run.

Token-clock decisions are charged by the output tokens the agent reports and wall-clock decisions
by latency; the world advances by that delay before the proposed action can land. Desktop
lifecycle and task scoring use their shared owners.

Usage: python -m tide.evaluation.runner --launch FILE --run-id NAME --results-dir DIR
Harbor (harbor/integration.py) and tide serve (harbor/by_hand.py) write the launch file and start the
runner on it (launch.py start_command).
"""
import argparse as argparse
import json as json
import logging as logging
import os as os
import sys as sys
from datetime import datetime as datetime
from pathlib import Path as Path

import yaml

from tide.entity.actions import DESKTOP_SIZE
from tide.sandbox.lane import Lane
from tide.sandbox.observation.capture import BrowserSceneCapture
from tide.sandbox.observation.desktop_capture import DesktopSceneCapture
from tide.sandbox.actions import GuestEnvironment
from tide.sandbox.apptainer import graphics_mode, recording_encoder
from tide.sandbox.task_lifecycle import EnvironmentInvalidError
from tide.sandbox.task_lifecycle import TaskLifecycle
from tide.sandbox.tempo import pacer_class
from tide.sandbox.watch import stood_still
from tide.evaluation.launch import deaf, read_launch, stop_lane
from tide.evaluation.records.reporting import capture_generation_artifact
from tide.evaluation.records.reporting import conclude
from tide.evaluation.records.reporting import evaluator_failure
from tide.evaluation.records.reporting import run_identity
from tide.evaluation.records.reporting import save_evaluation
from tide.evaluation.records.reporting import summarize_spend
from tide.evaluation.records.reporting import summary_options
from tide.evaluation.records.run_records import write_json
from tide.evaluation.records.usage import (
    decisions_by_action,
    reported_output_tokens,
    summarize_usage,
)
from tide.evaluation.token_accounting import TokenAccounting
from tide.evaluation.config import OUTPUT_CLOCK_POLICY
from tide.evaluation.config import config_fingerprint
from tide.evaluation.config import run_config
from tide.evaluation.config import harness_fingerprint, harness_version
from tide.evaluation.records.reporting import summarize_run_metrics
from tide.evaluation.records.reporting import summarize_streaming
from tide.evaluation.records.reporting import EpisodeTrace
from tide.evaluation.records.reporting import episode_outcome
from tide.entity.records import canonical_sha256
from tide.tasks.adapters import declared_images
from tide.tasks.catalog import load_task, task_adapter
from tide.tasks.conversation import in_one_sentence
from tide.interface.agent_process import PROTOCOL_VERSION_REFUSED, AgentStartError
from tide.interface.agent_process import ExternalAgent
from tide.interface.human import HumanPlayer
from tide.interface.look import INTERACTABLES_PROTOCOL
from tide.interface.sheet import task_sheet
from tide.interface.streaming import StreamingAccess
from tide.interface.turns import TurnAccess

# The agent's episode (launch file ``agent``), in real seconds. How long an agent the runner launches
# may take to its first look; how long past the horizon its requests may wait; how long the access
# layer keeps an action's result after the end, and how long the agent has to exit on its own after
# it, and then once more after it is told to.
AGENT_START_S = 120.0
AGENT_MARGIN_S = 60.0
AGENT_RETENTION_S = 60.0
AGENT_EXIT_S = 10.0
# The longest an episode on the wall clock may have run before the agent can play; a page that loads
# and a game that starts take 1 to 5 s.
EPISODE_START_S = 10.0


def task_clock_tokens_per_frame(tokens_per_frame, env_fps, model_input_fps):
    """B in the task clock's frames, which are environment ticks. The task clock records
    tokens_per_frame times its fps, the environment's, as the tokens per world second
    (tide/tasks/contract.py clock_snapshot), which is then B times the model-input
    fps; at equal rates it gets B as given."""
    if tokens_per_frame is None or env_fps == model_input_fps:
        return tokens_per_frame
    return tokens_per_frame * model_input_fps / env_fps


def _metric_avg(env, name):
    values = list(getattr(env, name, []) or []) if env is not None else []
    return round(sum(values) / len(values), 6) if values else None


def _metric_max(env, name):
    values = list(getattr(env, name, []) or []) if env is not None else []
    return round(max(values), 6) if values else None


def _effective_capture_fps(env):
    values = list(getattr(env, "capture_times", []) or []) if env is not None else []
    if len(values) < 2 or values[-1] <= values[0]:
        return None
    return round((len(values) - 1) / (values[-1] - values[0]), 6)


def _invalid_snapshot(snapshot):
    if not isinstance(snapshot, dict):
        return "snapshot_not_an_object"
    state = snapshot.get("state")
    if not isinstance(state, dict) or not state:
        return "snapshot_missing_environment_state"
    if state.get("ok") is False:
        return "snapshot_environment_unhealthy"
    evaluation = snapshot.get("evaluation")
    if isinstance(evaluation, dict) and evaluation.get("error"):
        return "snapshot_evaluator_error"
    return None


# Capture, simulated-time advancement, and action execution live in tide.sandbox.actions.


def _parser() -> argparse.ArgumentParser:
    """The runner's arguments, as main() parses them and the emergency summary reads them: the
    launch file, which gives everything the episode runs, and where the episode's results go."""
    p = argparse.ArgumentParser()
    p.add_argument(
        "--launch",
        type=Path,
        required=True,
        help="the launch file (evaluation/launch.py): the run options, the task and the agent",
    )
    p.add_argument("--run-id", default=None)
    p.add_argument("--results-dir", default="results")
    p.add_argument(
        "--report-root", type=Path, help="Episode launch directory to validate and report"
    )
    p.add_argument("--report-output", type=Path, help="Also write the episode report here")
    return p


def main():
    a = _parser().parse_args()
    launch = read_launch(a.launch)
    options = launch.options
    # The agent the run is: its card's level fixes what each frame carries.
    card = launch.agent_card
    # options.fps is the environment's frame rate (task clock, ticks, loop, scored world time);
    # options.model_input_fps the rate of the frames the agent is fed (B, the task sheet).
    env_fps, model_input_fps = options.fps, options.model_input_fps
    tokens_per_frame = options.token_budget
    lane = Lane(launch.lane)
    lane.set_task_variables()
    # The run was checked before the launch file was written (launch.py make_launch), which the
    # runner runs as written.
    suite = launch.load_suite()
    source = suite.source(launch.task, options.language)
    ctask = load_task(source)
    lifecycle = TaskLifecycle(ctask)
    # A task that opens no browser has no page whose structure a frame could carry.
    if lifecycle.debug_port is None and card.observation != "screenshot":
        raise ValueError(
            f"Task {launch.task} opens no browser and is observed by screenshot alone; "
            f"{card.display_name} observes at {card.observation!r}"
        )
    clocks = episode_clocks(options.clock, env_fps, options.tempo)
    run_id = a.run_id or datetime.fromtimestamp(clocks.operational.time()).strftime("%Y%m%d_%H%M%S")
    run_dir = Path(a.results_dir) / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    episode_trace = EpisodeTrace(
        run_dir / "episode_trace.jsonl", run_id=run_id, clock=clocks.operational
    )
    episode_trace.emit(
        TraceEvent.EPISODE_STARTED,
        {
            "task_id": launch.task,
            "agent_id": card.id,
            "agent_name": card.display_name,
            "played_by": launch.played_by,
            "options": options.record(),
            "graphics_mode": graphics_mode(),
            "recording_encoder": recording_encoder(),
        },
    )

    adapter = task_adapter(source)
    machine = adapter.machine()
    machine.prepare()
    if a.report_root:
        from tide.sandbox.apptainer import build_image
        from tide.evaluation.records.reporting import prepare_episode_report

        for image in declared_images(adapter):
            build_image(image)
        prepare_episode_report(launch, suite, results_dir=a.results_dir)
    machine.start(lane)
    sound = None if deaf(options, card, machine) else machine.listen()
    ctask.machine, ctask.episode_dir = machine, run_dir
    ctask.person = launch.played_by is not None
    frames_dir = run_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)

    # Initialize bookkeeping before setup so early failures produce a summary
    # and the finally block can release resources.
    task = None
    agent = None
    env = None
    pacer = None  # what moves the world under a tempo
    frozen_snapshot = None
    result = None  # how the episode came out, as its shell hands it back
    timeline = []
    verification = None
    error = None
    generation_artifact = None
    artifact_error = None
    evaluation_path = None
    environment_invalid = False
    invalid_runs = []  # every failure main() finds, in the order found
    scene_capture = None
    loop_time_s = None
    _recorder_on = False
    active_loop = None
    harness_hash = harness_fingerprint()
    runtime_config = None
    runtime_config_hash = None
    t0 = clocks.operational.time()
    run_stage = "environment_setup"
    try:
        # -------- provision the registered task --------
        task, url = lifecycle.provision(
            options.seed,
            options.clock,
            env_fps,
            task_clock_tokens_per_frame(tokens_per_frame, env_fps, model_input_fps),
            tempo=options.tempo,
        )
        if url:
            machine.open_page(url, lifecycle.debug_port)
        clocks.operational.sleep(5)

        # -------- prepare the agent's first frame --------
        def open_capture(observation):
            # A task that opened no browser: its frames are the screenshot alone.
            if lifecycle.debug_port is None:
                return DesktopSceneCapture(
                    machine, ctask, desktop_size=DESKTOP_SIZE, clock=clocks.operational
                )
            return BrowserSceneCapture(
                machine,
                ctask,
                debug_port=lifecycle.debug_port,
                desktop_size=DESKTOP_SIZE,
                observation=observation,
                clock=clocks.operational,
            )

        setup = AgentSetup()
        try:
            set_up_agent(
                setup,
                lifecycle,
                observation=card.observation,
                clock_mode=options.clock,
                open_capture=open_capture,
                clock=clocks.operational,
            )
        finally:
            # The cleanup below closes what setup made, also when one of its steps failed.
            environment_invalid = setup.environment_invalid
            scene_capture = setup.scene_capture

        runtime_config = run_config(options, source)
        runtime_config_hash = config_fingerprint(runtime_config)
        write_json(
            run_dir / "run_config.json",
            {
                **runtime_config,
                "harness_version": harness_version(harness_hash),
                "harness_hash": harness_hash,
                "runtime_config_hash": runtime_config_hash,
            },
        )

        horizon_s = options.duration_minutes * 60
        # How long the horizon lasts in real time on the wall clock, whose world may run at a tempo.
        real_horizon_s = horizon_s / (options.tempo or 1.0)
        # The agent connects now, and the episode's clock starts at its first look.
        run_stage = "agent_setup"
        launched = launch.agent_command is not None
        watchdog_s = RunnerTimingConfig.from_environ().provider_watchdog_s  # off at 0 or less
        sheet = task_sheet(
            options,
            ctask,
            task,
            card.observation,
            seat_id="seat-0",
            desktop_size=DESKTOP_SIZE,
            turn_limit_s=watchdog_s if watchdog_s > 0 else None,
            first_look_s=AGENT_START_S if launched else None,
            exit_s=AGENT_EXIT_S if launched else None,
            hears=sound is not None,
        )
        if options.interaction_mode == "streaming":
            access = StreamingAccess(
                clocks,
                sheet,
                retention_s=AGENT_RETENTION_S,
                finished=lifecycle.agent_finished,
                asked=lifecycle.agent_asks,
                sound=sound,
            )
        else:
            access = TurnAccess(
                clocks.operational,
                sheet,
                confirm_timeout_s=sheet.timeouts.next_look_s,
                retention_s=AGENT_RETENTION_S,
                finished=lifecycle.agent_finished,
                asked=lifecycle.agent_asks,
                sound=sound,
                lands_after_s=(options.action_delay_s or 0.0) / (options.tempo or 1.0),
            )
        # The card the run records, which the launch command may name ({card}).
        card_file = run_dir / "agent_card.yaml"
        card_file.write_text(yaml.safe_dump(card.model_dump(mode="json"), sort_keys=False))
        if launch.played_by is not None:
            agent = HumanPlayer(
                access,
                clocks.operational,
                port=lane.interface_port,
                episode_dir=run_dir,
                machine=machine,
                environment=lambda: env,
                task=ctask,
            )
            agent.start()
        else:
            agent = ExternalAgent(
                access,
                clocks.operational,
                command=launch.agent_command,
                name=f"{card.name} {card.version}",
                card=card_file,
                port=lane.interface_port,
                episode_dir=run_dir,
                answer_s=real_horizon_s + AGENT_MARGIN_S,
                exit_s=AGENT_EXIT_S,
            )
            agent.start(sheet.timeouts.first_look_s)
        run_stage = "environment_setup"

        # Restart time-sensitive wall-clock tasks only once the agent has looked
        # (TaskLifecycle.start_scored_episode). Record only after that; the first-frame PTS and
        # explicit active boundaries remove the small recorder startup margin.
        _recorder_on = machine.start_recording(run_dir)
        try:
            wall_start_time, episode_start = lifecycle.start_scored_episode(
                options.clock, clocks.operational
            )
        except EnvironmentInvalidError:
            environment_invalid = True
            raise

        # -------- environment budget --------
        if options.clock == "token":
            deadline = None
        else:
            if options.tempo is not None:
                # The world stands at its start until the shell starts the pacer: it begins now.
                # An application runs from here on by itself.
                wall_start_time = lifecycle.start_paced_world(horizon_s, clocks.operational)
                clocks.semantic.anchor(wall_start_time)
            wall_start_time = wall_start_time or clocks.semantic.time()
            deadline = wall_start_time + real_horizon_s
        env = GuestEnvironment(
            machine,
            ctask,
            frames_dir=frames_dir,
            stop_check=lifecycle.end_check,
            scene_capture=scene_capture,
            action_audit_path=run_dir / "action_lifecycle.jsonl",
            clock_mode=options.clock,
            wall_start_time=wall_start_time,
            clocks=clocks,
        )
        env.message_conditions = {
            number: message.when
            for number, message in enumerate(lifecycle.user_messages)
            if message.when is not None
        }

        def received(numbers, at_s):
            for number in numbers:
                if number >= len(lifecycle.user_messages):  # an answer to a question
                    continue
                if (tell := lifecycle.user_messages[number].received) is not None:
                    tell(at_s)

        env.on_messages_received = received
        ctask.tell_said, ctask.say = env.say_messages, env.say
        if options.tempo is not None:
            pacer = env.pacer = pacer_class(lifecycle)(
                lifecycle,
                clock=clocks.operational,
                tempo=options.tempo,
                fps=env_fps,
                horizon_s=horizon_s,
                # The shell's, which it sets before it starts the pacer.
                on_invalid=lambda record: env.on_invalid(record),
            )

        # -------- run the streaming loop --------
        _loop_t0 = clocks.operational.time()
        # On the wall clock the task runs from its origin: what tide still takes until the agent can
        # play counts against the agent.
        if options.clock == "wall" and _loop_t0 - wall_start_time > EPISODE_START_S:
            environment_invalid = True
            raise EnvironmentInvalidError(
                f"the agent could play only {_loop_t0 - wall_start_time:.1f} s after the episode began"
            )
        run_stage = "inference"
        _active_start = wall_start_time if options.clock == "wall" else _loop_t0
        episode_trace.emit(
            "ActiveLoopStarted",
            {
                "start_unix_s": _active_start,
                "loop_entered_unix_s": _loop_t0,
                "deadline_unix_s": deadline,
                "clock_mode": options.clock,
                "episode_start": episode_start,
            },
        )
        load = machine.load()
        try:
            result = run_stream(
                agent,
                env,
                kernel_config(
                    options,
                    messages=tuple(Message(m.text, m.at_s) for m in lifecycle.user_messages),
                ),
                log=lambda m: print(m, flush=True),
                trace=episode_trace,
                clocks=clocks,
                inputs_log=run_dir / "kernel_inputs.jsonl",
            )
            timeline, error = result.timeline, result.loop_error
        finally:
            loads = load.end()
            if stopped := stood_still(loads):
                invalid_runs.append(
                    {"category": "environment", "reason": "machine_stood_still", "detail": stopped}
                )
            # The agent's run window is recorded even when the loop ends in an error.
            # Physical diagnostic only; the token-clock horizon is simulated and does not bound wall time.
            loop_time_s = round(clocks.operational.time() - _loop_t0, 1)
            _now = clocks.operational.time()
            # When the snapshot read began; now if none did, or the loop raised.
            _active_end = (
                _now
                if result is None or result.active_end_unix_s is None
                else result.active_end_unix_s
            )
            active_loop = {
                "start_unix_s": _active_start,
                "end_unix_s": _active_end,
                "loop_entered_unix_s": _loop_t0,
                "deadline_unix_s": deadline,
                "episode_start": episode_start,
                # Setup between the task's scored origin and the scheduler's first observation.
                "start_overhead_s": (_loop_t0 - wall_start_time)
                if options.clock == "wall"
                else 0.0,
                "active_wall_time_s": _active_end - _active_start,
                "clock_mode": options.clock,
                "horizon_s": options.duration_minutes * 60,
                **({} if pacer is None else {"tempo": options.tempo, "pacer": pacer.stats()}),
            }
            write_json(run_dir / "active-loop.json", active_loop)
            episode_trace.emit("ActiveLoopEnded", active_loop)
        machine.stop_recording(run_dir, frames_dir, model_input_fps)
        _recorder_on = False
        # INFERENCE/EVAL BOUNDARY: run_stream freezes live scorer input at the latched terminal tick,
        # before it releases held keys or mouse buttons. Consume that exact snapshot here, before
        # agent close or verifier work.
        try:
            if result.snapshot_error:
                raise RuntimeError(result.snapshot_error)
            if result.snapshot_captured:
                frozen_snapshot = result.snapshot
                if result.user_messages:
                    # The task scores how the agent took them.
                    frozen_snapshot = {
                        **frozen_snapshot,
                        "user_messages": list(result.user_messages),
                    }
            snapshot_invalid_reason = _invalid_snapshot(frozen_snapshot)
            if snapshot_invalid_reason:
                invalid_runs.append(
                    {
                        "category": "environment",
                        "reason": snapshot_invalid_reason,
                        "detail": json.dumps(frozen_snapshot, default=str)[:2000],
                    }
                )
            episode_trace.emit(
                TraceEvent.SNAPSHOT_FROZEN,
                {
                    "kind": (frozen_snapshot or {}).get("kind"),
                    "snapshot_sha256": canonical_sha256(frozen_snapshot),
                    "artifact": "generation_artifact/task_state.json",
                    "valid": snapshot_invalid_reason is None,
                    "invalid_reason": snapshot_invalid_reason,
                    "environment_tick": env.tick_index() if env is not None else None,
                },
            )
            episode_trace.checkpoint()
        except Exception:
            detail = traceback.format_exc()
            failure = {
                "category": "environment",
                "reason": "evaluation_snapshot_failed",
                "detail": detail,
            }
            invalid_runs.append(failure)
            episode_trace.emit(TraceEvent.RUN_INVALIDATED, failure)
            print("[invalid-run] evaluation snapshot failed:\n" + detail, flush=True)
        try:
            generation_artifact = capture_generation_artifact(
                run_dir,
                clock=clocks.operational,
                identity=run_identity(
                    launch,
                    suite,
                    harness_hash=harness_hash,
                    runtime_config_hash=runtime_config_hash,
                ),
                ctask=ctask,
                runtime_config=runtime_config,
                snapshot=frozen_snapshot,
            )
            print("[artifact] generation state saved before eval", flush=True)
        except Exception:
            artifact_error = traceback.format_exc()
            print(
                "[artifact] capture failed (evaluation will continue):\n" + artifact_error,
                flush=True,
            )

        try:
            agent.close()
        except Exception:
            invalid_runs.append(
                {
                    "category": "agent",
                    "reason": "agent_close_failed",
                    "detail": traceback.format_exc(),
                }
            )

        run_stage = "evaluation"
        if frozen_snapshot is None:
            # The run is invalid for its snapshot already, and nothing read since is its state.
            evaluation_path = str(save_evaluation(run_dir, None, error="no frozen snapshot"))
        else:
            try:
                # score the FROZEN snapshot (== the artifact), not a fresh post-cleanup live read
                verification = lifecycle.evaluate(frozen_snapshot)
                unscorable = evaluator_failure(verification)
                if unscorable is None:
                    if "steps" not in verification:
                        took_s = active_loop["active_wall_time_s"]
                        verification = in_one_sentence(verification, task, took_s)
                    verification |= loads
                if unscorable is not None:
                    invalid_runs.append(unscorable)
                evaluation_path = str(save_evaluation(run_dir, verification))
                episode_trace.emit(
                    TraceEvent.SCORE_PRODUCED,
                    {
                        "valid": unscorable is None,
                        "invalid_reason": None if unscorable is None else unscorable["reason"],
                        # This evaluation's, which no failure found before it changes.
                        "resolved": None if unscorable is not None else verification["resolved"],
                        "verification": verification,
                        "artifact": "evaluation.json",
                    },
                )
                episode_trace.checkpoint()
            except Exception:
                _eval_error = traceback.format_exc()
                failure = {
                    "category": "evaluator",
                    "reason": "evaluation_exception",
                    "detail": _eval_error,
                }
                invalid_runs.append(failure)
                episode_trace.emit(TraceEvent.RUN_INVALIDATED, failure)
                evaluation_path = str(save_evaluation(run_dir, None, error=_eval_error))
                print("[invalid-run] evaluator exception:\n" + _eval_error, flush=True)
    except Exception as failed:
        error = traceback.format_exc()
        # What the user has to update, in one sentence, and no failure of the agent's.
        refused = isinstance(failed, AgentStartError) and failed.reason == PROTOCOL_VERSION_REFUSED
        if refused:
            error = failed.detail
        invalid_runs.append(
            {
                "category": (
                    "harness"
                    if refused
                    else "environment"
                    if isinstance(failed, EnvironmentInvalidError)
                    or run_stage == "environment_setup"
                    else "agent"
                    if run_stage == "agent_setup"
                    else "evaluator"
                    if run_stage == "evaluation"
                    else "runner"
                ),
                "reason": (
                    "environment_preflight_failed"
                    if environment_invalid
                    else failed.reason
                    if isinstance(failed, AgentStartError)
                    else "run_exception"
                ),
                "detail": error,
            }
        )
        print("RUN ERROR\n" + error, flush=True)
        if evaluation_path is None:
            try:
                evaluation_path = str(save_evaluation(run_dir, None, error=error))
            except Exception:
                pass
    finally:
        # Stop recording and close the agent even when setup or scoring fails.
        # The shared container remains available for subsequent runs.
        # The shell stopped the pacer for the snapshot, unless it raised before: that error is the
        # run's, not one of an application that can no longer be frozen either.
        if pacer is not None:
            try:
                pacer.stop()
            except Exception:
                pass
        if _recorder_on:
            try:
                machine.stop_recording(run_dir, frames_dir, model_input_fps)
            except Exception:
                pass
        try:
            if agent is not None:
                agent.close()
        except Exception:
            invalid_runs.append(
                {
                    "category": "agent",
                    "reason": "agent_close_failed",
                    "detail": traceback.format_exc(),
                }
            )
        try:
            if scene_capture is not None:
                scene_capture.close()
        except Exception:
            invalid_runs.append(
                {
                    "category": "environment",
                    "reason": "cdp_close_failed",
                    "detail": traceback.format_exc(),
                }
            )
        try:
            ctask.close()
        except Exception:
            invalid_runs.append(
                {
                    "category": "environment",
                    "reason": "task_close_failed",
                    "detail": traceback.format_exc(),
                }
            )
        try:
            episode_trace.checkpoint()
        except Exception:
            invalid_runs.append(
                {
                    "category": "harness",
                    "reason": "episode_trace_checkpoint_failed",
                    "detail": traceback.format_exc(),
                }
            )
    # The environment latches a failure only while the episode runs, before any main() finds:
    # the shell's verdict, or what the environment latched itself when the loop raised.
    if result is not None:
        latched_invalid = result.invalid_run
    else:
        latched_invalid = getattr(env, "_invalid_run", None) if env is not None else None
    if latched_invalid is not None:
        invalid_runs.insert(0, latched_invalid)
    # A failure building the summary leaves one that says so (_write_emergency_summary).
    try:
        deltas = [x[2] for x in timeline]
        tok = {"output_tokens": None, "responses": 0}
        settlements = result.settlements if result is not None else ()
        token_accounting = TokenAccounting(settlements).summary() if settlements else None
        if token_accounting is not None:
            tok = {
                "output_tokens": token_accounting["counts"]["provider_output_tokens"]["total"],
                "responses": token_accounting["responses"],
            }
        # The calls given up on count here with the results that came back late.
        spent = TokenAccounting(settlements, spent=True)
        spend_accounting = summarize_spend(
            spent.summary() if settlements else None, given_up=spent.given_up
        )
        # The agent's own usage file, final now that the agent has exited (agent.close above).
        usage = summarize_usage(
            run_dir, reported_output_tokens(settlements), decisions_by_action(settlements)
        )
        # The stop reason and the end time are LATCHED by the shell at loop exit (EpisodeResult
        # stop_reason, termination_record), so cleanup that crosses the deadline rewrites
        # neither a real environment terminal state into time_limit nor the episode's length.
        # Any invalid run reports "invalid_run" (reporting.conclude), one that failed in the
        # setup above too: a run without a failure ran its episode. Only a failure to set up
        # that main() lets out reports "setup_error", in the emergency summary
        # (_write_emergency_setup_summary).
        latched = result.stop_reason if result is not None else None
        termination = result.termination_record if result is not None else None
        stopped = latched or "unknown"
        world_time_s = termination["end_s"] if termination is not None else None
        # The trace holds every record the episode wrote, checkpointed above. A streaming run's
        # streaming section, read from it, that cannot be read leaves the run unscored, as the run
        # metrics below then count it.
        streaming = None
        try:
            if options.interaction_mode == "streaming":
                streaming = summarize_streaming(run_dir / "episode_trace.jsonl")
        # A record written in part has the next one after it on its line (EpisodeTrace.emit).
        except json.JSONDecodeError:
            invalid_runs.append(
                {
                    "category": "harness",
                    "reason": "streaming_summary_failed",
                    "detail": traceback.format_exc(),
                }
            )
        # How the run concludes from what it found so far, which its run metrics count.
        conclusion = conclude(invalid_runs, verification, stop_reason=stopped)
        try:
            run_metrics = summarize_run_metrics(
                run_dir / "action_lifecycle.jsonl",
                total_decisions=len(timeline),
                solved=conclusion.solved,
                clock_mode=options.clock,
                tokens_per_frame=tokens_per_frame,
                fps=model_input_fps,
                termination=termination,
                horizon_s=options.duration_minutes * 60,
            )
        except Exception:
            metrics_error = traceback.format_exc()
            invalid_runs.append(
                {
                    "category": "harness",
                    "reason": "run_metrics_aggregation_failed",
                    "detail": metrics_error,
                }
            )
            conclusion = conclude(invalid_runs, verification, stop_reason=stopped)
            run_metrics = summarize_run_metrics(
                run_dir / "missing-action-lifecycle.jsonl",
                total_decisions=len(timeline),
                solved=None,
                clock_mode=options.clock,
                tokens_per_frame=tokens_per_frame,
                fps=model_input_fps,
                termination=None,
                horizon_s=options.duration_minutes * 60,
                validate_decision_count=False,
            )
            run_metrics["run_metrics_error"] = metrics_error
        summ = {
            **run_identity(
                launch, suite, harness_hash=harness_hash, runtime_config_hash=runtime_config_hash
            ),
            **summary_options(options),
            "instance_id": launch.task,
            "task_description": task,
            # The agent's card, its id and its display name.
            **card.recorded(),
            "connection": getattr(agent, "connection", None),
            "interactables_protocol": INTERACTABLES_PROTOCOL,
            "run_status": conclusion.run_status,
            "invalid_run": conclusion.invalid_run,
            **conclusion.listed(),
            "solved": conclusion.solved,
            "decisions": len(timeline),
            "actions_executed": getattr(env, "actions", 0) if env is not None else 0,
            "actions_failed": getattr(env, "failed", 0) if env is not None else 0,
            "avg_delta_ticks": round(sum(deltas) / len(deltas), 2) if deltas else None,
            "token_usage": tok,
            "spend_accounting": spend_accounting,
            "usage": usage,
            "token_usage_source": "provider_reported_inference_responses",
            "token_accounting": token_accounting,
            "token_clock_sources": (
                token_accounting.get("clock_sources") if token_accounting is not None else None
            ),
            "token_accounting_source": (
                ",".join(token_accounting.get("clock_sources") or []) or None
                if token_accounting is not None
                else None
            ),
            "stop_reason": conclusion.stop_reason,
            "failure_attribution": conclusion.failure_attribution,
            "environment_valid": conclusion.environment_valid(environment_invalid),
            "loop_stop_reason": latched,
            "termination": termination,
            "applied_seed": lifecycle.applied_seed,
            "dropped_intermediate_frames": (
                result.dropped_intermediate_frames if result is not None else 0
            ),
            "output_clock_policy": OUTPUT_CLOCK_POLICY,
            "tokens_per_world_second": (
                tokens_per_frame * model_input_fps
                if options.clock == "token" and tokens_per_frame is not None
                else None
            ),
            "world_time_s": world_time_s,
            "last_clock_advance": lifecycle.last_clock_advance,
            "think_spent_s": round(result.think_spent, 1) if result is not None else 0.0,
            "runtime_config": runtime_config,
            "observation_stream_frozen": result is not None and result.stream_frozen,
            "observation_stream_freeze_count": (
                result.stream_freeze_count if result is not None else 0
            ),
            "loop_time_s": loop_time_s,
            "active_wall_time_s": (active_loop or {}).get("active_wall_time_s"),
            "active_loop_artifact": "active-loop.json"
            if (run_dir / "active-loop.json").is_file()
            else None,
            "captures": len(getattr(env, "capture_times", [])) if env is not None else 0,
            "effective_capture_fps": _effective_capture_fps(env),
            "avg_capture_latency_s": _metric_avg(env, "capture_latencies"),
            "max_capture_latency_s": _metric_max(env, "capture_latencies"),
            "avg_frame_age_at_action_s": _metric_avg(env, "frame_ages"),
            "max_frame_age_at_action_s": _metric_max(env, "frame_ages"),
            "action_lifecycle_artifact": (
                "action_lifecycle.jsonl" if (run_dir / "action_lifecycle.jsonl").is_file() else None
            ),
            "total_run_time_s": round(clocks.operational.time() - t0, 1),
            "verification": verification,
            "error": error,
            "generation_artifact": (
                "generation_artifact/manifest.json" if generation_artifact is not None else None
            ),
            "artifact_error": artifact_error,
            "evaluation_artifact": ("evaluation.json" if evaluation_path is not None else None),
            "progress": conclusion.progress,
            **run_metrics,
            **({} if pacer is None else {"pacer": pacer.stats()}),
            **(
                {"user_messages": list(result.user_messages)}
                if result is not None and result.user_messages
                else {}
            ),
            **({"human_input": agent.recorded()} if isinstance(agent, HumanPlayer) else {}),
            # On the token clock no pacer watches a desktop application's own time.
            **(
                {}
                if pacer is not None or lifecycle.app_world is None
                else {"app_clock": lifecycle.app_world.stats()}
            ),
        }
        if conclusion.invalid_run is not None:
            episode_trace.emit(TraceEvent.RUN_INVALIDATED, conclusion.invalid_run)
        episode_trace.emit(
            TraceEvent.EPISODE_FINISHED,
            {
                "run_status": conclusion.run_status,
                **episode_outcome(summ),
                "stop_reason": conclusion.stop_reason,
                "resolved": conclusion.solved,
                "decisions": len(timeline),
                "actions_executed": getattr(env, "actions", 0) if env is not None else 0,
                "world_time_s": world_time_s,
            },
        )
        summ.update(episode_outcome(summ))
        summ["episode_trace"] = episode_trace.describe()
        episode_trace.close()
        if options.interaction_mode == "streaming":
            summ["streaming"] = streaming
        write_json(run_dir / "run_summary.json", summ)
    except Exception:
        detail = traceback.format_exc()
        invalid_runs.append(
            {"category": "harness", "reason": "run_summary_failed", "detail": detail}
        )
        print("[invalid-run] run summary failed:\n" + detail, flush=True)
        _write_emergency_summary(
            detail,
            invalid_runs,
            "invalid_run",
            decisions=len(timeline),
            actions_executed=getattr(env, "actions", 0) if env is not None else 0,
        )
        raise SystemExit(1) from None
    if isinstance(agent, HumanPlayer):
        agent.finish(summ)
    from tide.evaluation.records.reporting import finalize_video

    finalize_video(run_dir)
    print(
        "SUMMARY",
        json.dumps(
            {
                k: summ[k]
                for k in [
                    "agent_name",
                    "run_status",
                    "outcome",
                    "error_reason",
                    "solved",
                    "progress",
                    "decisions",
                    "actions_executed",
                    "actions_failed",
                    "avg_delta_ticks",
                    "stop_reason",
                ]
            }
        ),
    )
    # Infrastructure-invalid runs are never successful process results and are never resumable as
    # scored cells.
    if conclusion.run_status != "scored":
        raise SystemExit(1)


class AgentSetup:
    """What set_up_agent() has made so far. main() closes it after the episode, also when a later
    setup step fails, so it is recorded as soon as it exists. ``environment_invalid`` marks a
    failed check of the environment."""

    def __init__(self):
        self.environment_invalid = False
        self.scene_capture = None


def set_up_agent(
    setup: AgentSetup,
    lifecycle: TaskLifecycle,
    *,
    observation: str,
    clock_mode: str,
    open_capture,
    clock,
) -> None:
    """Make a provisioned task, which ``lifecycle`` holds, ready for the agent's first look: its
    first frame, and the scene capture at the observation level ``observation`` the agent's card
    names, which ``open_capture(observation)`` opens: som_controls also takes focus, the
    accessibility tree and control state. At a level that takes the page structure (som,
    som_controls), the first frame's must be available and stably bound to its screenshot; the
    screenshot level takes none, so a page that changed during the capture does not stop it.
    ``clock`` is the episode's operational clock. What this makes is recorded in ``setup``."""
    try:
        lifecycle.prepare_first_frame(clock_mode, clock)
    except EnvironmentInvalidError:
        setup.environment_invalid = True
        raise
    scene_capture = setup.scene_capture = open_capture(observation)
    # Chrome can start with keyboard focus in its address bar; the agent acts on the page.
    try:
        scene_capture.ensure_page_focus()
    except Exception as exc:
        setup.environment_invalid = True
        raise EnvironmentInvalidError(f"page did not take keyboard focus: {exc}") from exc
    initial_observation = scene_capture.capture(0)
    if observation == "screenshot":
        return
    initial_interactables = initial_observation.metadata.get("interactables") or {}
    if initial_interactables.get("scene", {}).get(
        "status"
    ) != "ok" or not initial_interactables.get("binding", {}).get("stable"):
        setup.environment_invalid = True
        raise EnvironmentInvalidError(
            "initial observation has unavailable or unstable interactables: "
            + json.dumps(initial_interactables, default=str)[:1000]
        )


def _write_emergency_setup_summary(error: str):
    """Persist setup/provision failures that happen before main() enters its episode try/finally."""
    _write_emergency_summary(
        error, [{"category": "runner", "reason": "setup_error", "detail": error}], "setup_error"
    )


def _write_emergency_summary(
    error: str,
    failures: list[dict],
    stop_reason: str,
    *,
    decisions: int = 0,
    actions_executed: int = 0,
):
    """The summary of an invalid run main() wrote none for, from the arguments main() parsed and
    the launch file they name: a failure to set up, or one building the summary after the episode
    (main). The run is invalid for the first of ``failures`` (reporting.conclude).
    ``stop_reason`` is setup_error for a failure to set up, invalid_run otherwise."""
    a = _parser().parse_args()
    if not a.run_id:
        return
    launch = read_launch(a.launch)
    options = launch.options
    run_dir = Path(a.results_dir) / a.run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    path = run_dir / "run_summary.json"
    if path.exists():
        return
    conclusion = conclude(failures)
    # No decision lifecycle: a run that failed to set up wrote none, and one main() could not
    # summarize may be what failed.
    run_metrics = summarize_run_metrics(
        run_dir / "missing-action-lifecycle.jsonl",
        total_decisions=decisions,
        solved=conclusion.solved,
        clock_mode=options.clock,
        tokens_per_frame=options.token_budget,
        fps=options.model_input_fps,
        termination=None,
        horizon_s=options.duration_minutes * 60,
        validate_decision_count=False,
    )
    spend_accounting = summarize_spend(None)
    usage = summarize_usage(run_dir, {})
    write_json(
        path,
        {
            **run_identity(launch, launch.load_suite()),
            **summary_options(options),
            "instance_id": launch.task,
            # Which agent failed, as a summary main() wrote would record it.
            **launch.agent_card.recorded(),
            "world_time_s": None,
            "run_status": conclusion.run_status,
            "invalid_run": conclusion.invalid_run,
            **conclusion.listed(),
            # An invalid run's outcome is read off its invalid run alone.
            **episode_outcome({"invalid_run": conclusion.invalid_run}),
            "failure_attribution": conclusion.failure_attribution,
            "solved": conclusion.solved,
            "decisions": decisions,
            "actions_executed": actions_executed,
            "stop_reason": stop_reason,
            "loop_stop_reason": None,
            "termination": None,
            "verification": None,
            "error": error,
            "spend_accounting": spend_accounting,
            "usage": usage,
            **run_metrics,
        },
    )


def _hard_exit(code: int):
    """Exit without finalizing Python, which would unwind the calls of threads that still run;
    the results are written by now. Flush remaining output before exiting."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.flush()
        except Exception:
            pass
    try:
        logging.shutdown()  # flush configured log handlers
    except Exception:
        pass
    os._exit(code)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    _report_parser = argparse.ArgumentParser(add_help=False)
    _report_parser.add_argument("--launch", type=Path)
    _report_parser.add_argument("--report-root", type=Path)
    _report_parser.add_argument("--report-output", type=Path)
    _report_args, _ = _report_parser.parse_known_args()
    _interrupted_signal = 2
    if _report_args.report_root:
        import signal

        def _interrupt_episode(signum, _frame):
            global _interrupted_signal
            _interrupted_signal = signum
            raise KeyboardInterrupt

        signal.signal(signal.SIGTERM, _interrupt_episode)
        # By name: a job that a script started in the background has it ignored, and so would its episodes.
        signal.signal(signal.SIGINT, signal.default_int_handler)
    _code = 0
    try:
        main()
    except SystemExit as e:  # main() raises SystemExit(1) for an unscored benchmark cell
        _code = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
    except KeyboardInterrupt:
        # main()'s cleanup closed the recorder, the agent and its trace, but the episode froze no
        # snapshot, released no held input and wrote no run summary: an interrupted episode is
        # never a scored result.
        print(
            "INTERRUPTED — episode did not complete",
            flush=True,
        )
        _code = 128 + _interrupted_signal
    except Exception:
        _error = traceback.format_exc()
        print("FATAL SETUP/RUN ERROR\n" + _error, flush=True)
        try:
            _write_emergency_setup_summary(_error)
        except Exception:
            print("Could not write emergency run summary:\n" + traceback.format_exc(), flush=True)
        _code = 1
    finally:
        if _report_args.report_root:
            try:
                # Not main()'s own machine, which it may have failed before making. Where main()
                # could not read the launch file, neither can this, and nothing was started.
                _launch = read_launch(_report_args.launch)
                stop_lane(Lane(_launch.lane), _launch.load_suite().source(_launch.task))
            except Exception:
                print("DESKTOP CLEANUP ERROR\n" + traceback.format_exc(), flush=True)
                _code = _code or 1
            try:
                from tide.evaluation.records.reporting import finish_episode_report

                _report_code = finish_episode_report(
                    _report_args.report_root, _report_args.report_output
                )
                _code = _code or _report_code
            except Exception:
                print("REPORT ERROR\n" + traceback.format_exc(), flush=True)
                _code = _code or 1
    # os._exit rather than re-raising: see _hard_exit. The traceback above is already printed in
    # full, so routing it through the default excepthook would only duplicate it.
    _hard_exit(_code)
