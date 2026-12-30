"""An external agent's identity: the agent card whoever launches the run gives (``--agent``). The run records the
whole card; its id, a hash of all of it, tells runs of different agents, versions, models or settings apart;
its display name shows only the agent's name and version and its main model with its reasoning effort.

    name: my-agent                        # letters, digits, ".", "_" and "-"
    version: 1.2.0                        # the same, and "+"
    models:
      - model: anthropic/claude-opus-5.5   # the provider's model id
        reasoning_effort: high
        role: main                         # which model the display name shows, of several
    source: https://github.com/me/my-agent@4f2c1e0   # where its code is
    observation: som                      # the page structure each frame carries
    reports_output_tokens: true           # each act carries the decision's output tokens
    hears: true                           # its model takes sound
    tools: []                             # none beside the mouse and keyboard
    settings: {screenshots_kept: 8}         # anything else that changes how it plays

The card also states what the agent needs of the episode. ``observation`` is the level it plays
at (protocol/sheet.py ObservationLevel): the screenshot alone, the page structure
SoM marks are drawn from, or that with the control state choice models read.
``reports_output_tokens`` says that each act reports the decision's output tokens, which the token
clock with a finite budget per frame charges; an agent that does not report them leaves it false.
``hears`` says that its model takes sound: only then do its frames bring what the desktop played.
``tools`` names the tools the agent's model has beside the mouse and keyboard, a shell or file
edits for one: an episode is played through the desktop alone, so the trial refuses a card that
lists any (evaluation/launch.py). The agent states them itself: nothing checks it in its process.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field

from tide.protocol.sheet import ObservationLevel


class AgentModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    model: str = Field(min_length=1)
    revision: str | None = None
    reasoning_effort: str | None = None
    role: str | None = None


class AgentCard(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    # The two name the directory of the agent's results in a run's root (evaluation/launch.py
    # result_directory). A version often carries local build metadata after "+" (1.2.0+local).
    name: str = Field(pattern=r"^[A-Za-z0-9._-]+$")
    version: str = Field(pattern=r"^[A-Za-z0-9._+-]+$")
    models: tuple[AgentModel, ...] = ()
    source: str | None = None
    observation: ObservationLevel
    reports_output_tokens: bool = False
    # Written only by a card that says so: the id of any other stays what it was, and an agent that reads
    # its card back and knows no such field goes on.
    hears: bool = Field(default=False, exclude_if=lambda hears: not hears)
    tools: tuple[str, ...] = ()
    settings: dict = Field(default_factory=dict)

    @property
    def id(self) -> str:
        """A hash of the whole card: two runs share it only when every field is the same."""
        text = json.dumps(self.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
        return "sha256:" + hashlib.sha256(text.encode()).hexdigest()

    @property
    def main_model(self) -> AgentModel | None:
        """The model the agent runs with: the one with role main, else the first; None for a card
        that names no model."""
        return next((m for m in self.models if m.role == "main"), None) or next(
            iter(self.models), None
        )

    @property
    def display_name(self) -> str:
        """The name and version, and the main model with its reasoning effort."""
        shown = f"{self.name} {self.version}"
        main = self.main_model
        if main is not None:
            shown += f" · {main.model}"
            if main.reasoning_effort:
                shown += f" ({main.reasoning_effort})"
        return shown

    def recorded(self) -> dict:
        """What the run records of the agent: the card, its id and its display name."""
        return {
            "agent_card": self.model_dump(mode="json"),
            "agent_id": self.id,
            "agent_name": self.display_name,
        }


def human_card(player: str | None) -> AgentCard:
    """The card of a person who plays in an agent's place (tide human), by the name they gave."""
    settings = {} if player is None else {"player": player}
    return AgentCard(name="human", version="1", observation="screenshot", settings=settings)


def load_agent_card(path) -> AgentCard:
    """The card in the YAML file at ``path``, checked. An agent.yaml is one with a ``command`` beside it
    (evaluation/agents.py)."""
    card = yaml.safe_load(Path(path).read_text())
    if isinstance(card, dict):
        card.pop("command", None)
    return AgentCard.model_validate(card)
