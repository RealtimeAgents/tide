"""An external agent's episode on the runner's side: the interface server in
front of the access layer (turns.py, streaming.py), and the agent's process, launched from a
command template and stopped after the end.

``ExternalAgent`` is the agent the shell drives, passing each call on to the access layer, and the
server's backend. Standing in between, it sees the agent's first look, which the runner waits for
before it starts the episode's clock, and the end, after which the agent may exit. An agent that
exits before the end invalidates the episode (category agent); one that exits before its first
look, or never looks within the start timeout, fails to start (AgentStartError), for its protocol
version where the server refused it for that: not at once, as an agent may try another.

Without a command (``tide serve``) nothing is launched: the address and token are printed on
one ``Interface:`` line of standard output for an agent someone connects by hand.

The agent's stdout and stderr go to ``agent.log`` in the episode directory, with its exit code
at the end. It runs in a process group of its own, which ends with the episode: a script's child
that outlived the script would go on spending, and disturb the next trial. The group stays in the
runner's session, which Harbor's teardown ends when the runner cannot
(evaluation/harbor/integration.py).
"""

from __future__ import annotations

import os
import re
import shlex
import signal
import subprocess
import threading
from pathlib import Path

from tide.clock import Clock
from tide.evaluation.kernel.events import Invalidated
from tide.interface.server import InterfaceServer, RequestInvalid

# The reason of an AgentStartError for the agent's protocol version, as the server's refusal has it.
PROTOCOL_VERSION_REFUSED = "protocol_version"


class AgentStartError(Exception):
    """The agent never took its first look: the episode did not start, and is invalid
    (``reason``), not scored."""

    def __init__(self, reason: str, detail: str) -> None:
        super().__init__(f"{reason}: {detail}")
        self.reason = reason
        self.detail = detail


