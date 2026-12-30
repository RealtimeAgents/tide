"""The ``tide`` command, a layer over Harbor, which does the work of ``run``, ``resume`` and ``view``
(beneath.py). Every option here is one that tide knows: it does what it says itself or hands it to Harbor, and
what is not here is refused."""

from __future__ import annotations

import inspect
import os
from collections.abc import Container
import sys
from fnmatch import fnmatchcase
from importlib.metadata import version
from pathlib import Path
from typing import TYPE_CHECKING, Annotated

import typer
from dotenv import load_dotenv
from harbor.cli.utils import parse_kwargs
from harbor.utils.env import is_env_template, resolve_env_vars

from tide.evaluation import register
from tide.evaluation.agents import Application, Program, find_agent, those_here
from tide.evaluation.harbor import beneath, by_hand
from tide.evaluation.harbor.job_config import (
    agent_card_at,
    job_config,
    refuse_secrets,
    run_options,
    selected_tasks,
)
from tide.evaluation.harbor.job_cost import OPTION as JOB_COST_CAP
from tide.evaluation.harbor.job_cost import PLUGIN, before_resume, plugin_arguments
from tide.evaluation.harbor.job_file import JobFile, read_job_file, with_harbors
from tide.evaluation.harbor.verdict import BROKEN
from tide.evaluation.records.run_records import read_json
from tide.evaluation.run_options import RunOptions
from tide.sandbox.places import (
    ELSEWHERE,
    HERE,
    PLACES,
    check_connects,
    check_room,
    has_sandbox,
    place_named,
    place_of,
    what_to_set_up,
)
from tide.tasks.user import KINDS

if TYPE_CHECKING:
    from tide.interface.agent_card import AgentCard
    from tide.tasks.suites import SuiteManifest

app = typer.Typer(
    help="Run AI agents on tasks that do not wait, and score them.",
    no_args_is_help=True,
    context_settings={"help_option_names": ["-h", "--help"]},
)
# The groups of `tide --help`, in this order.
RUN = "Run agents"
RESULTS = "See the results"
TASKS = "Check tasks"


def _show_version(asked: bool) -> None:
    if asked:
        typer.echo(version("realtime-tide"))
        raise typer.Exit


@app.callback()
def tide(
    show: Annotated[
        bool,
        typer.Option("--version", callback=_show_version, is_eager=True, help="Show the version."),
    ] = False,
) -> None: ...


# ---- run agents ----------------------------------------------------------------------------------


ENV = "The desktop's computer: linux; windows, a virtual machine on this computer; or mac:HOST for a macOS virtual machine on that Mac, as SSH knows it; mac alone is this computer where that is a Mac, and elsewhere the one in TIDE_MAC."
OWN_ENV = f"{ENV} Default: this computer, with its own system."
AGENT_HELP = (
    "Who plays: one that comes with tide, by its name (`tide list`), or your own, by its folder"
)


@app.command(rich_help_panel=RUN)
def setup(
    agent: str = typer.Option(
        None, "--agent", "-a", help="Make the image of this agent, too: its name or its folder."
    ),
    env: str = typer.Option(
        None, "--env", "-e", help=f"{ENV} Without it the command says what there is, and how large."
    ),
    apps: list[str] = typer.Option(
        [],
        "--app",
        help="On a Mac or Windows: the folder of an application, beside those tide has.",
    ),
    rebuild: bool = typer.Option(False, "--rebuild", help="Make the agent's image anew."),
    rebuild_base: bool = typer.Option(
        False, "--rebuild-base", help="On a Mac or Windows: make the common image anew, too."
    ),
) -> None:
    """Make the images that tasks and agents run in, once; every run keeps those of Linux up to date by
    itself."""
    if env is None:
        raise SystemExit(what_to_set_up())
    place, product = _place(env), None
    if agent is not None:
        found = _agent(agent)
        if not isinstance(found, Application):
            _place(place, connects=True)
            typer.echo(
                f"{found.card.name} connects to tide from outside: there is nothing to set up for it."
            )
            if place == HERE:
                return _build_images()
        else:
            product = str(found.folder)
    if place == HERE and product is None:
        if apps or rebuild or rebuild_base:
            raise SystemExit(
                "--app, --rebuild and --rebuild-base are for --agent, a Mac or Windows"
            )
        return _build_images()
    from tide.direct.job import set_up

    set_up(place, product, apps=apps, rebuild=rebuild, rebuild_base=rebuild_base)


def _agent(given: str | Program, model: str | None = None, effort: str | None = None):
    """The agent that ``--agent`` names, or the one that a job's results kept. The command ends here when there
    is none."""
    if isinstance(given, Program):
        _refuse(
            "the job's agent has that filled in; name it with --agent, too",
            {"--model": model, "--effort": effort},
        )
        return given
    try:
        return find_agent(given, model, effort)
    except ValueError as error:
        raise SystemExit(str(error)) from None


def _place(env: str | None, *, connects: bool = False) -> str:
    """The place that ``--env`` names (sandbox/places.py). The command ends here when it names none, or with
    ``connects`` one where nobody can play through tide."""
    try:
        place = place_of(env)
        if connects:
            check_connects(place)
    except ValueError as error:
        raise SystemExit(f"--env: {error}") from None
    return place


