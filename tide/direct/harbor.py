"""A Harbor trial of a finished product, or of a person in its place: its environment is the guest, its
agent the one who plays, and its verifier the task's grade.

Harbor's order is kept: the environment starts; the agent's setup signs the product in and starts it;
the agent's run is the course of the episode (course.py), whose evaluation stays with the
environment; the verifier writes the verdict; the environment is deleted.
"""

from __future__ import annotations

import asyncio
import math
import shlex
from abc import abstractmethod
from contextlib import contextmanager
from typing import Literal
from uuid import uuid4

from harbor.agents.base import BaseAgent
from harbor.agents.options import AgentOptions
from harbor.environments.base import BaseEnvironment, ExecResult
from harbor.environments.capabilities import (
    EnvironmentCapabilities,
    EnvironmentResourceCapabilities,
)
from harbor.models.verifier.result import VerifierResult
from harbor.verifier.base import BaseVerifier
from pydantic import ConfigDict, Field

from tide.direct.accounts import hidden, load_account, user_settings, variables
from tide.direct.course import play
from tide.direct.guest import Guest, GuestError
from tide.direct.image import identity
from tide.direct.mac import mac_at
from tide.direct.mac_guest import MacGuest
from tide.direct.player import Person, Player, ProductPlayer
from tide.direct.product import LISTEN_S, ProductFailed, load_product
from tide.direct.records import write_verdict
from tide.direct.sandbox import Sandbox, product_image
from tide.direct.windows import image as windows
from tide.direct.windows.guest import WindowsGuest
from tide.entity.config import DEFAULT_TASK_SEED
from tide.evaluation.config import tide_version
from tide.evaluation.records.model_calls import model_usage
from tide.interface.agent_card import human_card
from tide.sandbox.apptainer import runtime_identity
from tide.tasks.conversation import JUDGE_S, EpisodeBroken
from tide.tasks.dataset import bench_noted
from tide.tasks.folder import Task, TaskCard, fingerprint, load_task, made_by
from tide.tasks.user import load_user

# What an episode may take beside its conversation, were each step as slow as it is allowed to be:
# the starts of the machine and the product, the desktop, and at the end the film and the logs.
SPARE_S = 3600
# Where a product may leave files for the trial, which Harbor fetches at the end.
LOGS = "/logs/agent"


def longest_life_s(card: TaskCard) -> int:
    """How long an episode can need its machine, also when the sentences are said aloud."""
    speech = sum(line.longest_speech_s + 2 * LISTEN_S for line in card.say)
    judging = JUDGE_S if card.say[-1].judged == "once" else 0
    return math.ceil(SPARE_S + card.longest_s + speech + judging)


def chosen_user(kind: str | None) -> dict[str, str]:
    """The simulated user's settings that --simulated-user makes."""
    return {"kind": kind} if kind else {}


@contextmanager
def _whose_fault():
    """Only ProductFailed is held against the product. Whatever else ends an episode broke it, and
    has a name by which it is run again and not counted (job.py)."""
    try:
        yield
    except (ProductFailed, EpisodeBroken, GuestError):
        raise
    except Exception as error:
        raise EpisodeBroken(f"{type(error).__name__}: {error}") from error


