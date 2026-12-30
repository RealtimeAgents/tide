"""GameWorld's own evaluator (its env/task_evaluator.py, beside this file) on the state that the game itself
gives. It is asked at every look, where GameWorld asks it after every action."""

import json
import runpy
from pathlib import Path

from tide.clock import SystemClock
from tide.tasks import Grade

CLOCK = SystemClock()
HERE = Path(__file__).parent
EVALUATOR = runpy.run_path(str(HERE / "task_evaluator.py"))
READY_S = 90  # for the game to load and be ready to play; GameWorld gives it 60 after loading


class Game(Grade):
    def __init__(self, stage):
        super().__init__(stage)
        # From the task in GameWorld's catalogue: what has to be reached, and what must hold then.
        self.rules = json.loads((HERE / "evaluator_config.json").read_text())
        self.metrics, self.attempts, self.last = {}, 1, {"status": "unknown"}
        until = CLOCK.monotonic() + READY_S
        while (world := self._ask("look()") or {"phase": "loading"})["phase"] != "ready":
            if world["phase"] == "broken" or CLOCK.monotonic() > until:
                raise RuntimeError(f"The game is not ready: {world.get('why', world['phase'])}")
            CLOCK.sleep(0.1)

    def _ask(self, script):
        """What play.html answers; None while Chrome is busy, or once the page is gone."""
        page = self.chrome.page_at(self.server.page)
        return page and self.chrome.read(page, script)

    def heard(self, line):
        if not self._ask("begin()"):
            raise RuntimeError("The game does not go on")

    def _new_run(self):
        self.metrics = EVALUATOR["reset_task_evaluator_episode_metrics"](self.metrics)
        self.attempts += 1

    def look(self):
        world = self._ask("look()") or {"phase": "not seen"}
        if world["phase"] == "ready":  # the page was loaded anew
            self._ask("begin()")
            self._new_run()
        if world["phase"] != "playing":
            return {**self.last, "world": world["phase"], "why": world.get("why")}
        state = world["state"]
        # Steps are not counted here, seconds are (limit_s), so that none is the last.
        result = EVALUATOR["_finalize_task_evaluation"](
            state, 0, self.metrics, self.rules, max_steps=1, finalized=False
        )
        self.metrics = result.metrics
        if result.should_reset:  # the run failed: the game starts anew, and its best counts on
            self._ask("reset()")
            self._new_run()
        self.last = {
            "world": "playing",
            "status": result.status,
            "stop": result.stop_reason,
            "progress": result.metrics.get("progress"),
            "reached": {
                one["field"]: one["actual"] for one in result.metrics["objective_target_results"]
            },
            "issues": result.metrics.get("evaluation_runtime_issues"),
            "game": state
            and {name: state.get(name) for name in ("status", "terminal", "gameTimeMs")},
        }
        return self.last

    def done(self, state):
        return state["status"] == "success"

    def lost(self, state):
        # Without the target the game is over in a way that GameWorld does not start anew from.
        over = state.get("stop") == "game_terminal"
        return f"The game is over: {state['game']['terminal']}" if over else None

    def broken(self, state):
        return state.get("why")

    def score(self):
        """GameWorld's progress, PG in the paper: the best share of the target in any run."""
        return self.metrics.get("progress", 0.0)

    def results(self):
        return {"progress": self.score(), "attempts": self.attempts}
