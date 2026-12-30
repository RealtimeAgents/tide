"""How the task is judged: its server knows what happened."""

from tide.tasks import Grade


class Tea(Grade):
    def heard(self, line):
        self.server.ask("/heard", {"id": line.id})

    def look(self):
        return self.server.ask("/world")

    # The conditions that task.toml names
    def heating(self, world):
        return world["on"]

    def at_80(self, world):
        return not world["on"] and 75 <= world["degrees"] <= 85

    def cups(self, world):
        return world["filled"]

    # Beside them
    def lost(self, world):
        return "The water boiled" if world["degrees"] == 100 else None

    def results(self):
        return {"spilled": self.server.ask("/world")["spilled"]}