def _mac_of(place: str) -> str | None:
    """The Mac of a ``place`` on one (direct/mac.py mac_at)."""
    kind, _, host = place.partition(":")
    return host if kind == "mac" else None


def _build_images() -> None:
    """The images of the tasks, on this computer, if it is one that runs them."""
    if not has_sandbox():
        return
    from tide.sandbox.apptainer import SANDBOX, build_image
    from tide.tasks.adapters import adapter, registered_adapters, registered_images

    for spec in (SANDBOX, *registered_images()):
        print(f"Task image ready: {build_image(spec)}", flush=True)
    # A Linux machine's image is one of those above, which its prepare finds current.
    for name in registered_adapters():
        adapter(name).machine().prepare()


def takes_run_options(*names, panel: str | None = None):
    """Give a Typer command a flag for each of the run options ``names``, in the group ``panel`` of its help. It
    gets them as ``**given``: what the person typed, None for an option they left out."""

    def decorate(command):
        signature = inspect.signature(command, eval_str=True)
        parameters = [p for p in signature.parameters.values() if p.kind is not p.VAR_KEYWORD]
        for name in names:
            field = RunOptions.model_fields[name]
            flag = typer.Option(
                "--" + name.replace("_", "-"),
                help=field.description,
                show_default=False if field.default is None else str(field.default),
                rich_help_panel=panel,
            )
            kind = Annotated[str | None, flag]
            parameters.append(
                inspect.Parameter(
                    name, inspect.Parameter.KEYWORD_ONLY, default=None, annotation=kind
                )
            )
        command.__signature__ = signature.replace(parameters=parameters)
        return command

    return decorate


# The groups of its options.
WHAT, WHO, WHERE, PRODUCT, RULES, HOW = (
    "Tasks",
    "Who plays",
    "Where",
    "An agent that lives in the machine",
    "Rules",
    "Job",
)
# The product that plays a model named by itself: of those that come with tide the one that is ours. It is
# open source, runs on Linux and on a Mac, and takes the models of every kind of account.
FOR_A_MODEL = "lighten"


