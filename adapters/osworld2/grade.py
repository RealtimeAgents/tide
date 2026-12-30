"""OSWorld 2.1's own check: what the original looks at once the agent has finished, in an environment of its own
(judge.py). It also makes the desktop as the original does, before the user speaks. One task has four parts, each a
sentence, and is judged and set up again between them. Some tasks go on meanwhile, with a
message that comes after a minute or comments over half an hour: what does that lives in judge.py or on the machine."""

import json
import os
import re
import shlex
import socket
import subprocess
import sys
from contextlib import ExitStack
from functools import partialmethod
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
NEXT_READY_S = 5  # between two parts
# One check compares pictures with a network, for which PyTorch is needed: two hundred megabytes for one task, so they
# are no part of judge.py's own packages.
TORCH = "https://download.pytorch.org/whl/cpu"
PICTURES = (
    f"torch @ {TORCH}/torch-2.5.1%2Bcpu-cp312-cp312-linux_x86_64.whl",
    f"torchvision @ {TORCH}/torchvision-0.20.1%2Bcpu-cp312-cp312-linux_x86_64.whl",
    "lpips==0.1.4",
    "numpy<2",
)
# The key of websites.py's GitLab, which makes it.
GITLAB_KEY = (
    Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    / "tide/adapters/osworld2/gitlab-key"
)
# The websites (websites.py) are on this computer. In the machine they answer at the same address: a browser takes
# mailhub.localhost for the machine it is on, where this leads the port to the one that tide has there.
SITES_PORT = 8480
LEAD = """
import asyncio, sys
async def carry(one, other):
    try:
        while some := await one.read(65536):
            other.write(some)
            await other.drain()
    finally:
        other.close()
async def lead(one, other):
    there, back = await asyncio.open_connection("localhost", int(sys.argv[2]))
    await asyncio.gather(carry(one, back), carry(there, other), return_exceptions=True)
async def main():
    async with await asyncio.start_server(lead, ["127.0.0.1", "::1"], int(sys.argv[1])) as server:
        await server.serve_forever()
asyncio.run(main())
"""
_CLOCK = SystemClock()


class OSWorld2(Grade):
    def __init__(self, stage):
        super().__init__(stage)
        self._told, self._used = {}, ExitStack()
        self._parts = []  # whether each is done, of a task that has several
        text, more, variables = (HERE / "task.py").read_text("utf-8"), [], dict(os.environ)
        try:
            gitlab = "controllers.gitlab" in text
            if gitlab or re.search(r"website", text, re.IGNORECASE):
                self._lead_to_the_websites()
            if gitlab and "GITLAB_PRIVATE_TOKEN" not in variables:
                if not GITLAB_KEY.is_file():
                    raise RuntimeError(
                        "GitLab does not run. Start it with: uv run adapters/osworld2/websites.py --gitlab"
                    )
                variables["GITLAB_PRIVATE_TOKEN"] = GITLAB_KEY.read_text().strip()
            if re.search(r"(?m)^\s*import torch$", text):
                more = [word for package in PICTURES for word in ("--with", package)]
            ways = {
                name: self._used.enter_context(self.machine.forward(port))
                for name, port in PORTS.items()
            }
            self._judge = subprocess.Popen(
                ["uv", "run", "--quiet", "--locked", *more, "--script", str(shared(HERE / "judge.py")), json.dumps(ways)],
                cwd=HERE, env=variables, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
            )  # fmt: skip
            self._used.callback(self._judge.wait)
            self._used.callback(self._judge.stdin.close)
            self._say = self._ask("set_up")["say"]
            _CLOCK.sleep(READY_S)
        except BaseException:
            self.close()
            raise

    def words(self, line):
        """As the task has it now: a few make up an account for every episode, and name it."""
        return self._say[0 if line.id == "done" else int(line.id.removeprefix("part_")) - 1]

    def look(self):
        """Once, when the agent has finished: many of the checks save the document or restart the program first."""
        _CLOCK.sleep(SETTLED_S)
        self._told = self._ask("fail" if self.agent_said == "fail" else "done")
        if "part" in self._told:
            self._parts.append(self._told["part"])
        return {
            "score": self._told["score"],
            "parts": list(self._parts),
            "why_over": self._told.get("why_over"),
        }

    def done(self, state):
        return state["score"] == 1

    def _part(self, state, number):
        return len(state["parts"]) == number and state["parts"][-1]

    part_1 = partialmethod(_part, number=1)
    part_2 = partialmethod(_part, number=2)
    part_3 = partialmethod(_part, number=3)
    part_4 = partialmethod(_part, number=4)

    def lost(self, state):
        return state["why_over"]

    def heard(self, line):
        if self._parts:  # the next one, whose desktop is made before the agent hears of it
            self._ask("next")
            _CLOCK.sleep(NEXT_READY_S)

    def score(self):
        return self._told.get("score")

    def results(self):
        """What the original's check says beside the score, such as the points of each part."""
        return self._told.get("details", {})

    def close(self):
        self._used.close()

    def _lead_to_the_websites(self):
        try:
            socket.create_connection(("127.0.0.1", SITES_PORT), timeout=5).close()
        except OSError:
            raise RuntimeError(
                "The websites do not run. Start them with: uv run adapters/osworld2/websites.py"
            ) from None
        address, _ = self._used.enter_context(self.machine.lent(SITES_PORT))
        ports = f"{SITES_PORT} {address.rpartition(':')[2]}"
        self.machine.run(
            f"nohup python3 -c {shlex.quote(LEAD)} {ports} >/dev/null 2>&1 </dev/null &"
        )

    def _ask(self, what):
        print(what, file=self._judge.stdin, flush=True)
        answer = json.loads(self._judge.stdout.readline() or '{"error": "it ended"}')
        if "error" in answer:
            # As with the original, which gives no score then either.
            raise RuntimeError(f"OSWorld could not say ({what}): {answer['error']}")
        return answer
