"""Skydive-Arena's own page scores the test. What it says is read by standing() in prelude.js."""

from tide.tasks import Grade

PASS = 700  # the page's own mark of a level passed, for a game that names no other; here asked of the whole


class Arena(Grade):
    def __init__(self, stage):
        super().__init__(stage)
        self.state = {}

    def heard(self, line):
        self.server.ask("/heard", {})

    def look(self):
        page = self.chrome.page_at(self.server.page)
        # None while the page is being loaded.
        self.state = page and self.chrome.read(page, "window.standing?.()") or self.state
        return self.state

    def score(self):
        """The page's, from 0 to 1000: the mean of the five levels, or the sum of the ten rounds with the cups. It has
        one only at the end, and none for a test that was stopped before."""
        return (self.state.get("score") or 0) / 1000

    def passed(self, state):
        return (state.get("score") or 0) >= PASS

    def lost(self, state):
        if not state.get("over"):
            return None
        if state.get("score") is None:
            levels = [one["level"] for one in state.get("rounds") or [] if one.get("level")]
            said = " · ".join(filter(None, [state.get("now"), *levels]))
            return f"The test is over and the page has no score for it. It says: {said}"
        return f"The test is over with {state['score']} of 1000"

    def results(self):
        return {name: self.state.get(name) for name in ("score", "rounds_passed", "rounds")}
