"""OS-Omni's own set-up and its own check of a task, for both tracks. Beside this file is ``osomni``, their code as
it is. ``case`` is the task as they wrote it, case.json: whoever calls reads it, as Python keeps this module for the
next task. A ``controller`` is the machine, by the names their code has for what it asks of one."""

import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().with_name("osomni")))
from core.init import InitStatus, load_initializer
from platforms.linux.runners.evaluation import run_task_evaluation


def set_up(controller, case):
    init = case["init"]
    given = {"controller": controller, "params": init.get("params")}
    done = load_initializer(init["initializer_id"]).initialize(given)
    if done.status != InitStatus.PASS:
        raise RuntimeError(f"OS-Omni's set-up failed: {done.message}")


def check(controller, case, last_seen=None):
    """Their verdict: ``status``, which is PASS, FAIL or ERROR, and a ``message``. ``last_seen`` is what their
    controller observed on the screen at the end; some checks ask which window and which view is in front."""
    asked = SimpleNamespace(
        task_id=case["task_id"],
        instruction=case["instruction"],
        metadata=case["metadata"],
        evaluation=SimpleNamespace(**case["evaluation"]),
    )
    with tempfile.TemporaryDirectory() as folder:
        done = run_task_evaluation(
            task=asked,
            controller=controller,
            final_observation=last_seen,
            model_id="",
            run_dir=Path(folder),
        )
    return done.summary


class Verdict:
    """What it means to tide. A grade is this and a Grade; its verdict() is what check() returned.

    ERROR is no verdict of theirs: their check could not look, as after the agent closed the application or
    damaged the document. Who brought it about they do not say. Here the task was not done then, with their words
    in the results: else a run that fails could be made one that does not count."""

    def look(self):
        state = self.verdict()
        self._said = f"{state['status']}: {state['message']}"
        return state

    def done(self, state):
        return state["status"] == "PASS"

    def broken(self, state):
        if state["status"] == "ERROR":
            self.machine.run("true")  # which breaks the episode when it is the machine that is gone
        return None

    def faults(self):
        return []  # the original knows none, and its check closes the browser

    def results(self):
        return {"os_omni": self._said}
