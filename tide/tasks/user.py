"""The simulated user: who answers when the agent stops for a confirmation, "Send it? Yes / No", as nobody
sits there. What the agent asks in its chat, or that it gave up, is no confirmation and not theirs.

A kind of user is a class that says how they answer:

    class Careful(User):
        def answer(self, question):
            return "no" if "delete" in question.text.lower() else "yes"

``always-yes`` agrees to everything and needs nothing; ``model`` has a small model read the question
(user_model.py). ``informed`` knows things that the task does not say, and tells them when the agent asks: also a
model, and one that answers in words. ``fixed`` says the same to every question. With these two an agent that connects
can ask, by the action ``ask``. Whatever else there is to it is done here, the same for every kind: that they answer after ``waits_s``
seconds, as a person who reads it first, that the sentence's clock runs on meanwhile, and what the
evaluation keeps.

Settings are plain names and values. Whoever runs tide has theirs in the accounts file, under
``simulated_user``, and a task its own in task.toml, which go before those:

    [metadata.tide.user]
    kind = "always-yes"       # one of KINDS, or a class of your own as module:Class
    waits_s = 1

A kind with settings of its own has a class ``Settings`` with them.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, replace
from difflib import get_close_matches
from importlib import import_module
from queue import SimpleQueue
from typing import Any, NamedTuple

from pydantic import BaseModel, ConfigDict, Field


@dataclass(frozen=True)
class Question:
    text: str  # in the agent's own words, such as "Send “running late” in Slack?"
    said: tuple[str, ...] = ()  # what the user has said until then, the newest last
    # How long ago the agent asked, where whoever brings the question needed time to find out its words.
    ago_s: float = 0


@dataclass
class Confirmation:
    """A question, and what became of it. Times are seconds since the conversation began."""

    question: str
    asked_at_s: float
    answer: str | None = None  # yes or no, or in words; None when the conversation was over before
    answered_at_s: float | None = None


class Looked(NamedTuple):
    """What happened between a user and the agent since the last look."""

    asked: list[Confirmation]  # each is filled in when it is answered
    answered: list[Confirmation]
    late_s: float  # how long an answer was overdue


class User(ABC):
    # Whether they answer any question, in words, and not only yes or no to a confirmation.
    in_words = False
    # What keeps the way to them open, as a process does whose poll() is None while it runs; None when
    # there is no way that could break.
    way: Any = None

    class Settings(BaseModel):
        model_config = ConfigDict(extra="forbid", frozen=True)

        waits_s: float = Field(default=1, ge=0)

    def __init__(self, settings: Settings | None = None):
        self.settings = settings or self.Settings()
        self._asked: SimpleQueue[tuple[Question, Future[str]]] = SimpleQueue()
        self._waiting: list[tuple[Confirmation, Future[str], Future[str]]] = []
        self._looked_s = 0.0
        self._thinks = ThreadPoolExecutor(thread_name_prefix="user")

    def recorded(self) -> dict[str, Any]:
        """As the result has them; a comparison goes by it (evaluation/harbor/products.py)."""
        names = {place: name for name, place in KINDS.items()}
        place = f"{type(self).__module__}:{type(self).__name__}"
        return {"kind": names.get(place, place), **self.settings.model_dump()}

    @abstractmethod
    def answer(self, question: Question) -> str:
        """``yes`` or ``no``; with ``in_words`` whatever they say. It runs on a thread of its own; what it takes beyond ``waits_s`` is not held
        against the agent. Whatever it raises breaks the episode, which is run again."""

    def check(self) -> None:
        """Before anything starts: ValueError when they could not answer now, with what to do about it."""

    # ---- for whoever brings the agent's questions, on any thread -----------------------------------
    def asks(self, question: Question) -> Future[str]:
        """The agent asks this. The answer is there once they have given it, and cancelled when nobody
        will."""
        told: Future[str] = Future()
        self._asked.put((question, told))
        return told

    def leave(self) -> None:
        """Nobody looks any more: what still waits for an answer gets none."""
        while not self._asked.empty():
            self._asked.get()[1].cancel()
        for _, _, told in self._waiting:
            told.cancel()
        self._thinks.shutdown(wait=False, cancel_futures=True)

    # ---- for the conversation ----------------------------------------------------------------------
    def look(self, at_s: float, said: tuple[str, ...]) -> Looked:
        """Answer what has waited long enough. ``said`` is what the user has said so far."""
        new, answered, late_s = [], [], 0.0
        while not self._asked.empty():
            question, told = self._asked.get()
            asked = Confirmation(question.text, max(0.0, round(at_s - question.ago_s, 2)))
            self._waiting.append(
                (asked, self._thinks.submit(self.answer, replace(question, said=said)), told)
            )
            new.append(asked)
        for waiting in list(self._waiting):
            asked, thought, told = waiting
            due_s = asked.asked_at_s + self.settings.waits_s
            if at_s < due_s:
                continue
            since_s = due_s if any(asked is one for one in new) else max(due_s, self._looked_s)
            late_s = max(late_s, at_s - since_s)
            if not thought.done():
                continue
            asked.answer, asked.answered_at_s = thought.result(), at_s
            told.set_result(asked.answer)
            self._waiting.remove(waiting)
            answered.append(asked)
        self._looked_s = at_s
        return Looked(new, answered, late_s)


class AlwaysYes(User):
    """Agrees to everything, whatever it is and however it is put. It needs no model, and says the same
    in every run."""

    def answer(self, question: Question) -> str:
        return "yes"


class Fixed(User):
    """Says the same to every question."""

    in_words = True

    class Settings(User.Settings):
        response: str = Field(default="I don't know.", min_length=1)

    settings: Settings

    def answer(self, question: Question) -> str:
        return self.settings.response


KINDS = {
    "always-yes": "tide.tasks.user:AlwaysYes",
    "model": "tide.tasks.user_model:ModelUser",
    "informed": "tide.tasks.user_model:InformedUser",
    "fixed": "tide.tasks.user:Fixed",
}


def load_user(*layers: Mapping[str, Any]) -> User:
    """The user whom the settings in ``layers`` describe; a later layer goes before an earlier one.
    ValueError for a wrong one."""
    chosen = {name: value for layer in layers for name, value in layer.items()}
    kind = kind_of(chosen.pop("kind", "always-yes"))
    # What concerns another kind is no mistake: who runs a task may ask for another user than it does.
    if unknown := sorted(chosen.keys() - _names(kind)):
        near = get_close_matches(unknown[0], _names(kind), n=1)
        raise ValueError(
            f"A simulated user has no setting {unknown[0]!r}"
            + (f"; did you mean {near[0]!r}?" if near else f": {', '.join(sorted(_names(kind)))}")
        )
    own = kind.Settings.model_fields.keys()
    return kind(kind.Settings(**{name: chosen[name] for name in chosen.keys() & own}))


def kind_of(name: str) -> type[User]:
    if not isinstance(name, str):
        raise ValueError(f"The kind of a user is a name, and not {name!r}")
    module, colon, own = KINDS.get(name, name).partition(":")
    if not colon:
        raise ValueError(f"No kind of user {name!r}: {', '.join(KINDS)}, or your own module:Class")
    try:
        kind = getattr(import_module(module), own)
    except Exception as error:  # noqa: BLE001 - whatever is wrong with somebody's own module
        raise ValueError(f"The kind of user {name!r}: {type(error).__name__}: {error}") from None
    if not (isinstance(kind, type) and issubclass(kind, User)):
        raise ValueError(f"The kind of user {name!r} is no subclass of tide.tasks.user.User")
    return kind


def _names(kind: type[User]) -> set[str]:
    """What can be set for this kind, and for those that come with tide."""
    return {name for one in (*map(kind_of, KINDS), kind) for name in one.Settings.model_fields}