@app.command(
    rich_help_panel=RUN,
    epilog="Every option in full: https://github.com/RealtimeAgents/tide/blob/main/docs/reference.md",
)
@takes_run_options(*(name for name in RunOptions.model_fields if name != "language"), panel=RULES)
def run(
    benches: Annotated[
        list[str] | None,
        typer.Option(
            "--bench",
            help="The set of tasks: an installed one, such as realtime-bench, or a folder of tasks, by "
            "its path or its name in temp/. NAME@VERSION asks for one release of an installed one.",
            rich_help_panel=WHAT,
        ),
    ] = None,
    tasks: Annotated[
        list[str] | None,
        typer.Option(
            "--task",
            help="A task of the bench, or a pattern such as 'rt_*'. Default: all of them. Without "
            "--bench, a task's folder, or one that comes with tide by its name (`tide list`). Repeat it for more.",
            rich_help_panel=WHAT,
        ),
    ] = None,
    language: Annotated[
        str | None,
        typer.Option(
            help="What the user speaks, such as en. Default: each task's own.",
            rich_help_panel=WHAT,
        ),
    ] = None,
    agents: Annotated[
        list[str] | None,
        typer.Option("--agent", "-a", help=f"{AGENT_HELP}.", rich_help_panel=WHO),
    ] = None,
    models: Annotated[
        list[str] | None,
        typer.Option(
            "--model",
            "-m",
            help="The model it plays with. Default: its own. Without --agent, Lighten plays it.",
            rich_help_panel=WHO,
        ),
    ] = None,
    effort: Annotated[
        str | None,
        typer.Option(
            help="How much that model is to think, such as high, of an agent that connects. Default: its own.",
            rich_help_panel=WHO,
        ),
    ] = None,
    agent_environment: Annotated[
        list[str] | None,
        typer.Option(
            "--ae",
            "--agent-env",
            metavar="NAME=VALUE",
            help="A variable for the environment of an agent that connects, such as its key, which the "
            "results do not show; repeat it.",
            rich_help_panel=WHO,
        ),
    ] = None,
    env: Annotated[
        str | None, typer.Option("--env", "-e", help=OWN_ENV, rich_help_panel=WHERE)
    ] = None,
    account: Annotated[
        str | None,
        typer.Option(
            help="The account it runs on. Default: the accounts file's.", rich_help_panel=PRODUCT
        ),
    ] = None,
    accounts: Annotated[
        str | None, typer.Option(help="Default: ./accounts.yaml.", rich_help_panel=PRODUCT)
    ] = None,
    speech: Annotated[
        bool,
        typer.Option(
            "--speech", help="Say the sentences aloud. On a Mac.", rich_help_panel=PRODUCT
        ),
    ] = False,
    simulated_user: Annotated[
        str | None,
        typer.Option(
            help="Who answers in the user's place when it asks for a confirmation: "
            f"{', '.join(KINDS)}, or a class of yours as module:Class. Default: each task's own.",
            rich_help_panel=PRODUCT,
        ),
    ] = None,
    image: Annotated[
        str | None,
        typer.Option(
            help="On a Mac or Windows: another image than its own, tide-NAME.",
            rich_help_panel=PRODUCT,
        ),
    ] = None,
    vnc: Annotated[
        bool,
        typer.Option(
            "--vnc",
            help="Let the screen of a virtual machine be watched, from the computer it runs on.",
            rich_help_panel=PRODUCT,
        ),
    ] = False,
    shared_network: Annotated[
        bool,
        typer.Option(
            "--shared-network",
            help="On Linux: it reaches what listens on this computer, such as a model.",
            rich_help_panel=PRODUCT,
        ),
    ] = False,
    files: Annotated[
        list[Path] | None,
        typer.Option(
            "--config",
            "-c",
            help="The job in a file: Harbor's form, and under tide: the options that Harbor has no place "
            "for. What is typed goes before it. config.json of a job's results plays that again.",
            exists=True,
            dir_okay=False,
            rich_help_panel=HOW,
        ),
    ] = None,
    attempts: Annotated[
        int | None,
        typer.Option(
            "--n-attempts",
            "-k",
            min=1,
            help="Trials of each task. Default: 1.",
            rich_help_panel=HOW,
        ),
    ] = None,
    concurrent: Annotated[
        int | None,
        typer.Option(
            "--n-concurrent", "-n", min=1, help="Trials at a time. Default: 1.", rich_help_panel=HOW
        ),
    ] = None,
    environment_options: Annotated[
        list[str] | None,
        typer.Option(
            "--ek",
            "--environment-kwarg",
            metavar="NAME=VALUE",
            help="lane=2 runs the job on that lane. Default: each trial takes a free one.",
            rich_help_panel=HOW,
        ),
    ] = None,
    caps: Annotated[
        list[str] | None,
        typer.Option(
            JOB_COST_CAP,
            help="Start no more trials once the job has cost this many US dollars, or `unlimited`. "
            "Default: no cap.",
            rich_help_panel=HOW,
        ),
    ] = None,
    job_name: Annotated[
        str | None,
        typer.Option(
            help="The name of the results' directory. Default: the time.", rich_help_panel=HOW
        ),
    ] = None,
    jobs_dir: Annotated[
        Path | None,
        typer.Option(
            "--jobs-dir",
            "-o",
            help="Where the results go. Default: jobs.",
            rich_help_panel=HOW,
        ),
    ] = None,
    retries: Annotated[
        int | None,
        typer.Option(
            "--max-retries",
            "-r",
            help="How often a trial that broke through no fault of who played is played again. Default: 1.",
            rich_help_panel=HOW,
        ),
    ] = None,
    agent_timeout: Annotated[
        float | None,
        typer.Option(
            "--agent-timeout-multiplier",
            help="So many times as long until Harbor stops a trial that hangs.",
            rich_help_panel=HOW,
        ),
    ] = None,
    env_file: Annotated[
        Path | None,
        typer.Option(
            "--env-file",
            help="A file of NAME=value lines for the environment, such as a key.",
            exists=True,
            dir_okay=False,
            rich_help_panel=HOW,
        ),
    ] = None,
    plugins: Annotated[
        list[str] | None,
        typer.Option(
            "--plugin",
            help="A plugin of Harbor's of your own, as module:Class.",
            rich_help_panel=HOW,
        ),
    ] = None,
    plugin_options: Annotated[
        list[str] | None,
        typer.Option(
            "--pk",
            metavar="PLUGIN.NAME=VALUE",
            help="An option of that plugin; repeat it.",
            rich_help_panel=HOW,
        ),
    ] = None,
    quiet: Annotated[
        bool, typer.Option("--quiet", "-q", help="Show no progress.", rich_help_panel=HOW)
    ] = False,
    debug: Annotated[
        bool, typer.Option("--debug", help="Log more to job.log.", rich_help_panel=HOW)
    ] = False,
    print_config: Annotated[
        bool,
        typer.Option(
            "--print-config",
            help="Show the job's configuration as Harbor gets it, and run nothing.",
            rich_help_panel=HOW,
        ),
    ] = False,
    **rules,
) -> None:
    """Have an agent play tasks, and score it. Say which tasks (--bench, --task), who plays (--agent, --model) and
    on which desktop (--env)."""
    if env_file is not None:  # here, as the account's key is looked for before Harbor starts
        load_dotenv(env_file, override=True)
    try:
        file = read_job_file(_once("--config", files)) if files else JobFile()
    except ValueError as error:
        raise SystemExit(str(error)) from None
    from tide.tasks.folder import folders_in

    bench, named = _once("--bench", benches), tasks or []
    if bench is None:  # tasks that are folders are of no bench
        bench = None if any(map(folders_in, named)) else file.bench
        named = named or file.tasks
    if not (bench or named):
        from tide.tasks.suites import the_benches

        raise SystemExit(f"Name a bench with --bench, or tasks with --task. {the_benches()}")
    place = _place(env or file.env)
    agent, model = _once("--agent", agents), _once("--model", models)
    if agent is not None:
        file.forget_agent()
    agent, model = agent or file.agent, model or file.model
    effort = effort or file.tide.get("effort")
    typed_for_a_product = {
        "--account": account, "--accounts": accounts, "--speech": speech, "--simulated-user": simulated_user,
        "--image": image, "--vnc": vnc, "--shared-network": shared_network,
    }  # fmt: skip
    account, accounts = account or file.tide.get("account"), accounts or file.tide.get("accounts")
    simulated_user = simulated_user or file.tide.get("simulated_user")
    image, language = image or file.tide.get("image"), language or file.tide.get("language")
    speech, vnc = speech or file.tide.get("speech", False), vnc or file.tide.get("vnc", False)
    shared_network = shared_network or file.tide.get("shared_network", False)
    rules = {name: file.tide.get(name) if typed is None else typed for name, typed in rules.items()}
    typed_cap = _once(JOB_COST_CAP, caps)
    cap = file.tide.get("max_job_cost_usd") if typed_cap is None else typed_cap
    if file.lane is not None:
        environment_options = [f"lane={file.lane}", *(environment_options or ())]
    product = card = command = None
    if agent is None and model:
        agent = FOR_A_MODEL
    if agent is not None:
        found = _agent(agent, model, effort)
        if isinstance(found, Application):
            product = str(found.folder)
        elif found.command is None:
            raise SystemExit(
                f"{agent} says no command that starts it. Start it yourself for an episode of tide serve, or "
                "write command in its agent.yaml"
            )
        else:
            refuse_secrets(found.command)  # before a copy of it is written
            card, command = str(found.written_card()), found.command
    else:
        names = ", ".join(one.name for one in those_here())
        if file.gone is not None:
            print(f"The agent of that job was in {file.gone}, which is not there any more.")
        raise SystemExit(f"Say who plays: --agent NAME, one of {names}, or the folder of your own")
    typed = {f"--{name.replace('_', '-')}": value for name, value in rules.items()}
    if product is None:
        _place(place, connects=True)
        # What the file says for the product that it was made with is of no meaning to another agent.
        said_too = {
            "--account": account, "--accounts": accounts, "--speech": speech, "--simulated-user": simulated_user,
            "--image": image, "--vnc": vnc, "--shared-network": shared_network,
        }  # fmt: skip
        _refuse(
            "only for an agent that lives in the machine",
            typed_for_a_product if agents else said_too,
        )
    else:
        name = Path(product).name
        _refuse(
            f"{name} looks at the screen and acts by itself, so that tide can only give it a --seed",
            {flag: value for flag, value in sorted(typed.items()) if flag != "--seed"},
        )
        _refuse(
            "only for an agent that connects to tide",
            {
                "--effort": effort, "--ae": agent_environment, "--ek": environment_options,
                # A cap that the job of another agent had is of no meaning to a product.
                JOB_COST_CAP: typed_cap if agents else cap,
            },
        )  # fmt: skip
    agent_options = [f"{name}={value}" for name, value in rules.items() if value is not None]
    suite, names, folders = _tasks(named, bench, place, for_a_product=product is not None)
    if folders and folders.left_out:
        there, whole = place_named(place).called, len(folders.task_ids) + len(folders.left_out)
        print(
            f"{len(folders.task_ids)} of the {whole} tasks can be played on {there}. Left out: "
            f"{', '.join(folders.left_out)}",
            flush=True,
        )
    job = {
        "--n-attempts": [attempts],
        "--n-concurrent": [concurrent],
        "--job-name": [job_name],
        "--jobs-dir": [jobs_dir],
        "--max-retries": [retries],
        "--agent-timeout-multiplier": [agent_timeout],
        "--plugin": plugins,
        "--pk": plugin_options,
    }
    switches = {"--quiet": quiet, "--debug": debug, "--print-config": print_config}
    more = [*_flags(job), *(flag for flag, on in switches.items() if on)]
    if product is not None:
        from tide.direct.job import play_product

        seed = parse_kwargs(agent_options).get("seed")
        run_options({"seed": seed})  # which refuses what is none
        code = play_product(
            product, _for_a_product(suite, names, folders), place=place, account=account,
            accounts=accounts, model=model, image=image, speech=speech,
            language=language, seed=seed, user=simulated_user, vnc=vnc, shared_network=shared_network,
            at_once=concurrent or file.harbor.get("n_concurrent_trials", 1), options=more,
            harbor=file.harbor,
        )  # fmt: skip
        raise typer.Exit(code)

    if place != HERE:
        if folders is None:
            instead = "Leave --env out" if has_sandbox() else "Run tide on a computer with Linux"
            raise SystemExit(f"{', '.join(names) or bench}: made for Linux alone. {instead}")
        environment_options = [*(environment_options or ()), f"machine={place}"]
    if language is not None:
        agent_options.append(f"language={language}")
    try:
        config = job_config(
            suite=suite,
            patterns=names,
            folders=folders,
            card=card,
            command=command,
            agent_options=agent_options,
            environment_options=environment_options or (),
        )
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    config = with_harbors(config, file.harbor)
    _check_variables(config, {one.partition("=")[0] for one in agent_environment or ()})
    given = {"--ak": agent_options, "--ae": agent_environment, "--ek": environment_options}
    options = [*plugin_arguments(cap), *_flags(given), *more]
    if not print_config:
        # Builds are idempotent and fingerprinted, so every run starts from current images.
        _build_images()
        if folders:
            _get_ready(folders, [(run_options(parse_kwargs(agent_options)), agent_card_at(card))])
        from tide.tasks.catalog import task_adapter

        try:
            check_room(
                place, config["n_concurrent_trials"] if concurrent is None else concurrent,
                [task_adapter(source).task for source in folders.folders.values()] if folders else (),
            )  # fmt: skip
        except ValueError as exc:
            raise SystemExit(str(exc)) from None
    raise typer.Exit(beneath.run_job(config, options))


