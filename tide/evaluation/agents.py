"""Who plays: what ``--agent`` names. It is one that comes with tide, by its name, or somebody's own, by its folder
or the file in that. Which kind it is stands there, and whoever runs it need not say:

    product.yaml   an application that lives in the task's machine, with eyes and hands of its own; the scripts
                   beside it install and start it (direct/product.py)
    agent.yaml     a program that connects to tide from outside, over HTTP or MCP, which are two doors of one
                   address: its card (interface/agent_card.py) and, as ``command``, what starts it for an episode

        name: my-agent
        version: 1.2.0
        models: [{model: anthropic/claude-opus-5.5}]
        command: python {folder}/my_agent.py {address} {token} --model {model}

``{folder}`` is that of the file, ``{model}`` the model that plays and ``{effort}`` its reasoning_effort, empty when
none is said: they are filled in here. The runner fills in
the episode's own: ``{address}``, ``{token}``, ``{run_dir}``, ``{agent_dir}`` and ``{card}``. ``command`` can be left
out for one that is started by hand (``tide serve``).
"""

from __future__ import annotations

import hashlib
import os
import shlex
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from tide.direct.product import PRODUCTS, Product
from tide.interface.agent_card import AgentCard, AgentModel

PROGRAM = "agent.yaml"


@dataclass(frozen=True)
class Program:
    """One that connects from outside."""

    card: AgentCard
    command: str | None  # with {folder}, {model} and {effort} filled in
    as_written: str | None = None  # the command as its file has it

    def written_card(self) -> Path:
        """The file of its card, for the job's configuration to name: a resume reads the same one, whatever
        became of the agent's own file. It has the command as it was written, for a package."""
        said = self.card.model_dump(mode="json")
        if self.as_written is not None:
            said["command"] = self.as_written
        text = yaml.safe_dump(said, sort_keys=False)
        digest = hashlib.sha256(text.encode()).hexdigest()[:12]
        file = Path.cwd() / "temp/agent-cards" / f"{self.card.name}-{digest}.yaml"
        file.parent.mkdir(parents=True, exist_ok=True)
        pending = file.with_name(f"{file.name}.{os.getpid()}")
        pending.write_text(text)
        pending.replace(file)  # at once: another run may be reading it
        return file


@dataclass(frozen=True)
class Application:
    """One that lives in the machine."""

    folder: Path

    @property
    def name(self) -> str:
        return self.folder.name


def find_agent(
    given: str, model: str | None = None, effort: str | None = None
) -> Program | Application:
    """The agent that ``given`` names: a path first, and then the name of one that comes with tide. Another
    ``model`` or ``effort`` plays with a program; an application is given its model when it starts. ValueError, for whoever typed
    it, when there is none or it says too little."""
    path = Path(given).expanduser()
    if path.is_file():
        return _program(path, model, effort)
    for folder in (path, PRODUCTS / given):
        found = [name for name in (PROGRAM, Product.card_file) if (folder / name).is_file()]
        if len(found) == 2:
            raise ValueError(f"{folder} has {' and '.join(found)}: an agent is one or the other")
        if found:
            return (
                _program(folder / PROGRAM, model, effort)
                if found == [PROGRAM]
                else Application(folder.resolve())
            )
    if path.is_dir():
        raise ValueError(
            f"{given} is no agent: its folder has neither {PROGRAM} nor {Product.card_file}"
        )
    names = ", ".join(one.name for one in those_here())
    raise ValueError(
        f"No agent is called {given}. Here are {names} (tide list says more). One of your own is its folder, "
        f"with an {PROGRAM}"
    )


def _program(file: Path, model: str | None, effort: str | None) -> Program:
    try:
        said: Any = yaml.safe_load(file.read_text(encoding="utf-8"))
        if not isinstance(said, dict):
            raise ValueError("it is no list of names and values")
        command = said.pop("command", None)
        if command is not None and not isinstance(command, str):
            raise ValueError("command is no line of text")
        for name, asked in (("model", model), ("effort", effort)):
            if asked is not None and command is not None and f"{{{name}}}" not in command:
                raise ValueError(
                    f"its command has no {{{name}}}, so that another {name} cannot be given it"
                )
        card = AgentCard.model_validate({"observation": "screenshot"} | said)
        if model is not None or effort is not None:
            card = _with(card, model, effort)
    except (OSError, yaml.YAMLError, ValueError) as error:
        raise ValueError(f"{file}: {error}") from None
    as_written = command
    if command is not None:
        plays = card.main_model
        if "{model}" in command and plays is None:
            raise ValueError(f"{file}: its command asks for {{model}}, and models names none")
        command = command.replace("{folder}", shlex.quote(str(file.resolve().parent)))
        command = command.replace("{model}", shlex.quote(plays.model) if plays else "")
        command = command.replace(
            "{effort}", shlex.quote(plays.reasoning_effort or "") if plays else ""
        )
    return Program(card, command, as_written)


def _with(card: AgentCard, model: str | None, effort: str | None) -> AgentCard:
    """``card`` with another ``model`` or ``effort`` in the place of the one that plays, alone: the others it names
    were for that one."""
    plays = card.main_model
    if plays is None and model is None:
        raise ValueError("models names none, whose effort could be another")
    one = plays or AgentModel(model=model)
    asked = {
        "model": model,
        "reasoning_effort": effort,
        "revision": None if model else one.revision,
    }
    kept = {name: value for name, value in asked.items() if value is not None or name == "revision"}
    return card.model_copy(update={"models": (one.model_copy(update=kept),)})


def those_here() -> list[Application]:
    """The agents that come with tide."""
    return [Application(file.parent) for file in sorted(PRODUCTS.glob(f"*/{Product.card_file}"))]
