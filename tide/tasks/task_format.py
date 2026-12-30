"""The [metadata.tide] table of a task's task.toml that names an adapter: what tide reads of a task
package. The sentences to say, which such a table can have as well, are read by folder.py.

A task package is a Harbor task directory. tide's fields sit under [metadata], because Harbor
keeps that table whole when it reads and writes a task.toml and drops top-level tables it does
not know. The other [metadata] fields belong to the task's adapter, which checks them itself.

``python -m tide.tasks.task_format`` prints the JSON Schema.
"""

from __future__ import annotations

import json
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    Strict,
    StrictBool,
    StrictFloat,
    StrictInt,
    StrictStr,
    StringConstraints,
    model_validator,
)

from tide.protocol.sheet import ObservationLevel

TASK_CONFIG = "task.toml"

# The values of the task sheet's category (protocol/sheet.py TaskSheet), which the agent reads.
TaskCategory = Literal["browser_game", "realtime", "desktop"]

NonEmpty = Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1)]
NonEmptyList = Annotated[list[NonEmpty], Field(min_length=1)]
# One that a user speaks, such as "en".
Language = Annotated[str, Field(pattern=r"^[a-z]{2}$")]
# An int is taken as a float; a bool or a numeric string is refused.
Number = Annotated[float, Strict()]
# A dotted path the probe follows from an object, so that a rule names page values without code.
ObjectPath = Annotated[
    str,
    StringConstraints(
        strict=True, pattern=r"^[A-Za-z_$][A-Za-z0-9_$]*(?:\.[A-Za-z_$][A-Za-z0-9_$]*)*$"
    ),
]

CanvasCoverage = Literal["complete", "continuous_coordinate_space", "not_applicable", "unsupported"]

_RULE = ConfigDict(extra="forbid", frozen=True, use_attribute_docstrings=True)


class ElementRule(BaseModel):
    """[[metadata.tide.interactables.elements]]: DOM elements the probe lists, and how it names
    and labels them."""

    model_config = _RULE

    selector: NonEmpty
    """CSS selector of the elements; it can add elements the generic scan would skip."""
    id_attribute: NonEmpty | None = None
    """The attribute holding an element's id, in place of data-tool-id."""
    entity_attribute: NonEmpty | None = None
    """The attribute holding an element's entity, in place of data-entity-id."""
    label_attribute: NonEmpty | None = None
    """The attribute holding an element's label."""
    id_template: NonEmpty | None = None
    """An element's id, each {attribute} replaced by that attribute's value."""
    label_template: NonEmpty | None = None
    """An element's label, each {attribute} replaced by that attribute's value."""
    label: NonEmpty | None = None
    """The label of every element the rule matches."""
    role: NonEmpty | None = None
    """The role reported in place of an element's own."""
    actions: list[Annotated[str, StringConstraints(strict=True, min_length=1)]] | None = None
    """The actions offered on an element, in place of those its role implies."""


class CanvasGrid(BaseModel):
    """A canvas's targets on a grid: one per column and row."""

    model_config = _RULE

    column_labels: NonEmptyList
    """The columns' labels, left to right."""
    row_labels: NonEmptyList
    """The rows' labels, top to bottom."""
    inset_x: Annotated[Number, Field(ge=0, lt=0.5)] = 0.0
    """The fraction of the canvas's width from each side to the outermost column's centre."""
    inset_y: Annotated[Number, Field(ge=0, lt=0.5)] = 0.0
    """The fraction of the canvas's height from each side to the outermost row's centre."""


class CanvasTargets(BaseModel):
    """A canvas's targets read from a list in the page's JavaScript."""

    model_config = _RULE

    root_path: ObjectPath
    """The list of targets, from window."""
    x_path: ObjectPath
    """A target's x in logical_size units, from the target."""
    y_path: ObjectPath
    """A target's y in logical_size units, from the target."""
    offset_x_path: ObjectPath | None = None
    """An offset added to every x, from window."""
    offset_y_path: ObjectPath | None = None
    """An offset added to every y, from window."""
    radius_path: ObjectPath | None = None
    """A target's radius, from the target."""
    visible_path: ObjectPath | None = None
    """A target's visibility, from the target; a hidden target is left out."""
    enabled_path: ObjectPath | None = None
    """Whether a target is enabled, from the target."""
    id_path: ObjectPath | None = None
    """A target's id, from the target; its position in the list when absent."""
    logical_size: Annotated[list[Annotated[Number, Field(gt=0)]], Field(min_length=2, max_length=2)]
    """The width and height of the space x and y are in."""
    radius: Annotated[Number, Field(gt=0)] = 12.0
    """A target's radius in logical_size units, when radius_path gives none."""
    id_prefix: NonEmpty | None = None
    """The prefix of the targets' ids, in place of "target"."""
    label: NonEmpty | None = None
    """The label of every target."""