def _tasks(
    given: list[str], bench: str | None, place: str = HERE, *, for_a_product: bool = False
) -> tuple[str | None, list[str], SuiteManifest | None]:
    """What --bench and --task name: a suite and which of its tasks, by their ids or patterns, or else
    tasks that are folders, played at ``place``. A name without a bench is one of the default suite. Of a whole
    set the tasks for other systems are left out; one that is named itself is not."""
    from tide.tasks.folder import by_name, folders_in
    from tide.tasks.suites import bench_of, default_suite, find_bench, folder_suite

    given = given if bench else [by_name(task) for task in given]
    try:
        chosen = find_bench(bench, for_a_product=for_a_product) if bench else None
        computers = not for_a_product  # which a task may bring for others to play on
        if chosen is not None and chosen.folders:
            for wanted in given:
                if not any(fnmatchcase(folder.name, wanted) for folder in chosen.folders):
                    raise ValueError(f"{chosen.name} has no task {wanted}")
            found = [
                folder
                for folder in chosen.folders
                if not given or any(fnmatchcase(folder.name, wanted) for wanted in given)
            ]
            several = {folder.name for folder in found} - set(given)
            return None, [], folder_suite(found, place, optional=several, computers=computers)
        folders = {task: folders_in(task) for task in given}
        names = [task for task, found in folders.items() if not found]
        if places := [task for task in names if "/" in task or Path(task).is_dir()]:
            raise ValueError(f"No task in {places[0]}: a task is a folder with a task.toml")
        found = [folder for own in folders.values() for folder in own]
        if found and (names or chosen):
            raise ValueError(
                "Tasks given by their folders are of no bench: run the others in another job"
            )
        suite = chosen.suite if chosen else None
        if for_a_product and names and chosen is None:
            return _tasks(given, bench_of(default_suite()), place, for_a_product=True)
        if not found:
            return suite, names, None
        several = {one.name for task, own in folders.items() for one in own if one != Path(task)}
        return suite, names, folder_suite(found, place, optional=several, computers=computers)
    except ValueError as exc:
        raise SystemExit(str(exc)) from None


