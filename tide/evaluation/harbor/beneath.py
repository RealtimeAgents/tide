"""Harbor beneath tide's commands: it runs and resumes their jobs and serves the viewer.

tide calls Harbor's command line, with arguments as a person types them. That is the smaller way in:
an option tide does not know goes through as it is, and Harbor checks it, says what is wrong with it
and sets the exit code. The function behind ``harbor run`` takes over 90 arguments instead. What tide
needs otherwise is replaced in Harbor for the time of the call.
"""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from itertools import pairwise
from pathlib import Path

import yaml
from harbor.cli.utils import parse_kwargs

from tide.evaluation import register
from tide.evaluation.harbor import job_cost, scores
from tide.evaluation.harbor.job_config import describe_agent
from tide.evaluation.harbor.job_file import CONNECTS, LIVES
from tide.evaluation.harbor.verdict import check_goes_on

# What tide adds to every job: each episode is registered, and the job ends with its scores.
_OURS = ("--plugin", register.PLUGIN, "--plugin", scores.PLUGIN)


def _harbor(arguments: list[str]) -> int:
    """Run a command of Harbor's; its exit code."""
    from harbor.cli.main import app

    try:
        return app(arguments, prog_name="tide", standalone_mode=False) or 0
    except FileExistsError as error:  # a job of that name, which was another
        raise SystemExit(f"{error} Give this one another --job-name") from None


def run_job(config: dict, options: Iterable[str] = ()) -> int:
    """Have Harbor run the job ``config``, with more ``options`` of its own command line."""
    options = list(options)
    if agents := _PLAYED_BY.get():
        config, options = _for_each(config, options, agents)
    folder = Path.cwd() / "temp/harbor-configs"
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", suffix=".yaml", dir=folder, delete=False) as output:
        yaml.safe_dump(config, output, sort_keys=False)
    typed = dict(pairwise(options))
    if name := typed.get("--job-name") or config.get("job_name"):
        job = Path(typed.get("--jobs-dir") or config.get("jobs_dir") or "jobs") / name
        _check_goes_on(job)
        if (job / job_cost.RECORD).is_file() and job_cost.PLUGIN not in options:
            options += ["--plugin", job_cost.PLUGIN]  # it goes on under the cap that it had
    _name_keys(value for name, value in pairwise(options) if name == "--ae")
    for agent in config.get("agents") or ():
        _name_keys(f"{name}={value}" for name, value in (agent.get("env") or {}).items())
    with _hints_name_tide():
        return _harbor(["run", "-c", output.name, *_OURS, *options])


# The options of each agent of a job that has several, which only a check of scripted plays makes (plays/check.py).
_PLAYED_BY: ContextVar[list[dict] | None] = ContextVar("played_by", default=None)


@contextmanager
def played_by(agents: list[dict]) -> Iterator[None]:
    """The jobs that are run meanwhile are played by these ``agents``, each with its card, its command and its seed, and
    otherwise as the one agent that the job was made for."""
    before = _PLAYED_BY.set(agents)
    try:
        yield
    finally:
        _PLAYED_BY.reset(before)


def _for_each(config: dict, options: list[str], agents: list[dict]) -> tuple[dict, list[str]]:
    # Harbor lays --ak over every agent, and would give all of them the seed of the first.
    pairs = list(zip(options, [*options[1:], ""], strict=True))
    typed = parse_kwargs([value for flag, value in pairs if flag == "--ak"])
    given = {at + step for at, (flag, _) in enumerate(pairs) if flag == "--ak" for step in (0, 1)}
    (own,) = config["agents"]
    several = []
    for agent in agents:
        its = {name: agent[name] for name in ("agent_card", "agent_command", "seed")}
        several.append(own | {"kwargs": own["kwargs"] | typed | its})
        describe_agent(several[-1], its["agent_card"])
    return config | {"agents": several}, [o for at, o in enumerate(options) if at not in given]


