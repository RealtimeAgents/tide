"""One game of Gym-Anything-RT, by its own server (shared_runtime/server/minigame_server.py), which makes
each challenge from the seed and grades each submission. This adds what tide asks for: the beginning; the
verdict, which the game's verifier gives, as in the benchmark's evaluation; and that nobody but tide can
ask for that, or stop the game's clock.
"""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

GAME = Path("/workspace")
Path("/tmp/workspace").symlink_to(Path(__file__).with_name("game"))  # where game.def has that lead
# As its evaluation lays it out, and as some of its verifiers import it.
(GAME / "tasks").symlink_to(next(GAME.glob("environments/*/tasks")))
(GAME / "benchmarks").mkdir()
(GAME / "benchmarks/gym_anything_rt").symlink_to(GAME)
TASK = next(GAME.glob("tasks/*"))
STATE = Path("/tmp/gym_anything_rt")  # where its graders look for what was submitted before
# The page begins with its clock stopped, and asks /time-control every 20 ms whether it may run.
PAGE = "/?task=tide&time_mode=live&start_paused=1&time_control=1&time_scale=1"
# What only the benchmark's own evaluation asks. Its /cheat answers nobody, as no password is set.
NOT_THE_PAGES = {("GET", "/result"), ("POST", "/time-control"), ("POST", "/input-control")}

sys.path[:0] = [str(GAME), str(GAME / "shared_runtime/server")]
from minigame_server import PuzzleServer


class Server(PuzzleServer):
    app_dir, state_dir = GAME / "shared_runtime/app", STATE
    passed, failed = False, []

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/standing" and self.is_tide():
            self._send_json({"passed": Server.passed, "failed": Server.failed})
        elif self.may_ask("GET", path):
            if path == "/state":  # with another token than the page's it would make a new challenge
                self.path = "/state?task=tide"
            super().do_GET()

    def do_POST(self):
        path = urlparse(self.path).path
        if path == "/begin" and self.is_tide():
            self.begin(self._read_json()["seed"])
        elif self.may_ask("POST", path):
            super().do_POST()
            if path == "/result":
                self.judge()

    def begin(self, seed):
        """As in its evaluation: a first challenge, and the one that the page's first request makes."""
        os.environ["GYM_ANYTHING_RT_CHALLENGE_SEED"] = str(seed)
        setup = GAME / "shared_scripts/setup_task.py"
        given = ["--task-json", TASK / "task.json", "--seed", str(seed)]
        subprocess.run([sys.executable, setup, *given], check=True)
        self._try_regenerate_current_task(reason="refresh", client_task_token="tide")
        self._send_json({"path": PAGE, "seed": seed})

    def judge(self):
        """After a submission: what the grader said of those that failed, and the verdict on one that
        did not."""
        failed = STATE / "attempts.jsonl"
        if failed.exists():
            grades = [json.loads(line)["server_grade"] for line in failed.open(encoding="utf-8")]
            Server.failed = [grade.get("feedback") for grade in grades]
        if (STATE / "result.json").exists() and not Server.passed:
            subprocess.run(["bash", TASK / "export_result.sh"], check=True)
            spec = importlib.util.spec_from_file_location("verifier", TASK / "verifier.py")
            verifier = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(verifier)
            verdict = verifier.verify_task(env_info={"copy_from_env": shutil.copyfile})
            Server.passed = verdict["passed"]

    def may_ask(self, method, path):
        if (method, path) not in NOT_THE_PAGES or self.is_tide():
            return True
        self._send_json({"error": "unknown endpoint"}, status=404)
        return False

    def is_tide(self):
        return self.headers["Authorization"] == f"Bearer {os.environ['TIDE_KEY']}"

    def log_message(self, *what):
        pass


if __name__ == "__main__":
    os.environ["GYM_ANYTHING_RT_START_PAUSED"] = "1"  # for the games whose server has a clock, too
    ThreadingHTTPServer(("127.0.0.1", int(os.environ["TIDE_PORT"])), Server).serve_forever()
