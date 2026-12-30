"""What every protocol message shares: the version, the message bases, absent fields, the
environment's errors and the end of an episode.

The version is major.minor.patch, and an agent plays in an environment of the same major.minor.

- A message to the agent may gain an optional field at any time, without a new version: an agent
  ignores the fields it does not know (WireModel). So may a ``reason``, which is an open text: an
  agent treats one it does not know as the status or cause it stands with.
- A request that may carry a new optional field raises the patch. An environment refuses a field it
  does not know (Request), so an agent sends such a field only where the sheet's version has it.
- Anything else raises the minor: a field taken away, renamed, made required or given another
  meaning, or a new value of a listed set, such as a status, a cause, a kind or an action type. An
  agent of another minor cannot play, and is told so before the clock starts.
"""

import hashlib
import json
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict
from pydantic.json_schema import SkipJsonSchema

# The environment and the agent each hold this version. The agent sends it with every request and
# the task sheet carries it, so two that cannot play together part before the clock starts.
PROTOCOL_VERSION = "0.1.0"
# The versions this one plays with: the same major.minor, whatever the patch.
COMPATIBLE_VERSIONS = rf"^{re.escape(PROTOCOL_VERSION.rpartition('.')[0])}\.\d+$"

# A field the backend does not have is left out of the message, never sent as null or a stand-in
# value. Python holds it as None; the JSON Schema lists the field as optional, not as nullable.
Absent = SkipJsonSchema[None]


class WireModel(BaseModel):
    """A protocol message, immutable. A field it does not know is left out: the messages to the agent
    gain fields. Bytes travel as base64url."""

    model_config = ConfigDict(
        extra="ignore", frozen=True, ser_json_bytes="base64", val_json_bytes="base64"
    )

    def to_wire(self) -> dict:
        """The message as JSON-ready data, absent fields left out."""
        return self.model_dump(mode="json", exclude_none=True)

    def fingerprint(self) -> str:
        """The SHA-256 of the message's content as sorted JSON. Each side writes it into its own
        log of the episode's requests, so that the two logs join request by request."""
        text = json.dumps(self.to_wire(), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(text.encode()).hexdigest()


class Request(WireModel):
    """What an agent asks of the environment: closed, so that a field the environment does not know
    is an error and not a wish passed over."""

    model_config = ConfigDict(extra="forbid")


# The environment's side of a failure. The agent's side travels on its own axis, a submission's
# ``status``; the two are not folded into one failure flag.
ErrorKind = Literal[
    # The environment failed; the episode is invalid.
    "environment_fault",
    # The request breaks the protocol (malformed, a frame or a cursor nobody gave, an action id resent
    # with other content); nothing happened.
    "request_invalid",
]


class ProtocolError(WireModel):
    kind: ErrorKind
    reason: str  # a stable code
    detail: str | Absent = None


EndCause = Literal[
    "task",  # the task itself: done, lost, or its own time was up
    "limit",  # one of the sheet's limits; ``reason`` says which
    "invalid_run",  # something failed, and the episode does not count; ``reason`` says what
]


class EpisodeEnded(WireModel):
    """The episode is over. Pushed to the agent when it ends, and the answer to every later look and
    new submission; a resent action id still gets its stored result."""

    kind: Literal["ended"] = "ended"
    cause: EndCause
    # Of a limit: time_limit, tick_limit (the world's time), action_limit or cost_limit. The task's own
    # end has none, since that could tell the score.
    reason: str | Absent = None
