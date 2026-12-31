"""Only the first saved draft counts, even if it has a mistake."""

from tide.tasks import Grade


class JobApplication(Grade):
    def heard(self, line):
        self.server.ask("/heard", {})

    def look(self):
        self.last = self.server.ask("/world")
        return self.last

    def correct(self, state):
        return state["saved"] and state["fields_correct"] == state["fields_total"]

    def lost(self, state):
        if state["saved"] and not self.correct(state):
            return "The saved draft has an incorrect field"

    def results(self):
        return self.last

    def score(self):
        return self.last["score"] / 100
