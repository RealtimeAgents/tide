"""Harbor result presentation: ATIF export of episode evidence and the benchmark viewer.

Nothing here affects rewards; scoring is ``harbor.verify`` over the runner's report.
"""

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

import yaml
from harbor.models.trajectories.trajectory import Trajectory
from harbor.models.trial.result import TimingInfo
from harbor.viewer.scanner import JobScanner

from tide.evaluation.harbor.products import products_report, products_tables
from tide.evaluation.harbor.results import job_label, job_results
from tide.evaluation.harbor.steps import episode_steps
from tide.evaluation.harbor.verdict import plays_folders
from tide.evaluation.records.from_outside import keep, keep_calls
from tide.evaluation.records.model_calls import model_usage
from tide.evaluation.records.reporting import active_interval, browser_metadata
from tide.evaluation.records.run_records import ACTIVE_LOOP
from tide.evaluation.records.run_records import LIFECYCLE
from tide.evaluation.records.run_records import RECORDING_TIMING
from tide.evaluation.records.run_records import SUMMARY
from tide.evaluation.records.run_records import TRACE
from tide.evaluation.records.run_records import read_json
from tide.interface.agent_card import AgentCard

VIEWER_SCRIPT = Path(__file__).parent / "viewer_assets/tide-viewer.js"


def export_episode(run_dir, logs_dir, request):
    """Copy an episode's records to the trial's logs and convert them for Harbor's viewer (steps.py),
    without changing them or a score. Unknown measurements stay unknown."""
    run_dir, logs_dir = Path(run_dir), Path(logs_dir)
    summary = read_json(run_dir / SUMMARY)
    task = request["task"]
    if summary and summary.get("task_id") != task["task_id"]:
        raise ValueError("Artifact task identity differs from the Harbor trial")
    raw = logs_dir / "benchmark"
    raw.mkdir(parents=True, exist_ok=True)
    for name in (
        SUMMARY, "run_config.json", "evaluation.json", LIFECYCLE, TRACE, ACTIVE_LOOP,
        RECORDING_TIMING, "recording-timeline.json",
    ):  # fmt: skip
        source = run_dir / name
        if source.is_file() and not source.is_symlink():
            shutil.copy2(source, raw / name)
    recording = run_dir / "video.mp4"
    # Export the captured original; the viewer draws annotations in the browser.
    recording_metadata = {
        "schema": "browser-overlay-v1",
        "state": "unavailable",
        "reason": "No original video was recorded or preserved",
        "video_source": "original",
    }
    if recording.is_file():
        recording_metadata = {**browser_metadata(run_dir), "video_source": "original"}
        stat = recording.stat()
        recording_metadata["source_signature"] = {
            "size": stat.st_size,
            "mtime_ns": stat.st_mtime_ns,
        }
        shutil.copy2(recording, logs_dir / "recording.mp4")
    (logs_dir / "recording-metadata.json").write_text(
        json.dumps(recording_metadata, indent=2) + "\n"
    )

    # The agent is its card (integration.py resolve): ATIF names it and its main model, whose
    # reasoning effort each agent step carries.
    card = AgentCard.model_validate(request["card"])
    keep_calls(run_dir, logs_dir, card)
    # As its file has it, and not with this computer's folders filled in (evaluation/agents.py).
    written = Path(request.get("agent_card") or "")
    said = yaml.safe_load(written.read_text()) if written.is_file() else {}
    keep(run_dir, logs_dir, card, said.get("command") or request.get("agent_command"))
    main = card.main_model
    model = main.model if main else None
    steps = [
        {"source": "user", "message": summary.get("task_description") or task["task_id"]},
        *episode_steps(
            run_dir,
            logs_dir,
            streaming=task["options"]["interaction_mode"] == "streaming",
            # An episode that stopped before its summary shows nothing the user said.
            said=summary.get("user_messages", []),
        ),
    ]
    for number, step in enumerate(steps, 1):
        step["step_id"] = number
        if step["source"] == "agent":
            step.update(model_name=model, reasoning_effort=main.reasoning_effort if main else None)

    output_tokens = ((summary.get("token_accounting") or {}).get("counts") or {}).get(
        "provider_output_tokens"
    ) or {}
    # The episode's usage, for Harbor's token and cost columns: only a complete total, never a sum
    # of the known part (the run summary's usage section has both). An episode that stopped before
    # its summary has none.
    section = summary.get("usage")
    usage_totals = {
        harbor: section[field]["total"] if section else None
        for harbor, field in (
            ("n_input_tokens", "input_tokens"),
            ("n_output_tokens", "output_tokens"),
            ("cost_usd", "cost_usd"),
        )
    }
    played = request.get("played") or {}  # which knows the bench of a folder, too (tasks/dataset.py)
    metadata = {
        "bench": played.get("bench", task["bench"]),
        "bench_version": played.get("bench_version", task.get("bench_version")),
        "task_id": task["task_id"],
        "options": task["options"],
        "agent_id": request.get("agent_id"),
        "agent_name": request.get("agent_name"),
        "connection": summary.get("connection"),
        "configuration_sha256": request.get("configuration_sha256"),
        "run_status": summary.get("run_status"),
        "outcome": summary.get("outcome"),
        "error_reason": summary.get("error_reason"),
        "solved": summary.get("solved"),
        "applied_seed": summary.get("applied_seed"),
        "decisions": summary.get("decisions"),
        "actions_executed": summary.get("actions_executed"),
        "actions_failed": summary.get("actions_failed"),
        "total_run_time_s": summary.get("total_run_time_s"),
        "loop_time_s": summary.get("loop_time_s"),
        "active_loop": read_json(run_dir / ACTIVE_LOOP),
        "recording": {key: recording_metadata.get(key) for key in ("schema", "state")},
        "provider_tokens": {
            "provider_output_tokens": output_tokens.get("total")
            if output_tokens.get("complete")
            else None
        },
        "usage": summary.get("usage"),
        "token_accounting_scope": (summary.get("token_accounting") or {}).get("scope"),
        "source_run": str(run_dir.resolve()),
    }  # fmt: skip
    trajectory = Trajectory.model_validate(
        {
            "schema_version": "ATIF-v1.8",
            "session_id": run_dir.parent.parent.name + "/" + run_dir.name,
            "agent": {"name": card.name, "version": card.version, "model_name": model},
            "steps": steps,
            "final_metrics": {
                "total_steps": len(steps),
                # Harbor's trial page shows these two; the input tokens stay out, which it would
                # show as uncached: the agent need not say how many were cached.
                "total_completion_tokens": usage_totals["n_output_tokens"],
                "total_cost_usd": usage_totals["cost_usd"],
            },
            "extra": metadata,
            "notes": (
                "Made from the episode's records in benchmark/. A user step is a look, with a "
                "smaller copy of the frame it gave; the frames themselves stay in the run directory. "
                "An agent step is what the agent sent: each action, and the result it had. Its extra "
                "has the decision's latency and tokens where the agent reported them; what is missing "
                "is unknown. recording.mp4 is the whole recording, which the viewer plays from the "
                "start of the scored loop to its end and draws the actions over."
            ),
        }
    )
    (logs_dir / "trajectory.json").write_text(
        json.dumps(trajectory.to_json_dict(), ensure_ascii=False, indent=2) + "\n"
    )
    context = {**usage_totals, "metadata": metadata}
    (logs_dir / "agent-context.json").write_text(json.dumps(context, indent=2) + "\n")
    return context