def _for_a_product(
    suite: str | None, names: list[str], folders: SuiteManifest | None
) -> list[Path]:
    """The folders of the tasks that _tasks named. The command ends here for one in which no user says
    anything, which is all that a product is given of a task."""
    from tide.tasks.catalog import task_sources
    from tide.tasks.suites import default_suite

    if folders is not None:
        return [source.directory for source in folders.folders.values()]
    sources = [task_sources()[task] for task in selected_tasks(suite or default_suite(), names)]
    if silent := [source.task_id for source in sources if source.adapter is None]:
        raise SystemExit(
            f"There are no sentences of a user's to hand to a product in {', '.join(silent)}. An agent "
            "of your own can play these, by its folder: --agent my-agent. A product plays tasks that are given by "
            "their folders: --bench path/to/tasks"
        )
    return [source.directory for source in sources]


def _refuse(why: str, given: dict[str, object]) -> None:
    """End the command when one of these options was given."""
    if flags := [flag for flag, value in given.items() if value]:
        raise SystemExit(f"{', '.join(flags)}: {why}")


def _flags(options: dict[str, list | None]) -> list[str]:
    """Options as they are typed, each as often as it has values."""
    return [
        part
        for flag, values in options.items()
        for value in values or ()
        if value is not None
        for part in (flag, str(value))
    ]


def _get_ready(
    folders: SuiteManifest, players: list[tuple[RunOptions, AgentCard]], *, human: bool = False
) -> None:
    """End the command here for a task that one of the ``players`` cannot play, and build the images that
    the tasks and their machines need."""
    from tide.evaluation.launch import options_for
    from tide.sandbox.apptainer import build_image
    from tide.tasks.adapters import declared_images
    from tide.tasks.catalog import task_adapter

    sources, problems = [], []
    for options, card in players:
        for task in folders.task_ids:
            try:
                sources.append(folders.source(task, options.language))
                options_for(sources[-1], options, card, human=human)
            except ValueError as exc:
                problems.append(str(exc))
    if problems:
        raise SystemExit("\n".join(dict.fromkeys(problems)))
    adapters = [task_adapter(source) for source in sources]
    images = dict.fromkeys(image for one in adapters for image in declared_images(one))
    for image in images:
        print(f"Task image ready: {build_image(image)}", flush=True)
    for one in adapters:
        try:
            one.machine().prepare()
        except RuntimeError as exc:
            raise SystemExit(str(exc)) from None


def _once(flag: str, values: list | None):
    """The value of an option that a job has once, None when it was not given."""
    if len(values or ()) > 1:
        raise SystemExit(f"Give {flag} at most once")
    return values[0] if values else None


