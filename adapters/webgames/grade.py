"""WebGames shows a password on its page when a challenge is solved. The original looks for it in what the agent
answers; here it is looked for on the screen."""

import json

from tide.clock import SystemClock
from tide.tasks import Grade
from tide.tasks.conversation import EpisodeBroken

CLOCK = SystemClock()
START_S = 10
PASSWORD = ""
# Whether the text can be seen: it is in the window, not scrolled away and nothing lies over it. A page may hold
# its password from the start, at the end of a long way to scroll.
SHOWN = """(password => {
  const texts = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT), range = document.createRange();
  for (let text; text = texts.nextNode();) {
    const at = text.data.indexOf(password);
    if (at < 0 || !text.parentElement.checkVisibility({opacityProperty: true, visibilityProperty: true})) continue;
    range.setStart(text, at);
    range.setEnd(text, at + password.length);
    const [box] = range.getClientRects();
    const there = box && document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2);
    if (there && text.parentElement.contains(there)) return true;
  }
  return false;
})(%s)"""


class WebGames(Grade):
    def heard(self, line):
        self.server.ask("/heard", {})
        # The agent's first look is to show the challenge and not what covered it.
        until = CLOCK.monotonic() + START_S
        while not self._read("document.querySelector('#root > *') !== null"):
            if CLOCK.monotonic() > until:
                raise EpisodeBroken(f"The page did not load within {START_S} s")
            CLOCK.sleep(0.02)

    def look(self):
        return {"password_shown": self._read(SHOWN % json.dumps(PASSWORD))}

    def done(self, state):
        return state["password_shown"] is True

    def _read(self, script):
        page = self.chrome.page_at(self.server.page)
        return page and self.chrome.read(page, script)