def populate_context(context, logs_dir):
    values = read_json(Path(logs_dir) / "agent-context.json")
    for key, value in values.items():
        if key == "metadata":
            value = {**(context.metadata or {}), **value}
        setattr(context, key, value)
    context.model_usage = model_usage(Path(logs_dir))
    error = read_json(Path(logs_dir) / "artifact-export-error.json")
    if error:
        context.metadata = {**(context.metadata or {}), "artifact_export_error": error}


# Viewer


def _agent_run(evidence: Path) -> TimingInfo | None:
    try:
        start, end = active_interval(evidence)
    except ValueError:
        return None  # Setup-only or incomplete episode: no agent run to present.
    return TimingInfo(
        started_at=datetime.fromtimestamp(start, timezone.utc),
        finished_at=datetime.fromtimestamp(end, timezone.utc),
    )


class AgentRunScanner(JobScanner):
    """Present each benchmark trial by its agent run, the scored active loop.

    Harbor times the whole trial, so its durations would include sandbox start-up and
    teardown, which happen inside agent execution. Every Harbor duration derives from a
    trial's start and end, so presenting those as the run window makes trial durations, task
    averages and the timing panel all describe the agent run that the recording shows.
    result.json keeps Harbor's own times; trials without a run window keep them too.
    """

    def get_trial_result(self, job_name, trial_name):
        result = super().get_trial_result(job_name, trial_name)
        evidence = self.jobs_dir / job_name / trial_name / "agent/benchmark"
        if result is None or not evidence.is_dir():
            return result
        run = _agent_run(evidence)
        if run is None:
            return result
        return result.model_copy(
            update={
                "started_at": run.started_at,
                "finished_at": run.finished_at,
                "environment_setup": None,
                "agent_setup": None,
                "agent_execution": run,
                "verifier": None,
            }
        )