@app.command(rich_help_panel=RUN)
def resume(
    job: Annotated[
        Path,
        typer.Argument(
            help="The job's directory, such as jobs/first-run.",
            exists=True,
            file_okay=False,
        ),
    ],
    errors: Annotated[
        list[str] | None,
        typer.Option(
            "--filter-error-type",
            "-f",
            help="Run the trials that ended with this error again, such as RuntimeError; repeat it. "
            "Default: those that were stopped or broke through no fault of who played.",
        ),
    ] = None,
    caps: Annotated[
        list[str] | None,
        typer.Option(
            JOB_COST_CAP,
            help="Another cap on what the whole job may cost, in US dollars, or `unlimited`. "
            "Default: the one it had.",
        ),
    ] = None,
) -> None:
    """Run the trials of a job that were not played, and those that were stopped or broke."""
    if not (job / "config.json").is_file():
        raise typer.BadParameter(f"There is no job in {job}", param_hint="JOB")
    _check_variables(read_json(job / "config.json"))
    cap = _once(JOB_COST_CAP, caps)
    options = plugin_arguments(cap) or ["--plugin", PLUGIN]
    again = errors or ("CancelledError", *BROKEN)
    if not before_resume(job, cap):
        again = ("nothing: the cap is reached",)
    options += [part for error in again for part in ("--filter-error-type", error)]
    raise typer.Exit(beneath.resume_job(job, options))


def _check_variables(config: dict, typed: Container[str] = ()) -> None:
    """Refuse to start without the variables that the job ``config`` names for its agent, but for those that are
    ``typed`` this time."""
    env = (config.get("agents") or [{}])[0].get("env") or {}
    env = {name: value for name, value in env.items() if name not in typed}
    try:
        resolve_env_vars(env)
    except ValueError:
        named = [name for name, value in env.items() if is_env_template(value)]
        lacking = ", ".join(name for name in named if name not in os.environ)
        raise SystemExit(
            f"The agent had {lacking}, which no job keeps: set it in the environment again"
        ) from None


@app.command(rich_help_panel=RUN)
@takes_run_options(*RunOptions.model_fields)
def serve(
    tasks: list[str] = typer.Option(
        ...,
        "--task",
        help="A task's name (`tide list`), its folder or a folder of tasks; repeat it for more episodes.",
    ),
    agent: str = typer.Option(
        ..., "--agent", "-a", help="Your agent: its folder, or the agent.yaml in it. You start it."
    ),
    bench: str = typer.Option(
        None, "--bench", help="The bench whose tasks they are, as for `tide run`."
    ),
    env: str = typer.Option(None, "--env", "-e", help=OWN_ENV),
    **given,
) -> None:
    """Run episodes for agents you connect yourself.

    Each task runs on its own lane, and its interface's address and one-time token are printed when it
    is up (localhost only)."""
    options = run_options(given)
    found = _agent(agent)
    if isinstance(found, Application):
        raise SystemExit(
            f"{found.name} lives in the task's machine and connects to nothing: tide run --agent {agent} plays it"
        )
    card, place = found.card, _place(env, connects=True)
    suite, names, folders = _tasks(tasks, bench, place)
    if place != HERE and names:
        raise SystemExit("--env: only tasks given by their folders are played on a Mac")
    # As before `tide run`: builds are idempotent and fingerprinted.
    _build_images()
    if folders:
        _get_ready(folders, [(options, card)])
        names = [str(source.directory) for source in folders.folders.values()]
    raise typer.Exit(by_hand.serve(names, suite=suite, options=options, card=card, place=place))


@app.command(rich_help_panel=RUN)
@takes_run_options("duration_minutes", "seed", "tempo", "language")
def human(
    task: str = typer.Option(..., "--task", help="A task's name (`tide list`), or its folder."),
    player: str = typer.Option(None, "--player", help="A name for the player, kept in the run."),
    env: str = typer.Option(
        None,
        "--env",
        "-e",
        help="mac:HOST, or mac with TIDE_MAC: a task's folder on the Mac you sit at. Default: this computer, "
        "also where that is a Mac.",
    ),
    bench: str = typer.Option(
        None, "--bench", help="The bench whose tasks they are, as for `tide run`."
    ),
    **given,
) -> None:
    """Play a task yourself.

    Prints the address of a page (localhost only) with the task's instruction, a Start button and then
    its screen. The run is an agent's in everything else, and says that a person played it. An agent's
    options on turns, tokens, frames, delay and cost are not offered. With --env mac a task given by its
    folder opens in a window on the Mac you sit at."""
    from tide.tasks.folder import by_name

    mac = _mac_of(_place(env, connects=True))
    task = task if bench else by_name(task)
    if mac is not None and (Path(task) / "task.toml").is_file():
        from tide.direct.job import play

        language = given.pop("language")
        if any(value is not None for value in (bench, *given.values())):
            raise SystemExit(
                "A task on a Mac has its own times and takes only --player and --language"
            )
        raise typer.Exit(play(task, mac=mac, player=player, language=language))
    if not has_sandbox():
        raise SystemExit("Only a task given by its folder is played on a Mac")

    from tide.interface.agent_card import human_card
    from tide.plays.check import CAPTURE_FPS

    # Streaming, as a person has no turns. They watch the screen itself, not the frames.
    fixed = {"interaction_mode": "streaming", "model_input_fps": CAPTURE_FPS}
    options = run_options(given | fixed)
    card = human_card(player)
    suite, names, folders = _tasks([task], bench)
    _build_images()
    if folders:
        _get_ready(folders, [(options, card)], human=True)
        names = [str(source.directory) for source in folders.folders.values()]
    raise typer.Exit(by_hand.serve(names, suite=suite, options=options, card=card, human=True))


