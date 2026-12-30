"""A trial of an agent that connects, where tide runs on a Mac: as in integration.py, without Apptainer, which a
Mac does not have. The runner and the agent are programs of the Mac, as they are of the computer with Linux; the
desktop is a virtual machine (direct/mac_machine.py); and the report is graded beside them, where Linux does it
in the sandbox's image.
"""

from __future__ import annotations

import json
import sys

from harbor.models.verifier.result import VerifierResult
from harbor.verifier.base import BaseVerifier

from tide.evaluation.harbor.integration import ApptainerEnvironment


class MacTrial(ApptainerEnvironment):
    async def exec(self, command, cwd=None, env=None, timeout_sec=None, user=None):
        # Harbor's commands are about folders at the root of a container.
        raise NotImplementedError(f"A trial on a Mac has no container to run this in: {command}")


class MacVerifier(BaseVerifier):
    async def verify(self):
        trial = self.environment
        graded = await trial._run(
            [sys.executable, str(trial._path("/tests/verify.py")), str(trial.staging)]
        )
        await trial.download_dir("/logs/verifier", self.trial_paths.verifier_dir)
        self.trial_paths.test_stdout_path.write_text(graded.stdout + graded.stderr)
        return VerifierResult(rewards=json.loads(self.trial_paths.reward_json_path.read_text()))