class GuestEnvironment(BaseEnvironment):
    """A guest (guest.py) as Harbor knows environments."""

    system: str  # macos, linux or windows
    guest: Guest | None = None  # from the start on
    image: dict  # what the result says of the guest's image, once that runs
    evaluation: dict | None = None  # once the conversation is over

    def __init__(self, *args, language: str | None = None, seed: int = DEFAULT_TASK_SEED, **kwargs):
        self._language = language  # that the user speaks; None: the task's own
        self.seed = seed  # what the task's server makes its world from
        super().__init__(*args, **kwargs)

    @property
    def capabilities(self):
        return EnvironmentCapabilities()

    @classmethod
    def resource_capabilities(cls):
        return EnvironmentResourceCapabilities()  # the image decides them

    def _validate_definition(self):
        self.task = load_task(self.environment_dir.parent, self.system, self._language)

    async def start(self, force_build=False):
        with _whose_fault():
            await asyncio.to_thread(self._start)

    def _start(self) -> None:
        self._start_guest()
        self.guest.run(f"mkdir -p {LOGS} /logs/verifier /logs/artifacts")

    @abstractmethod
    def _start_guest(self) -> None: ...

    def _show_screen(self, url: str, where: str) -> None:
        """Tell where the guest's screen can be watched."""
        (self.trial_paths.trial_dir / "screen.txt").write_text(f"{url}\n")
        print(f"Watch it on {where}: open {url}", flush=True)

    async def stop(self, delete=True):
        if self.guest is None:
            return
        try:
            await asyncio.to_thread(self.guest.delete if delete else self.guest.shut_down)
        except GuestError as error:
            # What was judged stays judged, and the guest goes by itself when its time is up.
            self.logger.warning(f"{self.guest.name} was not deleted: {error}")
        self.guest = None

    # ---- what Harbor does in it --------------------------------------------------------------
    async def exec(self, command, cwd=None, env=None, timeout_sec=None, user=None):
        if cwd:
            command = f"cd {shlex.quote(cwd)} && {command}"
        if self._resolve_user(user) == "root":
            command = self._as_root(command)
        # Through its input: a command line could be read by anyone on either computer.
        done = await asyncio.to_thread(
            self.guest.run,
            f". /dev/stdin; {command}",
            stdin=variables(self._merge_env(env) or {}),
            timeout=timeout_sec or 600,
            check=False,
        )
        return ExecResult(
            return_code=done.returncode,
            stdout=done.stdout.decode(errors="replace"),
            stderr=done.stderr.decode(errors="replace"),
        )

    @abstractmethod
    def _as_root(self, command: str) -> str: ...

    async def upload_file(self, source_path, target_path):
        await asyncio.to_thread(self.guest.put, source_path, str(target_path))

    async def upload_dir(self, source_dir, target_dir):
        await self.upload_file(source_dir, target_dir)

    async def download_file(self, source_path, target_path):
        await asyncio.to_thread(self.guest.get, str(source_path), target_path)

    async def download_dir(self, source_dir, target_dir):
        await self.download_file(source_dir, target_dir)


class DirectEnvironment(GuestEnvironment):
    """A guest on a Mac."""

    system = "macos"

    def __init__(
        self,
        *args,
        host: str,
        image: str,
        vnc: bool = False,
        window: bool = False,
        lives_s: int | None = None,
        **kwargs,
    ):
        self._host, self._image, self._vnc, self._window = host, image, vnc, window
        self._lives_s = lives_s  # None: as long as the task can take
        super().__init__(*args, **kwargs)

    @staticmethod
    def type():
        return "tide-macos"

    def _start_guest(self) -> None:
        self.image = identity(self._host, self._image)
        # A name of its own for each attempt: the guest of the last may still be there.
        name = f"tide-{self.session_id}"[:55] + f"-{uuid4().hex[:4]}"
        self.guest = MacGuest(name, host=self._host, vnc=self._vnc, window=self._window)
        self.guest.start(self._image, lives_s=self._lives_s or longest_life_s(self.task.card))
        if self._vnc:
            self._show_screen(self.guest.screen_url(), mac_at(self._host).called)

    def _as_root(self, command: str) -> str:
        return f"sudo -n sh -c {shlex.quote(command)}"


class LinuxEnvironment(GuestEnvironment):
    """tide's Linux sandbox with a product on it."""

    system = "linux"

    def __init__(self, *args, product: str, shared_network: bool = False, **kwargs):
        self._image = product_image(load_product(product, self.system))
        self._own_network = not shared_network
        super().__init__(*args, **kwargs)

    @staticmethod
    def type():
        return "tide-linux"

    @property
    def capabilities(self):
        # Chrome's alone (sandbox/linux_desktop.py): the product goes on reaching the network.
        return EnvironmentCapabilities(disable_internet=True)

    def _start_guest(self) -> None:
        self.image = runtime_identity((self._image,))
        lives_s = longest_life_s(self.task.card)
        self.guest = Sandbox(self._image, lives_s=lives_s, own_network=self._own_network)
        self.guest.start()

    def _as_root(self, command: str) -> str:
        return command  # it has no root, and whatever an episode writes there is its user's


class WindowsEnvironment(GuestEnvironment):
    """A guest with Windows, on this computer."""

    system = "windows"

    def __init__(self, *args, image: str, vnc: bool = False, **kwargs):
        self._image, self._vnc = image, vnc
        super().__init__(*args, **kwargs)

    @staticmethod
    def type():
        return "tide-windows"

    def _start_guest(self) -> None:
        self.image = windows.identity(self._image)
        self.guest = WindowsGuest()
        self.guest.start(windows.disk_of(self._image), lives_s=longest_life_s(self.task.card))
        if self._vnc:
            self._show_screen(self.guest.screen_url(), "this computer")

    async def upload_dir(self, source_dir, target_dir):
        # After the episode Harbor brings the logs back, for a verifier that runs in the machine. tide's does not, and
        # Windows lets nobody replace a log that the product still has open.
        if str(target_dir) != LOGS:
            await super().upload_dir(source_dir, target_dir)

    def _as_root(self, command: str) -> str:
        return command  # its user is an administrator


