"""The options of a run. Each is written here alone: its name, type, default, check and help.

A field of RunOptions is a run option everywhere: ``--NAME VALUE`` of ``tide run`` and
``tide serve`` and the ``tide:`` of a job's file take it, a run's records hold it, and runs are compared by it. What is
left to write for a new one is what it does, and its row in docs/reference.md.

The options cross every process and file as one value, ``record()``. ``read()`` takes it back to run
it. The record of a finished run is not read back but compared and shown as it was written, so a new
option's default must be what tide did before there was one.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    ValidationInfo,
    field_validator,
    model_validator,
)

from tide.entity.config import DEFAULT_TASK_SEED
from tide.tasks.task_format import Language

Positive = Annotated[float, Field(gt=0, allow_inf_nan=False)]
Count = Annotated[int, Field(gt=0)]


class RunOptions(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", validate_default=True)

    clock: Literal["wall", "token"] = Field(
        "wall", description="wall, or token: the world moves by the agent's output tokens."
    )
    tokens_per_frame: Count | Literal["unlimited"] | None = Field(
        None,
        description="Token clock: output tokens a frame lasts, or unlimited (its default), which "
        "pauses the world while the agent thinks.",
    )
    fps: Positive = Field(1.0, description="Environment frames a second.")
    # The loop observes at most one frame per environment tick: a higher rate would be stated to the
    # agent and never fed to it.
    model_input_fps: Positive | None = Field(
        None, description="Frames a second for the agent, at most --fps, its default."
    )
    interaction_mode: Literal["turn_based", "streaming"] = Field(
        "turn_based", description="turn_based, one decision at a time, or streaming."
    )
    duration_minutes: Positive = Field(5.0, description="Scored time limit in minutes.")
    seed: int = Field(DEFAULT_TASK_SEED, ge=0, le=0xFFFFFFFF, description="Task seed.")
    # Of a task given by its folder (tasks/folder.py); any other refuses it (tasks/suites.py source).
    language: Language | None = Field(
        None, description="Language the user speaks, such as en; without it, each task's own."
    )
    # A tempo of 1 is one too: tide then freezes the world and moves it on (sandbox/tempo.py).
    tempo: Positive | None = Field(
        None, description="World seconds per real second; without it the world runs by itself."
    )
    action_delay_s: Positive | None = Field(
        None, description="World seconds every action takes effect later."
    )
    actions_per_turn: Count | None = Field(
        None, description="The most actions one turn may have; without it, one."
    )
    frames_per_look: Annotated[int, Field(ge=2, le=10)] | None = Field(
        None, description="The most frames one look brings, 2 to 10; without it, one."
    )
    max_actions: Count | None = Field(None, description="End the episode after this many actions.")
    max_cost_usd: Positive | None = Field(
        None,
        description="End the episode once the agent reports it has spent this many US dollars.",
    )

    @field_validator("tokens_per_frame")
    @classmethod
    def _of_the_token_clock(cls, value, info: ValidationInfo):
        if info.data.get("clock") == "token":
            return "unlimited" if value is None else value
        if value is not None:
            raise ValueError("needs the token clock (clock=token)")
        return None

    @field_validator("actions_per_turn")
    @classmethod
    def _one_is_no_list(cls, value):
        return None if value == 1 else value

    @field_validator("model_input_fps")
    @classmethod
    def _of_the_environment(cls, value, info: ValidationInfo):
        return info.data.get("fps") if value is None else value

    @model_validator(mode="after")
    def _fit_together(self):
        if self.model_input_fps > self.fps:
            raise ValueError(
                f"The model-input frame rate ({self.model_input_fps:g} fps) exceeds the "
                f"environment frame rate ({self.fps:g} fps)"
            )
        if self.clock == "token":
            # It and the pause clock advance by decisions.
            if self.interaction_mode == "streaming":
                raise ValueError("Streaming requires a wall clock")
            if self.tempo is not None:
                raise ValueError(
                    "tempo sets the world's speed on the wall clock; on the token clock "
                    "tokens_per_frame does"
                )
            if self.action_delay_s is not None:
                raise ValueError(
                    "action_delay_s needs the wall clock: on the token clock an action lands where "
                    "its output tokens put it, and on the pause clock at the frame it was decided on"
                )
        if self.interaction_mode == "streaming":
            if self.actions_per_turn is not None:
                raise ValueError(
                    "actions_per_turn lets a turn-based decision list several actions; streaming "
                    "takes actions at any time already"
                )
            if self.frames_per_look is not None:
                raise ValueError(
                    "frames_per_look is for turn-based looks: streaming already sends the agent "
                    "frame after frame"
                )
        return self

    @property
    def token_budget(self) -> int | None:
        """The output tokens a frame lasts; None on the wall clock and for unlimited."""
        return self.tokens_per_frame if isinstance(self.tokens_per_frame, int) else None

    def record(self) -> dict:
        """Every option by name, as the run uses it; None where one is off."""
        return {name: getattr(self, name) for name in RunOptions.model_fields}

    @staticmethod
    def given(values: dict) -> RunOptions:
        """The options a person gave. The ValueError for wrong ones is one line for them to read."""
        try:
            return RunOptions(**values)
        except ValidationError as exc:
            wrong = (
                ": ".join([*map(str, error["loc"][:1]), error["msg"].removeprefix("Value error, ")])
                for error in exc.errors()
            )
            raise ValueError("; ".join(wrong)) from None

    @staticmethod
    def read(record: dict) -> RunOptions:
        """The options to run, from a record() of the same tide: another's may have other names."""
        if differ := record.keys() ^ RunOptions.model_fields.keys():
            raise ValueError(
                f"The run options are of another version of tide: {', '.join(sorted(differ))}"
            )
        return RunOptions.given(record)


def shown(record: dict) -> dict:
    """The options of ``record`` that are on, by name, as results print them."""
    return {name: value for name, value in record.items() if value is not None}