# ---- see the results -----------------------------------------------------------------------------


@app.command(rich_help_panel=RESULTS)
def view(
    folder: Annotated[Path, typer.Argument(help="The folder that holds the jobs.")] = Path("jobs"),
    port: Annotated[
        str, typer.Option("--port", "-p", help="A port, or a range to take a free one from.")
    ] = "8080-8089",
    host: Annotated[
        str,
        typer.Option(
            help="The address to serve on; 0.0.0.0 lets other computers in, to look only."
        ),
    ] = "127.0.0.1",
) -> None:
    """Look at jobs and their trials in the browser, with recordings and times."""
    raise typer.Exit(beneath.view(folder, port=port, host=host))


@app.command(rich_help_panel=RESULTS)
def report(
    jobs: list[Path] = typer.Argument(
        ...,
        help="The job's directory; more than one for a report over jobs that differ in their task "
        "seed only, or in their world tempo only, or over jobs of the same task folders, which sets "
        "products, agents and people side by side.",
    ),
    output: Path = typer.Option(None, "--output", help="Write the report to this file, too: JSON."),
    official: bool = typer.Option(False, "--official", hidden=True),  # the maintainers', private
) -> None:
    """Check finished jobs, add them up and show the result."""
    from tide.evaluation.harbor.report import harbor_report_main
    from tide.evaluation.harbor.scores import show

    jobs = list({job.resolve(): job for job in jobs}.values())  # each of them once
    arguments = [part for path in jobs for part in ("--job", str(path))]
    if output is not None:
        arguments += ["--output", str(output)]
    if official:
        arguments.append("--official")
    if missing := [str(job) for job in jobs if not (job / "config.json").is_file()]:
        raise typer.BadParameter(f"There is no job in {', '.join(missing)}", param_hint="JOBS")
    code = harbor_report_main(arguments)
    if not official:
        show(jobs)
    raise typer.Exit(code)


@app.command(rich_help_panel=RESULTS)
def pack(
    jobs: list[Path] = typer.Argument(
        ...,
        help="The results of tide run that go in, each its directory: one agent, on one setup. A "
        "directory of one trial takes that alone.",
    ),
    output: Path = typer.Option(Path("packages"), "--output", help="The folder it is written to."),
) -> None:
    """Put an agent's episodes into a package to hand in: a folder, and an archive of it."""
    from tide.evaluation import package
    from tide.evaluation.harbor.verdict import NewerFiles

    try:
        made = package.pack(jobs, output)
    except (package.PackageError, NewerFiles) as error:
        typer.echo(f"Not packed: {error}", err=True)
        raise typer.Exit(1) from None
    typer.echo((made / "README.md").read_text(encoding="utf-8"))
    typer.echo(f"Packed: {made}.tar.gz\nLook through {made} before you hand it in.")


@app.command(rich_help_panel=RESULTS)
def verify(
    package: Path = typer.Argument(..., help="A package of tide pack: its archive or its folder."),
    tasks: Path = typer.Option(
        None,
        "--tasks",
        help="The folder of the tasks it must have played, all of them in each run.",
    ),
) -> None:
    """Add a package's episodes up again, and say what does not fit: with each other, and with what was registered
    of them when they ended."""
    from tide.evaluation.package import PackageError
    from tide.evaluation.package import verify as problems

    try:
        wrong = problems(package, tasks=tasks)
        if to := register.address(register.bench_of(package)):
            unlike, known = register.held_against(package, to)
            wrong += unlike
            typer.echo(known)
    except PackageError as error:
        typer.echo(f"Not read: {error}", err=True)
        raise typer.Exit(1) from None
    except ConnectionError as error:
        typer.echo(error, err=True)
    if wrong:
        typer.echo("\n".join(wrong), err=True)
        raise typer.Exit(1)
    typer.echo(
        "Its score is what its episodes make" + (", and the tasks are these." if tasks else ".")
    )


@app.command(rich_help_panel=RESULTS)
def upload(
    package: Path = typer.Argument(..., help="A package of tide pack: its archive."),
) -> None:
    """Hand a package in: every task three times, and a page on which you say who you are."""
    from tide.evaluation.upload import NotUploaded, hand_in

    try:
        hand_in(package, typer.echo)
    except NotUploaded as error:
        typer.echo(f"Not uploaded. {error}", err=True)
        raise typer.Exit(1) from None


# ---- check tasks ---------------------------------------------------------------------------------


