"""The wire messages by name, and their JSON Schema: the one definition the docs, an MCP wrapper and
tool lists are generated from."""

from typing import Annotated

from pydantic import Field, TypeAdapter
from pydantic.json_schema import GenerateJsonSchema

from tide.protocol.act import (
    ACTION_TYPES,
    ActReceipt,
    CancelRequest,
    CancelResult,
    Submission,
)
from tide.protocol.base import PROTOCOL_VERSION, EpisodeEnded, ProtocolError
from tide.protocol.look import LookRequest, LookResult, UserMessage
from tide.protocol.sheet import TaskSheet

# Pushed to the agent over its connection.
Notice = Annotated[EpisodeEnded | UserMessage, Field(discriminator="kind")]

# Parse a message with WIRE[name].validate_json(text), or validate_python on decoded JSON.
WIRE: dict[str, TypeAdapter] = {
    "TaskSheet": TypeAdapter(TaskSheet),
    "LookRequest": TypeAdapter(LookRequest),
    "LookResult": TypeAdapter(LookResult),
    "Submission": TypeAdapter(Submission),
    "ActReceipt": TypeAdapter(ActReceipt),
    "CancelRequest": TypeAdapter(CancelRequest),
    "CancelResult": TypeAdapter(CancelResult),
    "Notice": TypeAdapter(Notice),
    "ProtocolError": TypeAdapter(ProtocolError),
}


class _AbsentNotNull(GenerateJsonSchema):
    """Absent fields (base.py Absent) are left out of a message, so their schema names no null
    default."""

    def default_schema(self, schema):
        value = super().default_schema(schema)
        if value.get("default", ...) is None:
            del value["default"]
        return value


def json_schema() -> dict:
    """Every wire message's JSON Schema, by message name, with the version and the action
    vocabulary."""
    return {
        "protocol_version": PROTOCOL_VERSION,
        "action_types": list(ACTION_TYPES),
        "messages": {
            name: adapter.json_schema(schema_generator=_AbsentNotNull)
            for name, adapter in WIRE.items()
        },
    }