class DirectAgentOptions(AgentOptions):
    model_config = ConfigDict(extra="forbid")

    product: str  # its folder
    system: Literal["macos", "linux", "windows"] = "macos"  # of the machine it runs on
    # The account by its name in the accounts file, never what is in it: Harbor keeps these options.
    account: str
    accounts: str | None = None
    model: str = Field(min_length=1)
    input: Literal["text", "speech"] = "text"  # how the sentences reach the product
    user: str | None = None  # the kind of simulated user, in place of the task's


class _PlayingAgent(BaseAgent):
    """A player (player.py) as Harbor knows agents: its setup gets them ready, and its run is the
    episode."""

    _player: Player  # from the setup on

    @staticmethod
    def name():
        return "tide"

    def version(self):
        return tide_version()

    def to_agent_info(self):
        """Who played, by whom Harbor groups results, and not tide."""
        return super().to_agent_info().model_copy(update=self._called())

    @abstractmethod
    def _called(self) -> dict[str, str]:
        """Their name and version."""

    async def setup(self, environment):
        with _whose_fault():
            await asyncio.to_thread(self._get_ready, environment)

    def _get_ready(self, environment: GuestEnvironment) -> None:
        self._player = self._who_plays(environment.task)
        self._player.get_ready(environment.guest)

    @abstractmethod
    def _who_plays(self, task: Task) -> Player: ...

    async def run(self, instruction, environment, context):
        folder = environment.task.folder
        # Before it is played: somebody may be at work on the bench by the time it is over, or the way to the
        # computer broken, and what was played would be lost with that.
        of_the_task = {
            "task_fingerprint": fingerprint(folder),
            **made_by(folder),
            **bench_noted(folder, environment.system),
        }
        with _whose_fault():
            of_the_task["computer"] = await asyncio.to_thread(environment.guest.computer)
            played = await asyncio.to_thread(
                play,
                environment.task,
                environment.guest,
                self._player,
                self.logs_dir,
                seed=environment.seed,
            )
        environment.evaluation = played.evaluation
        # Harbor's own fields, for its pages and its job's sum.
        used = played.used or {}
        context.n_input_tokens = used.get("input_tokens")
        context.n_cache_tokens = used.get("cached_input_tokens")
        context.n_output_tokens = used.get("output_tokens")
        context.cost_usd = used.get("cost_usd")
        context.model_usage = model_usage(self.logs_dir)
        context.metadata = {
            "tide": tide_version(),
            **self._player.card.recorded(),
            **self._player.recorded(),
            "system": environment.system,
            "language": environment.task.language,
            "image": environment.image,
            **of_the_task,
            **({"usage": played.used} if played.used else {}),
            "active_loop": {"start_unix_s": played.began, "end_unix_s": played.ended},
        }


class DirectAgent(_PlayingAgent):
    options_model = DirectAgentOptions

    def _called(self) -> dict[str, str]:
        card = load_product(self.options.product, self.options.system).card
        return {"name": card.name, "version": card.version}

    def _who_plays(self, task: Task) -> Player:
        product = load_product(self.options.product, self.options.system)
        _, account = load_account(self.options.accounts, self.options.account)
        account.check()
        # Harbor takes what these hold out of the text files of the trial (Trial._scrub_jobs_dir),
        # which counts for those it packs in the guest by itself.
        self._extra_env |= hidden(account)
        own = user_settings(self.options.accounts, self.options.account)
        own |= chosen_user(self.options.user)
        return ProductPlayer(
            product,
            account,
            model=self.options.model,
            input=self.options.input,
            language=task.language,
            logs=self.logs_dir,
            user=load_user(own, task.card.user, chosen_user(self.options.user)),
            # Where the key is makes nobody another user.
            user_set={
                name: v for name, v in own.items() if name not in ("api_key_name", "env_file")
            },
        )


class DirectHumanOptions(AgentOptions):
    model_config = ConfigDict(extra="forbid")

    player: str | None = None  # the name they gave


class DirectHuman(_PlayingAgent):
    options_model = DirectHumanOptions

    def _called(self) -> dict[str, str]:
        card = human_card(self.options.player)
        return {"name": card.name, "version": card.version}

    def _who_plays(self, task: Task) -> Player:
        return Person(self.options.player)


class DirectVerifier(BaseVerifier):
    async def verify(self):
        reward = write_verdict(self.trial_paths.verifier_dir, self.environment.evaluation)
        return VerifierResult(rewards={"reward": reward})
