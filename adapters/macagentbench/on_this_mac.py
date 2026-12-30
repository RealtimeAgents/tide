"""MacAgentBench's own evaluation, with tide's way into the machine in place of its own. The adapter copies this file into
every task's tests/, beside the original's files in original/."""

import sys
from pathlib import Path
from types import ModuleType


class _Quiet:
    """The original's logger, which writes a file beside itself: that would be in the task's folder."""

    def __init__(self, *_, **__):
        pass

    def get(self):
        return self

    def __getattr__(self, name):
        return lambda *_, **__: None


class _Absent(ModuleType):
    """What the original imports for its own container, and nothing here calls."""

    def __getattr__(self, name):
        return None


def _calmly(reset_applications):
    """Before its checks the original quits some applications and opens them anew. Nobody has to answer that."""

    def reset(environment, names):
        environment.ask = environment.answer
        reset_applications(environment, names)
        environment.ask = environment.told

    return reset


def original(folder: Path) -> ModuleType:
    """controllers/env.py of the original in ``folder``. All tasks have the same, so that one is loaded for all."""
    if "controllers.env" not in sys.modules:
        for name in ("paramiko", "astor", "bs4", "pytz", "launcher", "launcher.docker"):
            sys.modules.setdefault(name, _Absent(name))
        sys.modules["launcher.docker.restart_docker"] = _Absent("launcher.docker.restart_docker")
        sys.modules["utils.logger"] = _Absent("utils.logger")
        sys.modules["utils.logger"].ProjectLogger = _Quiet
        sys.path.insert(0, str(folder))
        before = sys.dont_write_bytecode
        sys.dont_write_bytecode = True  # nothing new in the task's folder
        try:
            import controllers.env
            import evaluators.eval_result
            import evaluators.getter
            import evaluators.metrics.common  # noqa: F401
        finally:
            sys.path.remove(str(folder))
            sys.dont_write_bytecode = before
        controllers.env.reset_applications = _calmly(controllers.env.reset_applications)
    return sys.modules["controllers.env"]


def environment(folder: Path, told, answer=None, task: Path | None = None):
    """The original's environment. ``told`` gives what a shell line prints on the machine, or raises an error when an
    application does not answer, which is no mark for a check; ``answer`` gives "" then."""
    env = original(folder)

    class OnThisMac(env.MacOSEnv):
        def __init__(self):
            self.ask, self.told, self.answer = told, told, answer
            self.use_eval_ssh = False
            self.task = env.TaskController(task) if task else None

        def connect_ssh(self):
            pass

        def run_command(self, command, decode=True, timeout=300):
            # Apple's python3 there only asks whether to install the developer tools.
            return self.ask(command.replace("/usr/bin/python3", "python3")), ""

    return OnThisMac()
