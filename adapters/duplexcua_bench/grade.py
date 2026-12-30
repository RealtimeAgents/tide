"""An item of DuplexCUA-Bench. All that is judged is read and decided beside it, by the benchmark's own code
(environment/server.py)."""

from tide.clock import SystemClock
from tide.tasks import Grade
from tide.tasks.conversation import EpisodeBroken

CLOCK = SystemClock()


class DuplexCUA(Grade):
    def __init__(self, stage):
        super().__init__(stage)
        self._ends = False  # whether the next look is the last
        self._verdict = {}  # what that found
        self.server.ask("/enter", {"chrome": self.chrome.address})
        if why := self._once("ready")["broken"]:
            raise EpisodeBroken(why)

    def look(self):
        if not self._ends:
            return self.server.ask("/state")
        self.server.ask("/end", {})
        state = self._once("verdict")
        self._verdict = state["verdict"] or {}
        return state

    def _once(self, what):
        """The state when it has ``what``, or never will."""
        while not ((state := self.server.ask("/state"))[what] or state["broken"]):
            CLOCK.sleep(0.1)
        return state

    def heard(self, line):
        self._ends = line.id == "done"
        self.server.ask("/heard", {})

    def received(self, line):
        self.server.ask("/received", {})

    def opening(self, state):
        """The first of two sentences is over when the second cuts in, and not before."""
        return False

    def speaks(self, state):
        return state["speaks"]

    def done(self, state):
        return state["verdict"]["task"]

    def lost(self, state):
        if state["missed"]:
            return "The agent was past the point at which the user speaks up"
        return None

    def broken(self, state):
        return state["broken"]

    def faults(self):
        return []  # the original asks how the application stands, whatever became of the page

    def results(self):
        """The benchmark's rule for the item: ``task``, whether it is passed; ``undecided``, that the rule
        could not tell, which counts as failed; ``adjustment``, whether the agent took up a changed goal."""
        return self._verdict
