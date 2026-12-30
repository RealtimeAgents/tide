"""An agent product to be tested: a folder with its card and the scripts that set it up.

    product.yaml   what it is, the applications that need permissions, its models per account type
    install.sh     once, while its image is made: put it on the machine
    start.sh       every episode, before the task is there: sign it in, set it up and start it
    run.sh         every time the user says something: hand it the sentence, return when it is done. It ends
                   with 75 when that says nothing of the product: the sentence did not get into its
                   window, or the machine stood still. The last line it prints says what happened
    usage.sh       optional, once the episode is over: print what its model calls used, a line of JSON for
                   each (evaluation/records/model_calls.py), from the product's own log

With ``tide run --speech`` the sentences are said aloud into the guest's microphone, for a product
whose card says ``speech: true``. run.sh is not used then. A product that hears only while a key is
held or between two presses has two more:

    listen.sh          before every sentence, which is said once a program has the microphone open
    stop-listening.sh  when it has been said

Whoever adds a product writes these, in whatever the scripts care to call. They run in the guest as
its user, in the product's folder, with

    TIDE_ACCOUNT      the account's type: codex, openrouter, or openai for a server of the user's own
    TIDE_MODEL        the model to use, named as that account names it
    TIDE_INPUT        text or speech, how the sentences come: with speech, start.sh has it listen
    TIDE_LANGUAGE     what the user speaks, such as en or zh, for a recogniser that has to be told;
                      empty when the task does not say it
    TIDE_INSTRUCTION  the sentence (run.sh)
    TIDE_DURATION_S   the seconds the episode can still take (run.sh)
    TIDE_PYTHON       a Python 3.12
    TIDE_USER         with ``asks: true`` in the card: the command that has the user confirm what the
                      product asks (asking.py)
    TIDE_MODEL_URL    with an openai account: where its server answers, as this machine reaches it, such as
                      http://localhost:8000/v1. With the account's type under ``proxied`` in the card:
                      the address that stands for its models' (model_proxy.py). What goes there tide
                      counts by itself, which goes before what usage.sh says: some products count wrong

A Codex account is signed in at ~/.codex, with the Codex CLI at ~/.local/bin/codex, whose calls tide
counts by itself (codex_usage.py); an OpenRouter one is OPENROUTER_API_KEY; the key of an openai one is
OPENAI_API_KEY, which is not there when the server wants none. What a script leaves in /logs/agent is
kept with the trial. ``--agent`` takes the folder's path, or the name of one that comes
with tide (products/).

For tide's Linux sandbox the folder has a folder ``linux/`` with what differs there, and for Windows one called
``windows/``:

    linux/install.sh   always: it puts the product on the sandbox's image, as root
    linux/...          any other file to stand in place of the one beside ``linux/``

The scripts find on Linux what they find on a Mac, but for the Codex CLI, which install.sh brings if the
product needs it, and TIDE_PYTHON, which is a 3.10. On Windows they find all of it, and run in the bash of
Git for Windows. The card's applications and permissions are macOS's, and so are speech and hand.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Literal

from pydantic import Field

from tide.direct.software import Software, SoftwareCard, SoftwareElsewhere, find_folder
from tide.interface.agent_card import AgentCard
from tide.sandbox.places import ELSEWHERE

if TYPE_CHECKING:
    from tide.direct.guest import Guest

PRODUCTS = Path(__file__).parent / "products"
START_S = 300  # the longest start.sh may take
NOTHING_SAID = 75  # what run.sh ends with when the episode says nothing of the product
LISTEN_S = 15  # the longest listen.sh and stop-listening.sh may each take
USAGE_S = 60  # the longest usage.sh may take

AccountType = Literal["codex", "openrouter", "openai"]  # accounts.py


class ProductFailed(RuntimeError):
    """The product did not do its part: a script of it failed or took too long, or it did not listen.
    This alone is the product's result. Whatever else goes wrong breaks the episode."""


class ProductCard(SoftwareCard):  # its name also names its image
    # The model it runs with, for each account type it can use. Empty for openai: which models a server of
    # the user's own has nobody knows here, so --model has to name one.
    models: dict[AccountType, str | None]
    # Whether it takes another sentence while it works on the last. One that does not gets it when
    # it has finished; the user's clock runs on.
    midway: bool = False
    # Whether it can be spoken to. The recogniser must run in the guest and cost nothing; a model it
    # needs comes with install.sh.
    speech: bool = False
    # Whether its scripts have the user confirm what it asks, with TIDE_USER. One that never asks says so
    # too: then it is known that it did not.
    asks: bool = False
    # Whether its scripts need the machine's own mouse and keyboard, with TIDE_HAND. On a Mac alone.
    hand: bool = False
    # The account types with which its scripts have it send its calls to TIDE_MODEL_URL.
    proxied: tuple[AccountType, ...] = ()
    settings: dict = Field(default_factory=dict)  # whatever else changes how it works


class Product(Software):
    card_type = ProductCard
    card_file = "product.yaml"
    installed_from = "install.sh"  # every episode gets the other files anew

    def place(self, guest: Guest) -> str:
        return guest.product_folder

    def model(self, account_type: str, chosen: str | None) -> str:
        if account_type not in self.card.models:
            raise ValueError(
                f"{self.card.name} takes no {account_type} account: {', '.join(self.card.models)}"
            )
        if not (model := chosen or self.card.models[account_type]):
            raise ValueError(
                f"Name the model with --model: an {account_type} account has no default"
            )
        return model

    def agent_card(self, account_type: str, model: str) -> AgentCard:
        card = self.card
        return AgentCard.model_validate(
            {
                "name": card.name,
                "version": card.version,
                "source": card.source,
                "models": [{"model": model}],
                "observation": "screenshot",
                "settings": {**card.settings, "account": account_type},
            }
        )


class ProductElsewhere(SoftwareElsewhere, Product):
    """A product on one of ELSEWHERE."""

    def __init__(self, folder: Path, system: str):
        self.installed_from = f"{system}/{Product.installed_from}"
        super().__init__(folder, system)


def load_product(name: str, system: str = "macos") -> Product:
    """The product ``name``, its folder or one that comes with tide, for a machine of ``system``: macos, linux or
    windows."""
    folder = find_folder(name, Product.card_file, PRODUCTS, "product")
    if system == "macos":
        return Product(folder)
    there = f"{folder.name} cannot be tested {ELSEWHERE[system]}"
    if not (installs := folder / system / Product.installed_from).is_file():
        raise ValueError(f"{there}: it has no {installs}")
    product = ProductElsewhere(folder, system)
    if product.card.hand:
        raise ValueError(f"{there}: hand works on a Mac alone")
    return product
