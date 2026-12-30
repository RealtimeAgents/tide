"""OS-Omni's own set-up and its own check of the task, on the authors' machine. Their guest server runs on it, and
their controller, in an environment of its own (judge.py), asks that. The check runs once, when the agent is
through."""

import json
import subprocess
import sys
from contextlib import ExitStack
from pathlib import Path

from tide.tasks import Grade

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import theirs
from one_script import shared

SERVER = HERE / "osomni/platforms/linux/guest/runtime_server.py"
# Where they put it on the machine, and the port they give it: 5000 is taken by OSWorld's server, which is on it, too.
THERE, PORT = "/tmp/helloworld_linux_runtime", 5001
# In the language of the desktop, as what a task opens is started by it.
START = f"""
set -a; . /etc/default/locale; set +a
setsid -f python3 {THERE}/{SERVER.name} --host 127.0.0.1 --port {PORT} >{THERE}/log 2>&1 </dev/null
curl -sf --retry 60 --retry-delay 1 --retry-connrefused http://127.0.0.1:{PORT}/health || {{ cat {THERE}/log; exit 1; }}
"""


class OSOmni(theirs.Verdict, Grade):
    def __init__(self, stage):
        super().__init__(stage)
        self._used = ExitStack()
        try:
            self.machine.run(f"mkdir -p {THERE}")
            self.machine.put(SERVER, f"{THERE}/{SERVER.name}")
            self.machine.run(START, timeout=90)
            port = self._used.enter_context(self.machine.forward(PORT))
            self._judge = subprocess.Popen(
                ["uv", "run", "--quiet", "--locked", "--script", str(shared(HERE / "judge.py")), str(port)],
                cwd=HERE, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
            )  # fmt: skip
            self._used.callback(self._judge.wait)
            self._used.callback(self._judge.stdin.close)
            self._ask("set_up")
        except BaseException:
            self.close()
            raise

    def verdict(self):
        return self._ask("check")

    def close(self):
        self._used.close()

    def _ask(self, what):
        print(what, file=self._judge.stdin, flush=True)
        answer = json.loads(self._judge.stdout.readline() or '{"error": "it ended"}')
        if "error" in answer:
            raise RuntimeError(f"OS-Omni could not do its {what}: {answer['error']}")
        return answer
