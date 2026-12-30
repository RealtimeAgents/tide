"""The game's own server grades each submission, and its own verifier decides (environment/server.py)."""

from tide.tasks import Grade


class GymAnythingRT(Grade):
    def heard(self, line):
        self.server.ask("/time-control", {"command": "resume"})  # until now its page stood still

    def look(self):
        return self.server.ask("/standing")

    def passed(self, standing):
        return standing["passed"]

    def results(self):
        return {"failed_submissions": self.server.ask("/standing")["failed"]}
