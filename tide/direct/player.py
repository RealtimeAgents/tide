"""Who does a task past tide, with eyes and hands of their own: a finished product, or a person in its
place. The course of an episode (course.py) asks them, in this order: ``get_ready`` before the desktop
stands, ``ready_for`` once it does, ``hear`` for each sentence of the user's, and ``recorded``.

A ProductFailed from ``get_ready`` or ``hear`` is held against them. Whatever else goes wrong broke the
episode.
"""

from __future__ import annotations

import shutil
import subprocess
import time
from abc import ABC, abstractmethod
from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager, ExitStack, nullcontext
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING

from tide.direct import codex_usage, model_proxy
from tide.direct.accounts import hidden
from tide.direct.asking import reachable
from tide.direct.guest import GuestError
from tide.direct.hand import SEEN_LATE_S, hand
from tide.direct.human import Page
from tide.direct.product import (
    LISTEN_S,
    NOTHING_SAID,
    START_S,
    USAGE_S,
    Product,
    ProductFailed,
)
from tide.direct.speech import Speech
from tide.evaluation.records.model_calls import codex_calls, proxied_calls, read_calls
from tide.interface.agent_card import AgentCard, human_card
from tide.tasks.conversation import EpisodeBroken

if TYPE_CHECKING:
    from tide.direct.accounts import Account
    from tide.direct.guest import Guest
    from tide.tasks.conversation import Conversation, Line
    from tide.tasks.folder import Task
    from tide.tasks.user import User


class Player(ABC):
    card: AgentCard
    applications: tuple[str, ...] = ()  # those of their own that may stand open on the desktop
    midway = False  # whether they take a sentence while at work on the last
    aloud = False  # whether hear() says the sentence, and returns when that began and ended
    gives_up: Callable[[Line], bool] | None = None  # who has it is stopped by no limit
    user: User | None = None  # who confirms what they ask, if they can ask
    # How soon the user allows what the system asks (permissions.py); None when they see to it themselves.
    allows_after_s: float | None = None
    # When tide pressed keys of its own for the user, and when it clicked, too, from and to by time.monotonic().
    pressed_for_them: Sequence[tuple[float, float]] = ()
    clicked_for_them: Sequence[tuple[float, float]] = ()

    @abstractmethod
    def get_ready(self, guest: Guest) -> None:
        """Before the desktop is set up, so that what they open stands behind it."""

    def ready_for(
        self, task: Task, guest: Guest, conversation: Conversation
    ) -> AbstractContextManager[None]:
        """Once the desktop stands. Within the context they wait for the first sentence, and then for
        each that follows."""
        return nullcontext()

    @abstractmethod
    def hear(self, line: Line, left_s: float) -> tuple[float, float] | None:
        """Take a sentence, and return when they have finished with it; the episode can last another
        ``left_s`` seconds. It runs on a thread of its own, with ``midway`` for several sentences at a
        time, and may still run when the episode is over and its machine gone."""

    def model_calls(self) -> tuple[str, list[dict]] | None:
        """What their model was asked up to now, a dict for each call (records/model_calls.py), and who
        counted: tide or the agent; None when nobody did. ProductFailed when the agent has a way to say so and
        it fails."""
        return None

    @abstractmethod
    def recorded(self) -> dict:
        """What the result says of them beside the card."""


