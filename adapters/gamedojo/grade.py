"""The page's own state, judged as GameDojo does: a win, or how much of the boss's health is gone."""

from tide.clock import SystemClock
from tide.tasks import Grade

CLOCK = SystemClock()
START_S = 4  # for the fight to begin. Nothing may hold up the looks for 5 s.
# A tenth of the longest fight. On a computer that slow, or with a page that failed, it is another fight.
BEHIND_S = 30
LOST = {"loss": "The fight was lost", "timeout": "The game's own time was up"}


def stands(page):
    """How the fight stands, by what the ``page`` says of it. The paper scores a fight that was not won by the share
    of its health that the boss has lost."""
    left = page["boss_hp"] if page["boss_hp"] > 0 else 0
    return {
        "win": page["outcome"] == "win",
        "outcome": page["outcome"],
        "boss_damage": round(1 - left / page["boss_max_hp"], 4),
        "seconds": round(page["t"], 4),
        "player_hp": page["player_hp"],
    }


class GameDojo(Grade):
    def __init__(self, stage):
        super().__init__(stage)
        self.fight = {"win": False, "outcome": None, "boss_damage": 0, "behind_s": 0}
        self.begun = False

    def heard(self, line):
        self.server.ask("/heard", {})
        # The page loads its game and has a menu before the fight, which fight.js passes by itself.
        until = CLOCK.monotonic() + START_S
        while not self.begun and CLOCK.monotonic() < until:
            self.look()
            CLOCK.sleep(0.02)

    def look(self):
        page = self.chrome.page_at(self.server.page)
        if now := page and self.chrome.read(page, "window.fight && fight()"):
            self.fight = stands(now) | {"behind_s": round(now["behind_s"], 2)}
            self.begun = now["player_hp"] is not None
        return self.fight

    def broken(self, fight):
        behind = fight["behind_s"]
        return f"The game is {behind} s behind the clock" if behind > BEHIND_S else None

    def won(self, fight):
        return fight["win"]

    def lost(self, fight):
        return LOST.get(fight["outcome"])

    def score(self):
        return 1 if self.fight["win"] else self.fight["boss_damage"]

    def results(self):
        return self.fight
