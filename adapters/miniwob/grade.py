"""MiniWoB++'s own reward, read off its page when its episode is over."""

from tide.clock import SystemClock
from tide.tasks import Grade
from tide.tasks.conversation import EpisodeBroken

CLOCK = SystemClock()
START_S = 10
ENOUGH = 1  # the reward without the time penalty from which on the task is done
# As the library's Python side reads it (selenium_instance.py get_metadata).
RESULT = """window.started && {done: frames[0].WOB_DONE_GLOBAL, reward: frames[0].WOB_REWARD_GLOBAL,
  raw_reward: frames[0].WOB_RAW_REWARD_GLOBAL, reason: frames[0].WOB_REWARD_REASON ?? null,
  instruction: frames[0].core.getUtterance()}"""


class MiniWoB(Grade):
    def heard(self, line):
        self.server.ask("/heard", {})
        # Its countdown runs from here. The agent's first look is to show the page and not what covered it.
        until = CLOCK.monotonic() + START_S
        while not self._read("window.started"):
            if CLOCK.monotonic() > until:
                raise EpisodeBroken(f"The page did not begin within {START_S} s")
            CLOCK.sleep(0.02)

    def look(self):
        return self._read(RESULT)  # nothing while the agent loads the page anew

    def done(self, state):
        # What JavaScript adds up may miss a round number by its last digit.
        return bool(state) and state["done"] and state["raw_reward"] >= ENOUGH - 1e-9

    def lost(self, state):
        if state and state["done"]:
            why = f" ({state['reason']})" if state["reason"] else ""
            return f"The page gave the reward {state['raw_reward']:g}{why}"

    def results(self):
        return self.look() or {}

    def _read(self, script):
        page = self.chrome.page_at(self.server.page)
        return page and self.chrome.read(page, script)