def create_app(folder: Path, *, static_dir: Path | None = None):
    from fastapi import HTTPException as HTTPException
    from fastapi import Query
    from fastapi.responses import FileResponse as FileResponse
    from fastapi.responses import HTMLResponse as HTMLResponse
    from fastapi.staticfiles import StaticFiles as StaticFiles
    import harbor.viewer.server as harbor_server

    folder = Path(folder).resolve()
    static = static_dir or Path(harbor_server.__file__).parent / "static"
    # Harbor's server constructs its scanner by name; give it the benchmark's presentation.
    harbor_server.JobScanner = AgentRunScanner
    try:
        app = harbor_server.create_app(folder, static_dir=None)
    finally:
        harbor_server.JobScanner = JobScanner

    @app.get("/api/tide/jobs")
    def result_labels():
        return (
            {
                path.name: job_label(path)
                for path in sorted(folder.iterdir())
                if path.is_dir() and (path / "config.json").is_file()
            }
            if folder.is_dir()
            else {}
        )

    def job_dir(job_name: str) -> Path:
        if job_name in {"", ".", ".."} or "/" in job_name or "\\" in job_name:
            raise HTTPException(400, "Invalid job")
        job = (folder / job_name).resolve()
        if not job.is_relative_to(folder) or not job.is_dir():
            raise HTTPException(404, "Job not found")
        return job

    @app.get("/api/tide/jobs/{job_name}")
    def results(job_name: str):
        return job_results(job_dir(job_name))

    @app.get("/api/tide/compare")
    def comparison(job: list[str] = Query()):
        """The tables of ``tide report`` over the jobs, or why they cannot be compared; null for jobs
        of a suite's tasks."""
        jobs = [job_dir(name) for name in job]
        if not any(map(plays_folders, jobs)):
            return None
        try:
            return products_tables(products_report(jobs))
        except ValueError as exc:
            return {"refused": str(exc)}

    @app.get("/api/jobs/{job_name}/trials/{trial_name}/recording/timeline")
    def timeline(job_name: str, trial_name: str):
        if any(
            value in {"", ".", ".."} or "/" in value or "\\" in value
            for value in (job_name, trial_name)
        ):
            raise HTTPException(400, "Invalid trial path")
        agent = (folder / job_name / trial_name / "agent").resolve()
        if not agent.is_relative_to(folder) or not agent.is_dir():
            raise HTTPException(404, "Trial not found")
        path = agent / "recording-metadata.json"
        if not path.resolve().is_relative_to(folder):
            raise HTTPException(400, "Recording evidence must remain inside the jobs directory")
        return read_json(path) or {"state": "unavailable", "events": [], "inferences": []}

    @app.get("/tide-viewer.js")
    def viewer_module():
        return FileResponse(
            VIEWER_SCRIPT, media_type="text/javascript", headers={"Cache-Control": "no-cache"}
        )

    @app.get("/tide-results.js")
    def results_module():
        return FileResponse(
            VIEWER_SCRIPT.with_name("tide-results.js"),
            media_type="text/javascript",
            headers={"Cache-Control": "no-cache"},
        )

    for name in ("assets", "fonts"):
        if (static / name).is_dir():
            app.mount("/" + name, StaticFiles(directory=static / name), name=name)

    @app.get("/favicon.ico")
    def favicon():
        return FileResponse(static / "favicon.ico")

    @app.get("/{path:path}")
    def spa(path: str):
        if path.startswith("api/"):
            raise HTTPException(404, "API route not found")
        # Harbor's UI is served unchanged; tide-viewer.js adds the benchmark enhancements.
        html = (static / "index.html").read_text()
        return HTMLResponse(
            html.replace("</body>", '<script type="module" src="/tide-viewer.js"></script></body>'),
            headers={"Cache-Control": "no-cache"},
        )

    @app.middleware("http")
    async def revalidate_assets(request, call_next):
        # Never reuse a cached bundle patched under Harbor's file names.
        response = await call_next(request)
        if request.url.path.startswith("/assets/"):
            response.headers["Cache-Control"] = "no-cache"
        return response

    return app
