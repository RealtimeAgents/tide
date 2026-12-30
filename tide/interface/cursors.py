"""The cursors of one episode's looks: how far an agent has got (protocol/look.py). Every frame a look
answers has one of its own, also a frame it answered before, and the agent's next look names the last
it has."""

from __future__ import annotations

from tide.interface.server import RequestInvalid


class Cursors[T]:
    """Each cursor finds its place, from 1 in the order they were given, and what the access layer
    kept with it. Not thread-safe: the access layer calls it under its lock."""

    def __init__(self) -> None:
        self._answers: dict[str, tuple[int, T]] = {}

    @property
    def given(self) -> int:
        """How many there are: the place of the last."""
        return len(self._answers)

    def give(self, answer: T) -> str:
        place = self.given + 1
        cursor = str(place)
        self._answers[cursor] = place, answer
        return cursor

    def find(self, cursor: str) -> tuple[int, T]:
        if cursor not in self._answers:
            raise RequestInvalid(
                "unknown_cursor",
                f"no look answered with cursor {cursor!r}; name that of the last answer you have, or "
                "none for the newest frame",
            )
        return self._answers[cursor]