class ProductPlayer(Player):
    def __init__(
        self,
        product: Product,
        account: Account,
        *,
        model: str,
        input: str,
        language: str | None,
        logs: Path,
        user: User,
        user_set: dict | None = None,
    ):
        """``input``: text or speech, how the sentences reach the product. ``language``: what the user
        speaks, when the task says it. ``user`` confirms what it asks, if its scripts pass that on;
        ``user_set`` is what whoever runs it says of them, whatever the task does. What the scripts
        print goes to the folder ``logs``."""
        self._user_set = user_set or {}
        self._product, self._account, self._logs = product, account, logs
        self._counter: subprocess.Popen | None = None  # tide's program that counts the calls
        self._read: Callable[[str], list[dict]] | None = None  # what it wrote down
        self._input, self.aloud = input, input == "speech"
        self.pressed_for_them, self.clicked_for_them = [], []
        self.card = product.agent_card(account.type, model)
        self.applications, self.midway = product.card.applications, product.card.midway
        self.user = user if product.card.asks else None
        self.allows_after_s = user.settings.waits_s
        self._used = ExitStack()  # until the episode is over
        self._values = {
            "TIDE_ACCOUNT": account.type,
            "TIDE_MODEL": model,
            "TIDE_INPUT": input,
            "TIDE_LANGUAGE": language or "",
        }

    def get_ready(self, guest: Guest) -> None:
        self._guest = guest
        guest.hide(hidden(self._account).values())
        self._values |= self._used.enter_context(self._account.give(guest))
        # Today's scripts: only what install.sh does needs the image made anew. The trial keeps them.
        kept = self._logs / "adapter"

        def left_out(folder: str, names: list[str]) -> list[str]:
            # The results lie in the product's own folder when tide is run there.
            around = {Path(folder, name) for name in names} & {*kept.resolve().parents}
            return [name for name in names if name == "__pycache__" or Path(folder, name) in around]

        shutil.copytree(self._product.folder.resolve(), kept, ignore=left_out, dirs_exist_ok=True)
        self._product.bring(guest, kept)
        if self._account.type in self._product.card.proxied:
            self._values["TIDE_MODEL_URL"] = self._open_proxy()
        elif self._account.type == "codex":
            self._listen_to_codex()
        if self.user is not None:
            self._values["TIDE_USER"] = self._used.enter_context(reachable(self.user, guest))
        if self._product.card.hand:
            self._values["TIDE_HAND"] = self._used.enter_context(hand(guest, self.clicked_for_them))
        self._run("start.sh", {}, log="start.log", timeout=START_S)

    def ready_for(
        self, task: Task, guest: Guest, conversation: Conversation
    ) -> AbstractContextManager[None]:
        if self.aloud:
            self._speech = Speech(guest, task)
        return self._used

    def hear(self, line: Line, left_s: float) -> tuple[float, float] | None:
        if self.aloud:
            return self._listen(line)
        values = {"TIDE_INSTRUCTION": line.text, "TIDE_DURATION_S": f"{left_s:.0f}"}
        return self._run("run.sh", values, timeout=left_s)

    def _open_proxy(self) -> str:
        """Have the guest take the model's calls at an address of its own; that address."""
        self._read = proxied_calls
        to = self._values.get("TIDE_MODEL_URL", self._account.base_url)
        return f"http://127.0.0.1:{self._count(model_proxy, '--to', to)}"

    def _listen_to_codex(self) -> None:
        """Have the guest's Codex CLI report the calls it makes, for a product that works through it."""
        self._read = codex_calls
        setting = codex_usage.SETTING.format(port=self._count(codex_usage))
        self._guest.run(
            "cd ~/.codex; touch config.toml; old=$(cat config.toml); "
            """{ cat; printf '%s\\n' "$old"; } >config.toml""",
            stdin=setting.encode(),
        )

    def _count(self, program: ModuleType, *options: str) -> int:
        """Start a ``program`` of tide's in the guest that writes the calls down; the port it listens on."""
        guest, script = self._guest, f"{self._guest.folder}/{Path(program.__file__).name}"
        guest.put(Path(program.__file__), script)
        self._calls = f"{guest.folder}/calls.jsonl"
        asked = " ".join([guest.python, script, *options, "--calls", self._calls])
        self._counter = guest.follow(f"exec {asked}")
        if not (port := self._counter.stdout.readline().strip()):
            raise GuestError(f"The program that counts the model's calls did not start: {asked}")
        return int(port)

    def model_calls(self) -> tuple[str, list[dict]] | None:
        if self._counter is not None:
            if self._read is codex_calls:
                time.sleep(codex_usage.LATE_S)
            written = self._guest.run(f"cat {self._calls}").stdout.decode()
            self._counter.terminate()  # nobody looks at what it still does
            if calls := self._read(written):
                return "tide", calls
        if not self._product.file("usage.sh").is_file():
            return None
        printed = self._logs / "usage.log"
        self._run("usage.sh", {}, log=printed.name, timeout=USAGE_S)
        calls = read_calls(printed.read_text(encoding="utf-8", errors="replace"))
        printed.unlink()  # all of it is in the calls
        return ("agent", calls) if calls else None

    def recorded(self) -> dict:
        voice = {"voice": self._speech.voice.recorded()} if self.aloud else {}
        user = {"user": self.user.recorded()} if self.user is not None else {}
        if self._user_set:
            user["user_set"] = self._user_set
        return {"input": self._input, **voice, **user}

    def _listen(self, line: Line) -> tuple[float, float]:
        self._press("listen.sh")
        try:
            said = self._speech.say(line)
        except ProductFailed:
            self._press("stop-listening.sh")
            raise
        self._press("stop-listening.sh")
        return said

    def _press(self, script: str) -> None:
        """Run a ``script`` that presses the product's talk key or lets it go, as its user would."""
        began = time.monotonic()
        try:
            self._run(script, {}, timeout=LISTEN_S)
        finally:
            self.pressed_for_them.append((began, time.monotonic() + SEEN_LATE_S))

    def _run(
        self, name: str, values: dict[str, str], *, log: str = "run.log", timeout: float
    ) -> None:
        self._logs.mkdir(parents=True, exist_ok=True)
        with (self._logs / log).open("ab") as file:
            before = file.tell()
            try:
                code = self._product.run_script(
                    self._guest, name, self._values | values, log=file, timeout=timeout
                )
            except subprocess.TimeoutExpired:
                raise ProductFailed(f"{name} did not end within {timeout:.0f} s") from None
        if code == NOTHING_SAID and name == "run.sh":
            printed = (self._logs / log).read_bytes()[before:].decode(errors="replace").split("\n")
            why = next(
                (line.strip() for line in reversed(printed) if line.strip()), "it does not say why"
            )
            raise EpisodeBroken(f"{self._product.card.name}'s {name} could not do its part: {why}")
        if code:
            raise ProductFailed(f"{name} ended with {code}; see agent/{log}")


class Person(Player):
    """A person at the Mac, who needs no account and no script, and whom no limit stops."""

    midway = True

    def __init__(self, name: str | None):
        self.card = human_card(name)

    def get_ready(self, guest: Guest) -> None:
        self._page = Page(guest)
        self.gives_up = self._page.gives_up

    def ready_for(
        self, task: Task, guest: Guest, conversation: Conversation
    ) -> AbstractContextManager[None]:
        return self._page.open(conversation)

    def hear(self, line: Line, left_s: float) -> None:
        """The page reads the sentences from the conversation."""

    def recorded(self) -> dict:
        return {"played_by": "human"}