class ExternalAgent:
    """One episode's external agent. ``command`` is the launch template, split as a shell would;
    ``{address}`` and ``{token}`` in it are filled with the server's, ``{run_dir}`` with the
    episode's directory, ``{agent_dir}`` with its agent/ directory, which this makes and where the
    agent keeps its own records (its usage.jsonl among them, records/usage.py), and ``{card}`` with
    ``card``, the file of the agent's card the run records; None launches nothing and prints the
    address and token. ``name`` is the agent's, for whoever reads why it was refused. ``port`` is the
    lane's interface port, 0 for any free one. ``exit_s`` bounds each wait for its processes to exit
    when it is closed."""

    def __init__(
        self,
        access,
        clock: Clock,
        *,
        command: str | None,
        name: str,
        card: Path,
        port: int,
        episode_dir: Path,
        answer_s: float,
        exit_s: float,
    ) -> None:
        self._access = access
        self._clock = clock
        self._command = command
        self._card = card
        self._exit_s = exit_s
        self._log_path = episode_dir / "agent.log"
        self._server = InterfaceServer(
            self, clock, answer_s=answer_s, port=port, episode_dir=episode_dir, agent=name
        )
        self._lock = threading.Lock()
        self._woken = clock.event()  # the first look, or the process's exit
        self._exited = clock.event()
        self._looked = False
        self._ended = False  # the episode ended, or the runner is closing
        self._closed = False
        self._exit_code: int | None = None
        self._post = None
        self._process: subprocess.Popen | None = None
        self._log = None

    def start(self, timeout_s: float | None) -> None:
        """Serve, launch the agent and return at its first look, waiting at most ``timeout_s``
        (None: until it comes)."""
        self._server.start()
        agent_dir = self._log_path.parent / "agent"
        agent_dir.mkdir(exist_ok=True)
        if self._command is None:
            print(f"Interface: {self._server.url} {self._server.token}", flush=True)
            self._clock.wait(self._woken, timeout_s)
            if self._looked:
                return
            raise self._not_started("agent_start_timeout", f"no look within {timeout_s:g}s")
        # The paths are absolute: the agent may change its working directory.
        values = {
            "address": self._server.url,
            "token": self._server.token,
            "run_dir": str(self._log_path.parent.resolve()),
            "agent_dir": str(agent_dir.resolve()),
            "card": str(self._card.resolve()),
        }
        # Other braces, such as those of JSON, are the agent's own.
        named = re.compile("{(" + "|".join(values) + ")}")
        argv = [
            named.sub(lambda found: values[found[1]], part) for part in shlex.split(self._command)
        ]
        self._log = self._log_path.open("wb")
        try:
            self._process = subprocess.Popen(
                argv,
                stdin=subprocess.DEVNULL,
                stdout=self._log,
                stderr=subprocess.STDOUT,
                process_group=0,
            )
        except OSError as error:  # its program is not here, or cannot be run
            raise self._not_started("agent_not_started", str(error)) from None
        self._clock.start_thread(self._watch, name="external-agent")
        self._clock.wait(self._woken, timeout_s)
        with self._lock:
            if self._looked:
                return
            code = self._exit_code
        if code is not None:
            raise self._not_started(
                "agent_exited", f"the agent exited with code {code} before its first look"
            )
        raise self._not_started("agent_start_timeout", f"no look within {timeout_s:g}s")

    @property
    def connection(self) -> str | None:
        """How it speaks with tide: http or mcp; None before it said anything."""
        return self._server.connection

    def _not_started(self, reason: str, detail: str) -> AgentStartError:
        if self._server.version_refusal is not None:
            return AgentStartError(PROTOCOL_VERSION_REFUSED, self._server.version_refusal)
        return AgentStartError(reason, detail)

    def close(self) -> None:
        """After the end: give the agent, and what it started, time to exit on their own, close the
        server, and end what is still running, each wait bounded."""
        with self._lock:
            # The runner closes once after the snapshot, and once more in its cleanup.
            if self._closed:
                return
            self._ended = self._closed = True
        gone = self._process is None or self._gone_within(self._exit_s)
        # They are ended even when closing the server raises (its loop already gone, for one).
        try:
            self._server.close()
        finally:
            if not gone:
                self._signal(signal.SIGTERM)
                if not self._gone_within(self._exit_s):
                    self._signal(signal.SIGKILL)
            if self._process is not None:
                self._clock.wait(self._exited, None)
        # The watcher wrote the exit code and closed the log.

    def _gone_within(self, seconds: float) -> bool:
        """Whether the agent's process group has no process left within ``seconds``."""
        deadline = self._clock.monotonic() + seconds
        self._clock.wait(self._exited, seconds)
        while self._signal(0):
            if self._clock.monotonic() >= deadline:
                return False
            self._clock.sleep(0.05)
        return True

    def _signal(self, number: int) -> bool:
        """Send the agent's process group a signal, 0 for none; whether there still is one."""
        try:
            os.killpg(self._process.pid, number)
        except (ProcessLookupError, PermissionError):  # macOS refuses it where all have ended
            return False
        return True

    def _watch(self) -> None:
        code = self._process.wait()
        self._log.write(f"\n[tide] agent exited with code {code}\n".encode())
        self._log.close()
        with self._lock:
            self._exit_code = code
            post = self._post if not self._ended else None
        self._exited.set()
        self._woken.set()
        if post is not None:
            post(_exited(code))

    # ---- the shell's side: passed on, the end noted ---------------------------------------------

    def bind_inbox(self, post, origin: float) -> None:
        self._access.bind_inbox(post, origin)
        with self._lock:
            self._post = post
            code = self._exit_code
        # Exited between its first look and the episode's start.
        if code is not None:
            post(_exited(code))

    def episode_ended(self, cause: str, reason: str | None, outcome_pending: bool) -> None:
        # Before the access layer tells the agent: from then on its exit is no failure.
        with self._lock:
            self._ended = True
        self._access.episode_ended(cause, reason, outcome_pending)

    # ---- the server's side ------------------------------------------------------------------

    def look(self, request):
        with self._lock:
            if request.after is not None and not self._looked:
                raise RequestInvalid(
                    "unknown_cursor", "no look was answered yet, so the first one names no cursor"
                )
            self._looked = True
        self._woken.set()
        return self._access.look(request)

    def __getattr__(self, name: str):
        return getattr(self._access, name)


def _exited(code: int) -> Invalidated:
    return Invalidated("agent", "agent_exited", f"the agent exited with code {code} before the end")
