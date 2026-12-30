"""OSWorld's own check: what the original looks at once the agent has finished, in an environment of its own
(judge.py). It also makes the desktop as the original does, before the user speaks."""

import json
import subprocess
import sys
from contextlib import ExitStack
from pathlib import Path

from tide.clock import SystemClock
from tide.tasks import Grade

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from one_script import shared

# Where the original's image has its guest server, Chrome's debugger and VLC's web interface.
PORTS = {"server": 5000, "chromium": 9222, "vlc": 8080}
# The original's (lib_run_single.py): how long a desktop that was set up is left alone before the agent sees it,
# and how long after the agent's last action.
READY_S, SETTLED_S = 60, 20
_CLOCK = SystemClock()


class OSWorld(Grade):
    def __init__(self, stage):
        super().__init__(stage)
        self._score, self._used = None, ExitStack()
        try:
            ways = {
                name: self._used.enter_context(self.machine.forward(port))
                for name, port in PORTS.items()
            }
            self._judge = subprocess.Popen(
                ["uv", "run", "--quiet", "--locked", "--script", str(shared(HERE / "judge.py")), json.dumps(ways)],
                cwd=HERE, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
            )  # fmt: skip
            self._used.callback(self._judge.wait)
            self._used.callback(self._judge.stdin.close)
            self._ask("set_up")
            _CLOCK.sleep(READY_S)
        except BaseException:
            self.close()
            raise

    def look(self):
        """Once, at the end: many of the checks save the document or restart the program first."""
        _CLOCK.sleep(SETTLED_S)
        self._score = self._ask("fail" if self.agent_said == "fail" else "done")["score"]
        return {"score": self._score}

    def done(self, state):
        return state["score"] == 1

    def score(self):
        return self._score

    def close(self):
        self._used.close()

    def _ask(self, what):
        print(what, file=self._judge.stdin, flush=True)
        answer = json.loads(self._judge.stdout.readline() or '{"error": "it ended"}')
        if "error" in answer:
            # As with the original, which gives no score then either.
            raise RuntimeError(f"OSWorld could not say ({what}): {answer['error']}")
        return answer
