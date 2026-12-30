"""The model accounts products run on, one configuration file for all of them: accounts.yaml in the
folder tide is run in, or --accounts FILE. accounts.example.yaml shows one. It names where the keys
are and holds none; Git ignores it. Without that file a key in OPENROUTER_API_KEY is enough.

Beside them it can have the settings of the simulated user (tasks/user.py).

An account is put into the guest when an episode starts and goes with it; no image holds one. Each kind has
``check``, which says before anything starts why it cannot be used, ``give``, which hands it to a guest
for as long as the context is open and yields the variables that a product's scripts get of it
(product.py), and ``secrets``.
"""

from __future__ import annotations

import base64
import json
import os
import shlex
import subprocess
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager, nullcontext
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any, ClassVar, Literal
from urllib.parse import urlsplit

import requests
import yaml
from dotenv import dotenv_values
from pydantic import BaseModel, ConfigDict, Field, model_validator

if TYPE_CHECKING:
    from tide.direct.guest import Guest

FILE = Path("accounts.yaml")
# The names of this computer in an address. The last is what a server prints that listens to all, as vLLM does.
_HERE = ("localhost", "127.0.0.1", "::1", "0.0.0.0")


class AccountError(RuntimeError):
    """The account cannot be used now; the message says why and what to do."""


