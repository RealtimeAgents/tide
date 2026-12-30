"""``tide run`` with a product, ``tide setup`` for a product, a Mac or Windows, and ``tide human`` on a Mac."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Iterable, Sequence
from pathlib import Path

from harbor.models.task.config import EnvironmentConfig

from tide.direct.accounts import FILE, AccountError, load_account, user_settings
from tide.direct.harbor import chosen_user, longest_life_s
from tide.direct.image import (
    IMAGE,
    check_applications,
    check_image,
    ensure_image,
    ensure_linux_images,
    images,
    make_product_image,
)
from tide.direct.mac import mac_at
from tide.direct.mac_guest import GuestError
from tide.direct.product import Product, load_product
from tide.direct.sandbox import product_image
from tide.direct.software import load_app
from tide.direct.speech import check_voices
from tide.direct.windows import image as windows
from tide.evaluation.harbor.beneath import run_job
from tide.evaluation.harbor.job_config import harbor_datasets
from tide.evaluation.harbor.job_file import with_harbors
from tide.sandbox import places
from tide.sandbox.apptainer import build_image
from tide.sandbox.linux_machine import LinuxMachine
from tide.sandbox.own_network import slirp4netns
from tide.sandbox.places import ELSEWHERE, OWN, place_named
from tide.sandbox.virtual_machine import QEMU
from tide.tasks.folder import Task, load_task, load_tasks, problems, refuse_elsewhere
from tide.tasks.user import load_user

# How long Harbor waits for the machine, and then for the product. tide's own limits add up to less,
# so that one of them, which knows whose fault it is, ends what hangs.
START_S = 900
_HARBOR = "tide.direct.harbor"
# How long a person's machine is kept at most, who reads before they start and takes their time.
PERSON_S = 3 * 3600

SHARED_NETWORK = (
    "The sandbox shares this computer's network: the product can reach whatever listens on it, such as "
    "a database or a browser's debugging port."
)


def image_of(product: Product) -> str:
    return f"tide-{product.card.name}"


def job_config(
    datasets: list[dict],
    *,
    name: str,
    environment: dict,
    agent: dict,
    player: str = "DirectAgent",
    machine: str = "DirectEnvironment",
    longest_s: float | None = None,
) -> dict:
    """The job in which ``player``, called ``name``, plays with the options ``agent`` on a ``machine`` with the options
    ``environment``, both classes of harbor.py. A task sets no limit for the agent: the conversation has
    its own, and all around it is tide's work. ``longest_s`` is how long the longest of them can need."""
    return {
        "jobs_dir": "jobs",
        "n_concurrent_trials": 1,
        # An episode the machine or the network broke says nothing about the product (harbor.py). A
        # person is not made to play twice.
        "retry": {
            "max_retries": 1 if player == "DirectAgent" else 0,
            "include_exceptions": ["EpisodeBroken", "GuestError"],
        },
        "environment": {
            "import_path": f"{_HARBOR}:{machine}",
            "kwargs": {key: value for key, value in environment.items() if value is not None},
        },
        "environment_build_timeout_multiplier": START_S / EnvironmentConfig().build_timeout_sec,
        "agents": [
            {
                "name": name,
                "import_path": f"{_HARBOR}:{player}",
                "model_name": agent.get("model"),
                "override_setup_timeout_sec": START_S,
                # A task may set one for the agents of other harnesses.
                "override_timeout_sec": longest_s,
                "kwargs": {key: value for key, value in agent.items() if value is not None},
            }
        ],
        "verifier": {"import_path": f"{_HARBOR}:DirectVerifier"},
        "datasets": datasets,
    }