def _name_keys(variables: Iterable[str]) -> None:
    """Have Harbor keep the keys among ``variables``, each NAME=VALUE, by their names: it does so with one that is in
    its own environment, and of another keeps a masked value, with which a resume would play."""
    from harbor.utils.env import is_env_template, is_sensitive_env_key

    for name, _, value in (one.partition("=") for one in variables):
        if is_sensitive_env_key(name) and value and not is_env_template(value):
            os.environ[name] = value


def resume_job(job: Path, options: Iterable[str] = ()) -> int:
    """Have Harbor run the trials that the job in the directory ``job`` misses."""
    _check_goes_on(job)
    return _harbor(["job", "resume", "-p", str(job), *_OURS, *options])


def _check_goes_on(job: Path) -> None:
    if not (job / "config.json").is_file():
        return
    try:
        check_goes_on(job)
    except ValueError as error:
        raise SystemExit(str(error)) from None


@contextmanager
def _hints_name_tide() -> Iterator[None]:
    """Harbor ends a job by naming commands of its own: name tide's instead, whose viewer adds the
    recording and the times. The upload it offers goes to Harbor Hub, where tide's results do not."""
    from harbor.cli.jobs import console

    print_ = console.print

    def print_tide(message="", *rest, **options):
        if isinstance(message, str):
            if "`harbor upload " in message:
                return
            message = message.replace("`harbor view ", "`uv run tide view ")
            message = message.replace("`harbor ", "`uv run harbor ")
        print_(message, *rest, **options)

    console.print = print_tide
    try:
        yield
    finally:
        console.print = print_


def view(folder: Path, *, port: str, host: str) -> int:
    """Serve Harbor's viewer over the jobs in ``folder``, with tide's additions (viewer.py) when they
    are tide's. Harbor 0.25.0 has no hook for them, so its app factory is replaced; neither its
    installed modules nor its frontend is. Other computers may look and do no more."""
    import harbor.viewer

    original = harbor.viewer.create_app

    def create_app(folder, **options):
        app = viewer_app(folder, **options)
        return app if host in ("127.0.0.1", "localhost", "::1") else _only_to_look_at(app)

    def viewer_app(folder, *, mode="jobs", static_dir=None):
        if static_dir is None or not _benchmark_results(folder):
            return original(folder, mode=mode, static_dir=static_dir)

        # Initialize pricing before requests can import it in an async worker.
        import litellm  # noqa: F401

        from tide.evaluation.harbor.viewer import create_app as benchmark_app

        return benchmark_app(folder, static_dir=Path(static_dir))

    harbor.viewer.create_app = create_app
    try:
        return _harbor(["view", str(folder), "--jobs", "--port", port, "--host", host])
    finally:
        harbor.viewer.create_app = original


def _only_to_look_at(app):
    """The viewer without what changes something. Harbor's asks nobody who they are, and starts a job, with
    any command as its agent, and deletes one for whoever reaches it."""
    from starlette.responses import PlainTextResponse

    @app.middleware("http")
    async def refuse_changes(request, call_next):
        if request.method in ("GET", "HEAD", "OPTIONS"):
            return await call_next(request)
        told = "This viewer lets other computers in (--host), so it only shows jobs.\n"
        return PlainTextResponse(told, status_code=403)

    return app


def _benchmark_results(folder: Path) -> bool:
    if folder == Path.cwd() / "jobs":
        return True
    if next(folder.glob("*/*/agent/benchmark"), None) is not None:
        return True
    # A new job can be viewed before it has produced its first trial artifact.
    for path in folder.glob("*/config.json"):
        try:
            config = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        if not isinstance(config, dict):
            continue
        agents = config.get("agents")
        if not isinstance(agents, list):
            continue
        if any(
            isinstance(agent, dict) and agent.get("import_path") in (CONNECTS, LIVES)
            for agent in agents
        ):
            return True
    return False