class CodexPlan(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    base_url: ClassVar[str] = "https://chatgpt.com/backend-api/codex"  # where its models answer
    type: Literal["codex"]
    home: Path = Path("~/.codex")
    stop_at_percent: float = Field(default=90, gt=0, le=100)

    def check(self) -> None:
        """Refuse a sign-in that would run out in the episode, and a plan that is used up: Codex
        would go on from paid credits, without a word, where the account has any."""
        if self._seconds_left() < 3600:
            raise AccountError(
                f"The sign-in in {self.home} is about to expire; run codex with it once"
            )
        limits = self._limits()
        windows = [window for name in ("primary", "secondary") if (window := limits.get(name))]
        if not windows:
            raise self._unknown_use("it names no limit")
        used = max(window["usedPercent"] for window in windows)
        if used >= self.stop_at_percent:
            raise AccountError(
                f"{used:g}% of the Codex plan in {self.home} is used; the limit is {self.stop_at_percent:g}%"
            )

    @contextmanager
    def give(self, guest: Guest) -> Iterator[dict[str, str]]:
        # Without the refresh token: a refresh in the guest would end the sign-in on this computer,
        # since each token refreshes once, and a product under test should not hold a lasting one. Nor
        # does it get the API key that Codex may have made at the sign-in, which does not expire.
        auth = json.loads(self._auth_file.read_text())
        auth["OPENAI_API_KEY"] = None
        auth["tokens"]["refresh_token"] = ""
        auth["last_refresh"] = datetime.now(UTC).isoformat().replace("+00:00", "Z")
        guest.run(
            "umask 077; mkdir -p ~/.codex; cat >~/.codex/auth.json", stdin=json.dumps(auth).encode()
        )
        yield {}

    def secrets(self) -> dict[str, str]:
        """What no file of a trial may show, by names that say so."""
        tokens = json.loads(self._auth_file.read_text())["tokens"]
        return {f"CODEX_{k}".upper(): v for k, v in tokens.items() if k.endswith("_token")}

    @property
    def _auth_file(self) -> Path:
        return self.home.expanduser() / "auth.json"

    def _seconds_left(self) -> float:
        try:
            token = json.loads(self._auth_file.read_text())["tokens"]["access_token"]
        except (OSError, ValueError, KeyError, TypeError):
            raise AccountError(
                f"No ChatGPT sign-in in {self.home}; run codex login with it"
            ) from None
        try:
            body = token.split(".")[1]
            claims = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
            return claims["exp"] - time.time()
        except (IndexError, ValueError, KeyError, TypeError):
            raise AccountError(
                f"The sign-in in {self.home} is none that tide can read; run codex login with it"
            ) from None

    def _limits(self) -> dict:
        """The plan's use as Codex reports it."""
        requests = [
            {"id": 1, "method": "initialize", "params": {"clientInfo": {"name": "tide", "version": "1"}}},
            {"method": "initialized"},
            {"id": 2, "method": "account/rateLimits/read", "params": {}},
        ]  # fmt: skip
        try:
            server = subprocess.Popen(
                ["codex", "app-server"],
                env={**os.environ, "CODEX_HOME": str(self.home.expanduser())},
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
            )
        except FileNotFoundError:
            raise self._unknown_use("there is no command codex here") from None
        with server:
            too_long = threading.Timer(30, server.kill)
            too_long.start()
            try:
                server.stdin.write("".join(json.dumps(r) + "\n" for r in requests))
                server.stdin.flush()
                for line in server.stdout:
                    try:
                        reply = json.loads(line)
                    except ValueError:  # a warning that it prints
                        continue
                    if not isinstance(reply, dict):
                        continue
                    if reply.get("id") == 2 and "result" in reply:
                        return reply["result"].get("rateLimits") or {}
                    if "error" in reply:
                        break
            finally:
                too_long.cancel()
                server.terminate()
        raise self._unknown_use("it gave no answer")

    def _unknown_use(self, why: str) -> AccountError:
        return AccountError(
            f"Codex does not say how much of the plan in {self.home} is used: {why}"
        )


class _Keyed(BaseModel):
    """An account that a key opens: in the variable ``api_key_name``, or in a file that sets it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    api_key_name: str | None = None
    env_file: Path | None = None

    def _check_key(self) -> None:
        if not self._key():
            where = self.env_file or "the environment"
            raise AccountError(f"{self.api_key_name} is not set in {where}")

    def _key(self) -> str | None:
        if self.env_file is None:
            return os.environ.get(self.api_key_name)
        try:
            with self.env_file.expanduser().open(encoding="utf-8") as lines:
                return dotenv_values(stream=lines).get(self.api_key_name)
        except OSError as error:
            raise AccountError(f"{self.env_file}: {error.strerror}") from None


class OpenRouter(_Keyed):
    base_url: ClassVar[str] = "https://openrouter.ai/api/v1"
    type: Literal["openrouter"]
    api_key_name: str = "OPENROUTER_API_KEY"

    def check(self) -> None:
        self._check_key()

    @contextmanager
    def give(self, guest: Guest) -> Iterator[dict[str, str]]:
        yield self.secrets()

    def secrets(self) -> dict[str, str]:
        return {"OPENROUTER_API_KEY": self._key()}


class OwnServer(_Keyed):
    """A server of the user's that answers as OpenAI's chat completions: vLLM, SGLang, Ollama or any service
    that speaks so. Without ``api_key_name`` it is asked without a key."""

    type: Literal["openai"]
    base_url: str  # with the /v1 at its end, where the server has one

    def check(self) -> None:
        if not self.base_url.startswith(("http://", "https://")):
            raise AccountError(
                f"The address {self.base_url} begins with neither http:// nor https://"
            )
        if self.api_key_name:
            self._check_key()
        key = {"Authorization": f"Bearer {self._key()}"} if self.api_key_name else {}
        try:
            # The list of its models, which costs nothing. One that has none answers all the same.
            answer = requests.get(_models(self.base_url), headers=key, timeout=10)
        except requests.RequestException as error:
            raise AccountError(
                f"No server answers at {self.base_url} ({type(error).__name__})"
            ) from None
        if answer.status_code == 401:
            raise AccountError(
                f"The server at {self.base_url} refuses the key in {self.api_key_name}"
                if self.api_key_name
                else f"The server at {self.base_url} wants a key; name the variable that holds it as api_key_name"
            )

    @contextmanager
    def give(self, guest: Guest) -> Iterator[dict[str, str]]:
        """The key, and the server's address as the guest reaches it: this computer is another one there."""
        url = urlsplit(self.base_url)
        here = url.hostname in _HERE
        port = url.port or (443 if url.scheme == "https" else 80)
        with guest.lent(port) if here else nullcontext((self.base_url, None)) as (address, _):
            if here:
                address = url._replace(netloc=urlsplit(address).netloc).geturl()
            # Whether it gets there shows only in the guest. Otherwise the product would be blamed for it.
            ask = f"curl -sS -o /dev/null -m 20 {shlex.quote(_models(address))}"
            if guest.run(ask, check=False).returncode:
                raise AccountError(
                    f"The machine under test does not reach {self.base_url}. Tide's Linux sandbox and a machine with "
                    "Windows reach no private address but localhost, unless --shared-network gives the sandbox this "
                    "computer's network"
                )
            yield {"TIDE_MODEL_URL": address, **self.secrets()}

    def secrets(self) -> dict[str, str]:
        return {"OPENAI_API_KEY": self._key()} if self.api_key_name else {}


def _models(url: str) -> str:
    return f"{url.rstrip('/')}/models"


Account = Annotated[CodexPlan | OpenRouter | OwnServer, Field(discriminator="type")]


class Accounts(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    default: str
    accounts: dict[str, Account]
    simulated_user: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _default_is_there(self):
        if self.default not in self.accounts:
            raise ValueError(f"default names {self.default!r}, which accounts lacks")
        return self


def load_account(path: Path | str | None, name: str | None) -> tuple[str, Account]:
    """The account ``name`` of the file, or its default, with its name."""
    config = _read(path)
    name = name or config.default
    if name not in config.accounts:
        raise AccountError(f"{path or FILE} has no account {name!r}: {', '.join(config.accounts)}")
    return name, config.accounts[name]


def user_settings(path: Path | str | None, name: str | None) -> dict[str, Any]:
    """What the file says of the simulated user. When it names no model for them, theirs is on OpenRouter:
    with the account ``name``, on which the product runs, if that is one there, or else the first that is."""
    config = _read(path)
    accounts = [config.accounts.get(name or config.default), *config.accounts.values()]
    router = next((account for account in accounts if isinstance(account, OpenRouter)), None)
    if router is None or "model" in config.simulated_user:
        return config.simulated_user
    return {
        "api_key_name": router.api_key_name,
        "env_file": router.env_file,
        **config.simulated_user,
    }


def _read(path: Path | str | None) -> Accounts:
    file = Path(path or FILE).expanduser()
    try:
        return Accounts.model_validate(yaml.safe_load(file.read_text()))
    except FileNotFoundError:
        key = OpenRouter(type="openrouter")
        if path is None and key.secrets()[key.api_key_name]:
            return Accounts(default=key.type, accounts={key.type: key})
        raise AccountError(
            f"No accounts file {file}; accounts.example.yaml shows one"
            + (
                f". A key of OpenRouter's in {key.api_key_name} does without it"
                if path is None
                else ""
            )
        ) from None
    except OSError as error:
        raise AccountError(f"{file}: {error.strerror}") from None
    except (yaml.YAMLError, ValueError) as error:
        raise AccountError(f"{file}: {error}") from None


def hidden(account: Account) -> dict[str, str]:
    """Of what the ``account`` holds, what is taken out of all that is kept. Not a word such as x, which a server of
    one's own is given in place of a key: every x would go from the results."""
    return {name: value for name, value in account.secrets().items() if value and len(value) >= 8}


def variables(values: dict[str, str]) -> bytes:
    """A shell file that exports ``values``. It goes to the guest over a pipe: a command line, with a
    key in it, could be read by anyone on either computer."""
    return "".join(f"export {k}={shlex.quote(v)}\n" for k, v in values.items()).encode()