def play(task: str, *, mac: str, player: str | None, language: str | None = None) -> int:
    """``tide human`` with a task's folder and a Mac: a person who sits at the Mac ``mac`` (mac.py mac_at) plays
    it in a window there (human.py), on the image all products start from."""
    try:
        tasks = [load_task(task, language=language)]
        if IMAGE not in images(mac):
            its = mac_at(mac)
            raise ValueError(
                f"{its.called} has no image {IMAGE}; make it with tide setup{its.option}"
            )
        check_applications(mac, IMAGE, tasks)
        ensure_linux_images(mac, tasks)
        places.check_room(f"mac:{mac}" if mac else OWN, 1)
    except (GuestError, ValueError) as error:
        raise SystemExit(str(error)) from None
    config = job_config(
        harbor_datasets(task.folder for task in tasks),
        name="human",
        environment={
            "host": mac,
            "image": IMAGE,
            "window": True,
            "lives_s": PERSON_S,
            "language": language,
        },
        agent={"player": player},
        player="DirectHuman",
        longest_s=PERSON_S,
    )
    return run_job(config)


_ON_A_MAC = "on a Mac, with --env mac:HOST"
# Where an option of tide run and tide setup does something, by the system, when it does not everywhere.
_VIRTUAL = {"macos": _ON_A_MAC, "windows": "on Windows, with --env windows"}
_ONLY = {
    "speech": {"macos": _ON_A_MAC},
    "vnc": _VIRTUAL,
    "image": _VIRTUAL,
    "app": _VIRTUAL,
    "rebuild_base": _VIRTUAL,
    "shared_network": {"linux": "on Linux"},
}


def _refuse_on(system: str, **given: object) -> None:
    """ValueError when one of these options was given that does nothing on ``system``."""
    idle = [name for name, value in given.items() if value and system not in _ONLY[name]]
    if idle:
        like_the_first = [name for name in idle if _ONLY[name] == _ONLY[idle[0]]]
        flags = ", ".join(f"--{name.replace('_', '-')}" for name in like_the_first)
        raise ValueError(f"{flags}: only {' or '.join(_ONLY[idle[0]].values())}")


def make_linux_image(product: Product, *, rebuild: bool = False) -> None:
    """Make the image of a ``product`` for Linux, unless there is one of what installs it now. ValueError
    when it cannot be made."""
    image = product_image(product)
    try:
        print(f"Image ready: {build_image(image, anew=rebuild)}", flush=True)
    except subprocess.CalledProcessError:
        raise ValueError(f"The image {image.name} could not be made, see above") from None
    except RuntimeError as error:  # there is no Apptainer
        raise ValueError(str(error)) from None


def _ready_on_linux(product: Product, tasks: list[Task], *, own_network: bool) -> None:
    """Make the images an episode needs, and fetch what gives it a network of its own. ValueError for a task
    that cannot be played there."""
    make_linux_image(product)
    there = LinuxMachine(product_image(product)).equipment()
    if lacks := [problem for task in tasks for problem in problems(task, there)]:
        raise ValueError("\n".join(lacks))
    _make_server_images(tasks)
    if own_network:
        try:
            slirp4netns()
        except RuntimeError as error:
            raise ValueError(f"{error}; --shared-network does without it") from None


def _make_server_images(tasks: list[Task]) -> None:
    """Those that servers of the ``tasks`` run in, on this computer."""
    for image in {task.desktop.image for task in tasks} - {None}:
        build_image(image)


