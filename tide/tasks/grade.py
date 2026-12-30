"""How a task is judged: the class that its tests/grade.py makes a subclass of, and what that can ask.

    from tide.tasks import Grade

    class Lamp(Grade):
        def look(self):
            return self.server.ask("/lamp")

        def lit(self, lamp):          # the condition a sentence of task.toml names as its id
            return lamp["on"]

It runs on tide's computer. The agent's machine never holds what counts as done.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from tide.clock import SystemClock

if TYPE_CHECKING:
    from tide.tasks.conversation import Line, Said


_CLOCK = SystemClock()


@dataclass(frozen=True)
class Stage:
    """What a grade can ask, the same on every machine that tide plays tasks on.

    machine   run(line, stdin=, timeout=, check=) runs a shell line and returns its stdout and stderr,
              as bytes, and its returncode; read(path) returns a file's bytes; put(file, path) copies
              a file of this computer there. A path may begin with ~/, the user's home.
    desktop   visible_windows(), the front one first; closed_windows() and changed_files(), of those
              the task began with (desktop.py); of_product(pid, program), whether that process is the
              product's that is tested.
    chrome    pages(), the open tabs, each with its url and title; page_at(address), the one that has
              that page, or None; read(page, script), the value of a JavaScript expression in it
              (chrome.py).
    server    the task's own: ask(path, body=None) returns the JSON it answers; begun is what it
              answered to ``begin``, page the address of the page (serve.py). None without ``serve``.

    A rehearsal (conversation.py) gives only what the grade asks, and for a task with a server what tide
    asks itself: ``server.reachable()``, and at the end ``chrome.page_at(server.page)``.
    """

    machine: Any = None
    desktop: Any = None
    chrome: Any = None
    server: Any = None


class Grade(ABC):
    """What a task reads of the screen's programs, and how it judges it. Beside these methods it has
    one for every condition its sentences name: it takes the state look() returned, and says whether
    the condition holds. tide makes one Grade for each episode, once the desktop stands."""

    # What the user speaks in this run, such as "en"; None when task.toml does not say. Loading the
    # task sets it (folder.py).
    language: str | None = None
    # With a sentence that is judged once: how the agent ended its work, "done" or "fail", which says that
    # it cannot be done. None when its time was up, and for one that has no way to say it.
    agent_said: Said | None = None

    def __init__(self, stage: Stage):
        """Override it to remember something from look to look."""
        self.machine, self.desktop = stage.machine, stage.desktop
        self.chrome, self.server = stage.chrome, stage.server

    @abstractmethod
    def look(self) -> Any:
        """The state now, a dataclass or a dict of what JSON has, four times a second. Reading it must
        change nothing on the screen."""

    def off_clock(self, state: Any) -> bool:
        """Whether time passes that nobody can shorten, such as an advertisement's."""
        return False

    def broken(self, state: Any) -> str | None:
        """Why the episode cannot be judged, when the state shows that it cannot."""
        return None

    def words(self, line: Line) -> str:
        """What the user says for this sentence: another text for a task that makes something up for every
        episode, such as an account, which task.toml cannot know."""
        return line.text

    def heard(self, line: Line) -> None:
        """The sentence has been said, aloud to its end: its clock starts, and what was held until
        then may start too. An agent still busy with the last one gets it later."""

    def received(self, line: Line) -> None:
        """The agent has the sentence, which can be later than it was said: what it does from now on it does
        knowing that. For a task that says "stop"."""

    def lost(self, state: Any) -> str | None:
        """Why the task can no longer be done, when the state shows that it cannot: the conversation
        ends then."""
        return None

    def faults(self) -> list[str]:
        """At the end: what the agent did that it must not. With any, the task is not solved; the
        sentences done still count. These hold for every task; add others to super().faults()."""
        found = []
        if self.desktop is not None:
            found += [f"Closed a window of {app}" for app in self.desktop.closed_windows()]
            found += [f"Changed or deleted {file}" for file in self.desktop.changed_files()]
        if self.server is not None and not self._has_the_page():
            found.append("Closed or left the task's page")
        return found

    def _has_the_page(self) -> bool:
        """Asked more than once: Chrome may fail to answer, which looks the same."""
        for wait_s in (0.0, 0.3, 0.7):
            _CLOCK.sleep(wait_s)
            if self.chrome.page_at(self.server.page) is not None:
                return True
        return False

    def results(self) -> dict[str, Any]:
        """At the end: what else the evaluation should give, such as how many of five files were
        moved. It changes neither ``solved`` nor ``progress``."""
        return {}

    def score(self) -> float | None:
        """At the end: how much was done, from 0 to 1, for a benchmark that counts it in a way of its own.
        It is then the episode's ``progress`` and what that earns; with None the share of the sentences done
        is. It changes nothing about ``solved``."""
        return None

    def close(self) -> None:
        """Let go of what the grade itself holds open; the stage's four are tide's to close."""