@app.command("list", rich_help_panel=RUN)
def what_there_is() -> None:
    """List what can stand after --bench, --task and --agent."""
    from tide.direct.product import load_product
    from tide.tasks.folder import EXAMPLES, folders_in, load_task
    from tide.tasks.suites import benches_here

    rows = [
        (name, version, f"{tasks} task{'s' * (tasks != 1)}")
        for name, version, tasks in benches_here()
    ]
    none = [
        "none is installed here: Realtime-Bench is one, https://github.com/RealtimeAgents/Realtime-Bench"
    ]
    lines = _columns(rows) if rows else none
    print("Benches, for --bench (a folder of tasks is one too):", *lines, sep="\n  ")
    if rows := [
        (one.name, _played_on(one), f"{len(load_task(one).card.say)} sentences")
        for one in folders_in(EXAMPLES)
    ]:
        print("\nTasks, for --task (your own by its folder):", *_columns(rows), sep="\n  ")
    rows = []
    for one in those_here():
        elsewhere = [name for name in ELSEWHERE if (one.folder / name / "install.sh").is_file()]
        # On some systems it is another program, or takes other accounts.
        alike: dict[tuple[str, ...], list[str]] = {}
        for system in (*elsewhere, "macos"):
            card = load_product(str(one.folder), system).card
            said = card.version, ", ".join(card.models), "hears" if card.speech else ""
            alike.setdefault(said, []).append("mac" if system == "macos" else system)
        for (its_version, *more), systems in alike.items():
            rows.append((one.name, its_version, ", ".join(systems), *more))
    print("\nAgents, for --agent (your own by its folder):", *_columns(rows), sep="\n  ")


def _played_on(task: Path) -> str:
    from tide.tasks.folder import is_made_for

    kinds = {place.system: kind for kind, place in PLACES.items()}
    return ", ".join(kind for system, kind in kinds.items() if is_made_for(task, system))


def _columns(rows: list[tuple[str, ...]]) -> list[str]:
    widths = [max(map(len, column)) for column in zip(*rows, strict=True)]
    return ["  ".join(map(str.ljust, row, widths)).rstrip() for row in rows]


# What a release needs of the suites; tide list is for people.
@app.command(rich_help_panel=TASKS, hidden=True)
def suites(
    folders: list[Path] = typer.Argument(
        None, help="Folders of tasks with a dataset.toml, in place of what is installed."
    ),
) -> None:
    """List the task suites and the harness with their version and hash.

    +dev means the hash differs from its lock. To release, set every manifest's version and suite_hash,
    the version and hash of a dataset.toml, and those of tide/harness_release.toml to the printed values."""
    from tide.evaluation.config import harness_fingerprint, harness_version
    from tide.tasks.catalog import all_tasks, catalogs
    from tide.tasks.dataset import bench_in
    from tide.tasks.folder import folders_in
    from tide.tasks.suites import load_suite

    def of_folders(places) -> None:
        for bench in filter(None, map(bench_in, places)):
            tasks = len(folders_in(bench.folder))
            print(f"{bench.name}@{bench.version()}\t{tasks} tasks\t{bench.hash()}")

    if folders:
        return of_folders(folders)
    # Every task loads first, as a run loads it: a task its adapter refuses is no release.
    all_tasks()
    harness = harness_fingerprint()
    print(f"harness@{harness_version(harness)}\t\t{harness}")

    names = sorted({path.stem for catalog in catalogs() for path in catalog.suites.glob("*.yaml")})
    for name in names:
        suite = load_suite(name)
        print(f"{suite.suite_id}@{suite.version}\t{suite.expected_total} tasks\t{suite.hash}")
    of_folders(one.desktop for one in catalogs() if one.desktop)


@app.command(  # what it does not know it gives to tide run, which does
    rich_help_panel=TASKS,
    context_settings={"allow_extra_args": True, "ignore_unknown_options": True},
)
def check(
    context: typer.Context,
    tasks: list[str] = typer.Option(
        ...,
        "--task",
        help="A task's name (`tide list`), its folder or a folder of tasks; repeat it for more.",
    ),
    clock: bool = typer.Option(
        False,
        "--clock",
        help="Check instead that the task's application keeps time at a tempo and when paused.",
    ),
) -> None:
    """Check tasks with their scripted plays (tests/plays.py).

    Each play must end as the task says, and an idle, a random and a blind one must not pass. Takes the
    options of tide run."""
    from tide.plays.check import check as check_plays

    if clock:
        _refuse("not with --clock", dict.fromkeys(context.args, True))
        raise typer.Exit(max(by_hand.check_clock(task) for task in tasks))

    def play(arguments: list[str], agents: list[dict]) -> None:
        with beneath.played_by(agents):
            app(["run", *arguments], standalone_mode=False)

    raise typer.Exit(check_plays(tasks, context.args, play))


def main() -> None:
    # Harbor's telemetry would report each job's agent and model names; users opt in with 1.
    os.environ.setdefault("HARBOR_TELEMETRY", "0")
    # What tide starts on this computer is not reached through a proxy, by whichever way it is called.
    # Of the two names programs read the small one first, so both get what the user has in either.
    own = os.environ.get("no_proxy") or os.environ.get("NO_PROXY")
    os.environ["no_proxy"] = os.environ["NO_PROXY"] = ",".join(
        filter(None, (own, "127.0.0.1,localhost"))
    )
    # In a file or a pipe, too, each line shows when it is printed: tide setup takes many minutes.
    sys.stdout.reconfigure(line_buffering=True)
    app()