def play_product(
    name: str,
    folders: Iterable[Path],
    *,
    place: str,
    account: str | None = None,
    accounts: str | None = None,
    model: str | None = None,
    image: str | None = None,
    speech: bool = False,
    language: str | None = None,
    seed: int | None = None,
    user: str | None = None,
    vnc: bool = False,
    shared_network: bool = False,
    at_once: int = 1,
    options: Sequence[str] = (),
    harbor: dict | None = None,
) -> int:
    """``tide run`` with a product: the one called ``name`` plays the tasks in ``folders`` at ``place``
    (sandbox/places.py): in a virtual machine on a Mac or with Windows, or in tide's Linux sandbox;
    ``options`` are Harbor's, and ``harbor`` what a file says to it (job_file.py). Its exit code. SystemExit
    for what cannot be, before an image is made or the Mac is asked anything where that can be known."""
    system, mac = place_named(place).system, place.partition(":")[2]
    try:
        _refuse_on(system, speech=speech, vnc=vnc, image=image, shared_network=shared_network)
        product = load_product(name, system)
        if speech and not product.card.speech:
            raise ValueError(f"{product.card.name} cannot be spoken to (speech in product.yaml)")
        tasks = load_tasks(folders, system, language)
        refuse_elsewhere(tasks, place, computers=False)
        if speech:
            check_voices(tasks)
        account, used = load_account(accounts, account)
        used.check()
        own = user_settings(accounts, account)
        users = [load_user(own, task.card.user, chosen_user(user)) for task in tasks]
        if product.card.asks:
            for one in {json.dumps(one.recorded()): one for one in users}.values():
                one.check()
        if not speech and not product.file("run.sh").is_file():
            raise ValueError(
                f"{product.card.name} has no run.sh, which hands it what the user says"
            )
        model = product.model(used.type, model)
        plays = "--print-config" not in options  # else nothing is made for it
        if system != "linux":
            image = image or image_of(product)
        if system == "macos":
            check_image(mac, image, product)
            check_applications(mac, image, tasks)
            if plays:
                ensure_linux_images(mac, tasks)
        elif system == "windows":
            windows.check_image(image, product)
            windows.check_applications(image, tasks)
            if plays:
                build_image(QEMU)
                _make_server_images(tasks)
        elif plays:
            _ready_on_linux(product, tasks, own_network=not shared_network)
        if plays:
            places.check_room(place, at_once, tasks, image=image)
    except (AccountError, GuestError, ValueError) as error:
        raise SystemExit(str(error)) from None
    notes = (ELSEWHERE.get(system), speech and "spoken to", language and f"in {language}")
    how = "".join(f", {note}" for note in notes if note)
    print(
        f"{product.card.name} {product.card.version} with {model} on account {account}{how}",
        flush=True,
    )
    agent = {
        "product": str(product.folder),
        "account": account,
        "accounts": str(Path(accounts or FILE).resolve()) if accounts or FILE.is_file() else None,
        "model": model,
        "input": "speech" if speech else "text",
        "user": user,
    }
    datasets = harbor_datasets(task.folder for task in tasks)
    longest_s = max(longest_life_s(task.card) for task in tasks)
    if system == "linux":
        if shared_network:
            print(SHARED_NETWORK, flush=True)
        config = job_config(
            datasets,
            name=product.card.name,
            environment={
                "product": agent["product"],
                "language": language,
                "seed": seed,
                "shared_network": shared_network or None,
            },
            agent=agent | {"system": system},
            machine="LinuxEnvironment",
            longest_s=longest_s,
        )
    elif system == "windows":
        config = job_config(
            datasets,
            name=product.card.name,
            environment={"image": image, "vnc": vnc, "language": language, "seed": seed},
            agent=agent | {"system": system},
            machine="WindowsEnvironment",
            longest_s=longest_s,
        )
    else:
        config = job_config(
            datasets,
            name=product.card.name,
            environment={
                "host": mac,
                "image": image,
                "vnc": vnc or product.card.hand,
                "language": language,
                "seed": seed,
            },
            agent=agent,
            longest_s=longest_s,
        )
    return run_job(with_harbors(config, harbor or {}), options)


def set_up(
    place: str,
    product: str | None,
    *,
    apps: Sequence[str] = (),
    rebuild: bool = False,
    rebuild_base: bool = False,
) -> None:
    """``tide setup`` with --agent, or for a Mac or Windows: the image of a ``product`` at ``place``
    (sandbox/places.py), and but for the Linux sandbox first the one that all of them start from, with ``apps``
    beside those tide has."""
    system, mac = place_named(place).system, place.partition(":")[2]
    try:
        _refuse_on(system, app=apps, rebuild_base=rebuild_base)
        chosen = load_product(product, system) if product else None
        wanted = [load_app(app, system) for app in apps]
        if system == "linux":
            make_linux_image(chosen, rebuild=rebuild)
        elif system == "windows":
            windows.ensure_image(wanted, rebuild=rebuild_base)
            if chosen is not None:
                windows.make_product_image(image_of(chosen), chosen, rebuild=rebuild)
        else:
            ensure_image(mac, wanted, rebuild=rebuild_base)
            if chosen is not None:
                make_product_image(mac, image_of(chosen), chosen, rebuild=rebuild)
    except (GuestError, ValueError) as error:
        raise SystemExit(str(error)) from None
