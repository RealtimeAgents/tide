"""The game scores itself: QuickGameBench's own performance.js, from 0 to 1, once the game is over. 1 is its goal."""

from tide.clock import SystemClock
from tide.tasks import Grade
from tide.tasks.conversation import EpisodeBroken

CLOCK = SystemClock()
START_S = 4  # for the game to begin: it loads in 0.9 s. Nothing may hold up the looks for 5 s.
SCREEN_S = 0.1  # an allowance, for the screen to follow what Chrome has drawn


class QuickGame(Grade):
    def __init__(self, stage):
        super().__init__(stage)
        self._game = None  # as the last look saw it
        self._page = None  # the load of the page that the game began in

    def heard(self, line):
        self.server.ask("/heard", {})
        # The game starts later than its page is loaded, and an agent's first picture should show it.
        until = CLOCK.monotonic() + START_S
        while not self._read("window.shown"):
            if CLOCK.monotonic() > until:
                raise EpisodeBroken(f"The game did not start within {START_S} s")
            CLOCK.sleep(0.02)
        CLOCK.sleep(SCREEN_S)
        self._page = self.look()["page"]

    def _read(self, what):
        page = self.chrome.page_at(self.server.page)
        return page and self.chrome.read(page, what)

    def look(self):
        self._game = self._read("window.played") or self._game
        return self._game

    def goal_reached(self, game):
        return game["done"] and game["result"]["performance"] == 1 and game["page"] == self._page

    def lost(self, game):
        if game["page"] != self._page:
            return "The page was loaded anew, and only the first game counts"
        if game["done"]:
            return f"The game was over with a performance of {game['result']['performance']:g}"
        return None

    def score(self):
        # As the original scores a game that was not finished.
        return self._game["result"]["performance"] if self._game["done"] else 0

    def results(self):
        said = ("score", "frame", "late_frames", "milestones")
        return {"performance": self.score(), **{name: self._game[name] for name in said}}