class CanvasRule(BaseModel):
    """[[metadata.tide.interactables.canvases]]: a canvas the probe lists, and the targets inside
    it."""

    model_config = _RULE

    selector: NonEmpty
    """CSS selector of the canvas."""
    label: NonEmpty | None = None
    """The canvas's label."""
    interaction: NonEmpty | None = None
    """How to act on the canvas, given with it."""
    actions: NonEmptyList | None = None
    """The actions offered on the canvas, in place of a click."""
    coverage: CanvasCoverage | None = None
    """How fully the targets inside the canvas are listed; a grid or targets imply complete."""
    grid: CanvasGrid | None = None
    targets: CanvasTargets | None = None

    @model_validator(mode="after")
    def _one_target_layout(self) -> CanvasRule:
        if self.grid is not None and self.targets is not None:
            raise ValueError("a canvas rule cannot define both grid and targets")
        if self.grid is not None or self.targets is not None:
            if self.coverage not in (None, "complete"):
                raise ValueError("canvas grid/targets require complete coverage")
            # The model is frozen; fill in the coverage the grid or targets imply.
            object.__setattr__(self, "coverage", "complete")
        return self


class BrowserGameConfig(BaseModel):
    """[metadata.tide.browser_game]: a game played in Chrome whose state the page reports as
    ``window.gameAPI.getState()``."""

    # Each field's docstring is its description in the exported schema.
    model_config = ConfigDict(extra="forbid", frozen=True, use_attribute_docstrings=True)

    score_field: NonEmpty
    """The score: a dotted path into getState()."""
    target: StrictInt | StrictFloat
    """The score that solves the task."""
    http_port: StrictInt
    """Base port of the game's page server; each lane adds its offset."""
    dbg_port: StrictInt
    """Base port of the debugger of the Chrome that shows the game; each lane adds its offset."""
    deferred_start: StrictBool = False
    """The page loads held, and the game starts at gameAPI.activate()."""
    url_suffix: StrictStr = ""
    """Appended to the page's URL, for a game that selects its mode or level from it."""


class Interactables(BaseModel):
    """[metadata.tide.interactables]: rules naming the page's interactable elements and canvases,
    which the scene capture hands to the page's probe (sandbox/observation/specs.py
    load_tool_spec)."""

    model_config = ConfigDict(extra="forbid", frozen=True, use_attribute_docstrings=True)

    elements: list[ElementRule] = []
    """Rules naming DOM elements: a selector, and how to name and label what it matches."""
    canvases: list[CanvasRule] = []
    """Rules for canvases: a selector, the actions, and a grid or a target table inside it."""
    canvas_default_coverage: CanvasCoverage | None = None
    """The coverage of a canvas whose rule sets none or that no rule names; when absent,
    not_applicable for a task that declares keys and unsupported otherwise."""


class ForAgents(BaseModel):
    """What [metadata.tide] says, also in a task folder (folder.py), for an agent that plays through
    tide. A person and a program that acts by itself are not told."""

    model_config = ConfigDict(extra="forbid", frozen=True, use_attribute_docstrings=True)

    keys: list[StrictStr] | None = None
    """The keys the task takes, in the task sheet and as keyboard actions: absent for any key,
    [] for the mouse alone."""
    key_down_up: StrictBool = False
    """Whether the task sheet offers key_down and key_up, which keep keys down across decisions
    until released, for a task played by holding a key as long as the agent chooses."""
    reload_starts_over: StrictBool = False
    """Whether loading the page anew would start the task from the beginning, as with a page that holds
    its own state: the keys that do it are refused then."""
    observations: Annotated[list[ObservationLevel], Field(min_length=1)] | None = None
    """The observation levels an agent may play the task at, its card's observation: absent for
    any. A task whose page structure would give away what it means the agent to read from the
    pixels allows screenshot alone."""
    interactables: Interactables | None = None


class TideTaskConfig(ForAgents):
    """[metadata.tide]: what tide reads of a task."""

    adapter: NonEmpty
    """The registered task adapter that runs the task."""
    category: TaskCategory
    """The task's category, as the task sheet gives it to the agent."""
    browser_game: BrowserGameConfig | None = None
    say: list | None = None
    """What the user says, for a task that is played by its folder as well; that and all below are
    read by folder.py (TaskCard)."""
    language: str | None = None
    """The language of that."""
    translations: dict | None = None
    """The same in other languages."""
    grade: str | None = None
    """The file of its grade, from the task's folder, for a task played by its folder."""
    off_clock_s: float | None = None
    """How much may pass off the clock, for a task played by its folder."""
    needs_sound: StrictBool = False
    """Whether nobody can do it without hearing the desktop, for a task played by its folder."""
    user: dict | None = None
    """The user it needs, for a task played by its folder."""
    systems: list[str] | None = None
    """The systems it is for, for a task played by its folder."""


if __name__ == "__main__":
    print(json.dumps(TideTaskConfig.model_json_schema(), indent=2))
