"""Browser games as tide tasks: a static game bundle served in the sandbox and played in Chrome on
the lane's desktop, with its live state read and its clock driven over the Chrome DevTools
Protocol (CDP).

Two layers. The page and its clock: ``launch_chrome`` and ``open_page`` show any page in Chrome
with scripts that run before its own, and BrowserPage drives the page's clock under the token
clock (the frame clock, sandbox/browser/clock.py). A task whose page follows no convention of
tide's subclasses BrowserPage. On top of it, the gameAPI convention, BrowserGame:

A game page exposes ``window.gameAPI``: ``getState()`` returns, as schema 2.0,

    { status, is_actionable, terminal:{isTerminal,outcome,reason},
      game_state:{score, level, completion_progress, ...}, metrics:{primary_score, ...} }

and ``init``, ``reset`` and, for a game that loads held, ``activate`` start an episode. Every
document is seeded before its own scripts run (assets/benchmark_seed.js publishes the seed as
``window.__benchmarkSeed``); under the token clock the page's frames run on the browser clock
(``window.__benchmarkClock``, sandbox/browser/clock.py). The task's score is a dotted path into
the state and the target it must reach ([metadata.tide.browser_game], task_format.py).

A task package's adapter subclasses BrowserGame: it sets the game's attributes and implements
``evaluate_state``, and may add page scripts with ``install_page_extensions``.
"""

from __future__ import annotations

import json
import shlex
import time
from pathlib import Path

from tide.entity.config import task_seed
from tide.sandbox.apptainer import CHROME_LOCAL_ONLY, chrome_graphics_flags, graphics_mode
from tide.sandbox.browser.cdp import CDP_HOST, close_port
from tide.sandbox.browser.clock import (
    captured_frame_has_render_fence,
    cdp_advance_rendered_frame,
    cdp_eval,
    cdp_install_document_script,
    cdp_install_frame_clock,
    cdp_install_game_page_guard,
    cdp_key_event,
    cdp_navigate,
    cdp_pause_virtual_time,
    cdp_start_frame_clock,
    is_page_key,
)
from tide.sandbox.machine import Machine
from tide.tasks.contract import Task
from tide.tasks.progress import score_progress

_SEEDED_RANDOM_PATH = Path(__file__).resolve().parent / "assets" / "benchmark_seed.js"
_SEED_PLACEHOLDER = "__BENCHMARK_SEED__"


def seeded_random_source(seed):
    """benchmark_seed.js bound to ``seed``: the only source of randomness for game documents."""
    source = _SEEDED_RANDOM_PATH.read_text(encoding="utf-8")
    if source.count(_SEED_PLACEHOLDER) != 1:
        raise RuntimeError(f"{_SEEDED_RANDOM_PATH} must contain {_SEED_PLACEHOLDER} exactly once")
    return source.replace(_SEED_PLACEHOLDER, str(task_seed(seed)))


# The browser clock module installs deterministic frame scheduling and suppresses
# native dialogs that would block CDP state reads. Same-origin child frames share
# the parent clock; game-specific right-click handlers still receive their events.


def _root(task_id):
    return f"/home/user/games/{task_id}"


# Under a world tempo, with no GPU, a game's 2D canvas is drawn in the page's own process. Drawn
# through SwiftShader the page waits for the GPU process every few frames, and two 2D games that
# reach 2x this way stayed near 1.2x.
PACED_CPU_CHROME_ARGS = ("--disable-accelerated-2d-canvas",)


def _shell(machine, script):
    return machine.run(["bash", "-c", script])


def launch_chrome(machine: Machine, dbg_port, name, *, logical_time, extra_args=()):
    """Start Chrome, maximized, on the machine's desktop with remote debugging on ``dbg_port``,
    showing about:blank, after ending a Chrome left on that port. ``name`` names its profile and
    log under the machine's /tmp; ``logical_time`` adds the flags the token clock's frames need;
    ``extra_args`` are more Chrome flags, such as --kiosk. Chrome starts blank so that open_page
    registers its scripts before the page's first document exists."""
    # Discard a connection retained for the previous Chrome process before reusing this lane port.
    close_port(dbg_port)
    # Bracket the first character so pkill's pattern cannot match the cleanup shell itself.
    _shell(machine, f"pkill -f '[r]emote-debugging-port={dbg_port}' 2>/dev/null; true")
    # Do NOT use --disable-gpu: it disables WebGL entirely in the container, leaving WebGL games
    # black and forever `status=loading`. The configured backend is either deterministic
    # SwiftShader or the lane-visible NVIDIA GPU.
    # Chromium's aggregate --deterministic-mode also enables begin-frame-control.  That mode is
    # only externally drivable through HeadlessExperimental.beginFrame, which a headful X11 target
    # does not expose; enabling it here leaves game state advancing while the visible window keeps
    # its old surface.  Keep the deterministic subflags that are valid for headful Chrome and let
    # the compositor publish frames normally.
    deterministic = (
        "--run-all-compositor-stages-before-draw "
        "--disable-new-content-rendering-timeout "
        "--disable-threaded-animation --disable-threaded-scrolling "
        "--enable-surface-synchronization "
        if logical_time
        else ""
    )
    extra = "".join(f"{shlex.quote(arg)} " for arg in extra_args)
    _shell(
        machine,
        f"nohup google-chrome-stable --remote-debugging-port={dbg_port} --remote-allow-origins=* "
        f"--user-data-dir=/tmp/cdp_{name} --no-sandbox --no-first-run --no-default-browser-check "
        f"{chrome_graphics_flags()} --enable-webgl {deterministic}"
        f"--start-maximized {shlex.quote(CHROME_LOCAL_ONLY)} {extra}about:blank "
        f"</dev/null >/tmp/chrome_{name}.out 2>&1 &",
    )
    ready = _shell(
        machine,
        f"for i in $(seq 1 40); do curl -sf http://{CDP_HOST}:{dbg_port}/json >/dev/null 2>&1 "
        f"&& exit 0; sleep 0.5; done; exit 1",
    )
    if ready.returncode != 0:
        detail = _shell(machine, f"tail -n 30 /tmp/chrome_{shlex.quote(name)}.out").stdout
        raise RuntimeError(f"Chrome CDP did not start for {name}: {detail[-800:]}")


def open_page(dbg_port, url, *, logical_time, document_scripts=()):
    """Load ``url`` in the Chrome launch_chrome started, with ``document_scripts`` and, under the
    token clock (``logical_time``), the frame clock running in each of its documents before the
    document's own scripts; then disarm its context menu and native dialogs."""
    for source in document_scripts:
        cdp_install_document_script(dbg_port, source)
    if logical_time:
        cdp_install_frame_clock(dbg_port, url)
    else:
        cdp_navigate(dbg_port, url)
    cdp_install_game_page_guard(dbg_port)


def serve_and_launch(
    machine: Machine,
    task_id,
    http_port,
    dbg_port,
    host_game_dir,
    *,
    seed,
    url_suffix="",
    logical_time=False,
    chrome_args=(),
):
    """Copy the pinned game bundle in, serve it, and open it in Chrome (maximized) with remote
    debugging. `url_suffix` (e.g. "?level=1", "?level=infinite") is appended to the
    served URL for games whose start mode/level is selected via the query/hash. Every document is
    seeded with `seed` before its own scripts run (assets/benchmark_seed.js). `chrome_args` are
    launch_chrome's extra_args. Returns None — Chrome already shows the game, so the harness must
    NOT reopen a browser."""
    root = _root(task_id)
    _shell(machine, f"pkill -f '[h]ttp.server {http_port}' 2>/dev/null; true")
    _shell(machine, f"rm -rf {shlex.quote(root)}; mkdir -p {shlex.quote(root)}")
    machine.put(host_game_dir, root)
    _shell(
        machine,
        f"cd {shlex.quote(root)}; nohup python3 -m http.server {http_port} --bind 127.0.0.1 "
        f"</dev/null >/tmp/game_{task_id}.out 2>&1 &",
    )
    _shell(
        machine,
        f"for i in $(seq 1 30); do curl -sf localhost:{http_port}/ >/dev/null 2>&1 && exit 0; "
        "sleep 0.5; done",
    )
    launch_chrome(machine, dbg_port, task_id, logical_time=logical_time, extra_args=chrome_args)
    open_page(
        dbg_port,
        f"http://localhost:{http_port}/{url_suffix}",
        logical_time=logical_time,
        document_scripts=(seeded_random_source(seed),),
    )


# The page scripts below are %-formatted (noqa: UP031), which leaves their braces as written.
# Read the read-only observation shim as JSON (null until the shim is loaded/initialised).
_GET_STATE = (
    "JSON.stringify((window.gameAPI && window.gameAPI.getState) ? window.gameAPI.getState() : null)"
)
# Release a deferred loader (deferred_start games start their countdown/launch here, not on load).
_ACTIVATE = "window.gameAPI&&window.gameAPI.activate?window.gameAPI.activate():null"


def _dig(state, path):
    """Follow a dotted path (e.g. 'game_state.level', 'metrics.kills') into the state dict."""
    cur = state
    for k in path.split("."):
        if not isinstance(cur, dict):
            return None
        cur = cur.get(k)
    return cur


class BrowserPage(Task):
    """A task played on a page in the Chrome that launch_chrome started, its debugger on
    ``dbg_port``: under the token clock the page's virtual time is frozen between advances and
    its animation frames run on the frame clock's 60 Hz grid."""

    dbg_port: int
    animation_fps = 60.0

    def freeze_token_clock(self):
        """Under the token clock, freeze the page's virtual time and run its animation frames on
        the frame clock, without marking the logical clock active; on the wall clock, nothing.
        activate_clock() calls it. A subclass calls it again once a reset has loaded a new
        document (a reload, a navigation) and the page is ready, before the first observation, so
        that no wall time moves the new page. On a page already frozen it leaves the page as it
        is."""
        if self.clock_snapshot()["mode"] != "token":
            return None
        cdp_pause_virtual_time(self.dbg_port)
        self._last_clock_advance = cdp_start_frame_clock(self.dbg_port)
        return self._last_clock_advance

    def activate_clock(self):
        """Under the token clock, take ownership of the page's time."""
        snapshot = super().activate_clock()
        if snapshot["mode"] == "token":
            self.freeze_token_clock()
        return self.clock_snapshot()

    def advance_clock(self, frames: float = 1, key_events=()):
        """Advance the token clock; ``key_events`` carry ``at_frames`` offsets into the advance."""
        before = self.clock_snapshot()
        if before["mode"] == "token" and (frames or key_events):
            fps = float(before["fps"])
            scheduled = [
                {**event, "at_seconds": float(event["at_frames"]) / fps}
                for event in (key_events or ())
            ]
            self._last_clock_advance = cdp_advance_rendered_frame(
                self.dbg_port,
                frames / fps,
                key_events=scheduled,
            )
            if not self._last_clock_advance.get("compositor_committed"):
                raise RuntimeError("browser frame advanced without a compositor commit")
        return super().advance_clock(frames)

    def pace_clock(self, frames: float):
        """Advance as advance_clock does and leave the browser to show the frames when it draws
        next, without the render fence: the pacer's step under a world tempo."""
        fps = float(self.clock_snapshot()["fps"])
        self._last_clock_advance = cdp_advance_rendered_frame(
            self.dbg_port, frames / fps, fence=False
        )
        return super().advance_clock(frames)

    def render_current_frame(self):
        """Commit the current page surface without moving simulated browser time."""
        before = self.clock_snapshot()
        if before["mode"] == "token":
            self._last_clock_advance = cdp_advance_rendered_frame(self.dbg_port, 0.0)
            if not self._last_clock_advance.get("compositor_committed"):
                raise RuntimeError("browser frame rendered without a compositor commit")
        return self.clock_snapshot()

    def captured_frame_is_current(self, screenshot: bytes) -> bool:
        """Return whether a desktop capture contains the latest post-step render fence.

        The CDP compositor barrier proves the page surface is current; this second check closes
        the remaining compositor-to-X11 gap so the exact desktop image handed to the model cannot
        still be the prior frame.
        """
        fence = (getattr(self, "_last_clock_advance", {}) or {}).get("render_fence")
        return captured_frame_has_render_fence(screenshot, fence)

    def holds_clock_key(self, key: str) -> bool:
        return is_page_key(key)

    def clock_key_event(self, event_type: str, key: str, auto_repeat=False, held_modifiers=()):
        """Dispatch a key without sleeping so it can remain held across virtual frames."""
        if event_type not in {"keyDown", "keyUp"}:
            raise ValueError("event_type must be keyDown or keyUp")
        return cdp_key_event(
            self.dbg_port,
            event_type,
            key,
            auto_repeat=auto_repeat,
            held_modifiers=held_modifiers,
        )


class BrowserGame(BrowserPage):
    """One browser game as a streaming task: it auto-stops at the game's own terminal or at its
    target (episode_over -> GuestEnv.stop_check)."""

    # Base ports from [metadata.tide.browser_game], offset for the lane
    # (sandbox/lane.py isolated_task_port).
    http_port: int
    game_dir: str  # the game bundle on the host, served from the sandbox
    score_field = "metrics.primary_score"  # dotted path into gameAPI.getState()
    target_score = 1.0
    url_suffix = ""  # optional "?level=1" / "?level=infinite" the game needs to start in mode
    deferred_start = False
    # Progress accounting (reset per run in provision()): the first score seen and
    # the peak score seen, so partial progress survives a mid-run score drop/reset.
    _score_start = None
    _score_best = None

    @property
    def page_target_hint(self) -> str:
        """The game's page is served on its own port."""
        return f"localhost:{self.http_port}"

    # ---- hooks of the task package's adapter ---------------------------------
    def install_page_extensions(self):
        """Add the package's scripts to the game page, once Chrome shows it and again after each
        reset, which may reload the document."""

    def evaluate_state(self, st, saved_start=None, saved_best=None) -> dict:
        """Score the game state ``st`` with the first and peak scores sampled so far; the result's
        ``target_reached`` ends the episode early (episode_over)."""
        raise NotImplementedError

    def activate_clock(self):
        """Under the token clock, release any deferred loader and take ownership of game time.

        The wall clock releases the loader in start_episode(), after every setup step.
        """
        clock_mode = (getattr(self, "_clock_config", {}) or {}).get("mode")
        if self.deferred_start and clock_mode == "token":
            cdp_eval(self.dbg_port, _ACTIVATE)
        return super().activate_clock()

    # ---- live state (read-only) --------------------------------------------
    def _state(self):
        raw = cdp_eval(self.dbg_port, _GET_STATE)
        if isinstance(raw, str):
            try:
                return json.loads(raw)
            except ValueError:
                return None
        return raw if isinstance(raw, dict) else None

    def provision(self):
        # Fresh progress accounting for this run (score_start/score_best; the
        # instance is reused across runs, so reset the peaks here at the start of each run).
        self._score_start = None
        self._score_best = None
        # Serve the bundle + open it in Chrome (serve_and_launch returns None: Chrome
        # already shows the game, so the harness must NOT reopen a browser).
        serve_and_launch(
            self.machine,
            self.task_id,
            self.http_port,
            self.dbg_port,
            self.game_dir,
            seed=self.seed,
            url_suffix=self.url_suffix or "",
            logical_time=(getattr(self, "_clock_config", {}) or {}).get("mode") == "token",
            chrome_args=(
                PACED_CPU_CHROME_ARGS if self.tempo is not None and graphics_mode() == "cpu" else ()
            ),
        )
        self.install_page_extensions()
        # Wait for the game_api.js shim, then call its init() once. The fresh, deterministic
        # episode is started later by reset_episode() (which the runner calls right before the
        # agent loop, so the baseline is sampled AFTER model warmup and pre-agent
        # auto-progression is excluded).
        for _ in range(40):
            if cdp_eval(
                self.dbg_port, "typeof window.gameAPI!=='undefined' && !!window.gameAPI.getState"
            ):
                cdp_eval(
                    self.dbg_port,
                    "try{window.gameAPI.init&&window.gameAPI.init({seed:%d})}catch(e){}"  # noqa: UP031
                    % self.seed,
                )
                break
            time.sleep(0.5)

    # ---- fresh-episode start + baseline pinning ----------------------------
    def reset_episode(self):
        """Start a FRESH, deterministic episode and pin the baseline score NOW.

        Called by the runner right before the agent loop (i.e. AFTER the container/model warmup),
        so the score the agent must beat is sampled from a freshly-restarted game rather than from a
        game that has been auto-running (uninstructed) during the seconds of model load + the 5s
        provisioning sleep. We call the shim's init() then reset() (the restart), wait for the game
        to become actionable again, then sample score_start/score_best from the fresh state.
        Failure to restore the page or its logical clock is an environment error; score sampling
        itself remains best-effort.
        """
        seed = self.seed
        # Fallback scored origin for a backend that cannot hold its episode (see start_episode).
        self._reset_started_at = time.time()
        js = (
            "(async function(){try{"  # noqa: UP031
            "if(window.gameAPI&&window.gameAPI.init){await window.gameAPI.init({seed:%d});}"
            "if(window.gameAPI&&window.gameAPI.reset){await window.gameAPI.reset({seed:%d});}"
            "return 'ok';}catch(e){return 'err:'+String(e);}})()" % (seed, seed)
        )
        # A reset that reloads the page can end the call; the wait for the game API below decides.
        try:
            cdp_eval(self.dbg_port, js)
        except Exception:  # noqa: BLE001, S110
            pass
        # A reset() may fall back to window.location.reload(); wait for the game API to come back.
        game_api_ready = False
        for _ in range(40):
            if cdp_eval(
                self.dbg_port, "typeof window.gameAPI!=='undefined' && !!window.gameAPI.getState"
            ):
                game_api_ready = True
                break
            time.sleep(0.5)
        if not game_api_ready:
            raise RuntimeError("game API did not return after episode reset")

        # The persistent CDP target normally carries the new-document registrations (seeded random
        # and, under the token clock, the frame clock) across reloads. If Chrome replaced the target
        # or lost a registration, reinstall them by navigating once more. This page load is itself
        # a clean episode, so do not call reset() again and trigger another uninstrumented reload.
        page_scripts_reinstalled = False
        clock_mode = (getattr(self, "_clock_config", {}) or {}).get("mode")
        seed_lost = not cdp_eval(self.dbg_port, "Number.isInteger(window.__benchmarkSeed)")
        clock_lost = clock_mode == "token" and not cdp_eval(
            self.dbg_port, "typeof window.__benchmarkClock !== 'undefined'"
        )
        if seed_lost or clock_lost:
            game_url = f"http://localhost:{self.http_port}/{self.url_suffix or ''}"
            cdp_install_document_script(
                self.dbg_port,
                seeded_random_source(self.seed),
                url=None if clock_mode == "token" else game_url,
            )
            if clock_mode == "token":
                cdp_install_frame_clock(self.dbg_port, game_url)
            page_scripts_reinstalled = True
            game_api_ready = False
            for _ in range(40):
                if cdp_eval(
                    self.dbg_port,
                    "typeof window.gameAPI!=='undefined' && !!window.gameAPI.getState",
                ):
                    game_api_ready = True
                    break
                time.sleep(0.5)
            if not game_api_ready:
                raise RuntimeError("game API did not return after page-script reinstallation")
            # Re-seed the observation wrapper's episode bookkeeping without restarting/reloading
            # the freshly navigated game document.
            cdp_eval(
                self.dbg_port,
                "try{window.gameAPI.init&&window.gameAPI.init({seed:%d})}catch(e){}" % seed,  # noqa: UP031
            )
        # Give the fresh episode a moment to become actionable (score at/near its start value). In
        # token-clock mode, freeze virtual time and take ownership of RAF immediately when that
        # state is observed. Baseline reads, page extensions, and later model/provider setup
        # must not consume an auto-running game's episode in physical time.
        token_clock_frozen = False
        for _ in range(16):
            st = self._state()
            if st and (
                _dig(st, "is_actionable") is True or _dig(st, "status") in ("playing", "ready")
            ):
                if clock_mode == "token":
                    self.freeze_token_clock()
                    token_clock_frozen = True
                break
            time.sleep(0.25)
        # Preserve the token-clock invariant even for a malformed/non-actionable state. The
        # caller can diagnose that state from the returned baseline without allowing more drift.
        if clock_mode == "token" and not token_clock_frozen:
            self.freeze_token_clock()
        # Some shim reset implementations reload the document, which removes the provision-
        # time page extensions. Reinstall them on the fresh, now-frozen page before the first
        # observation.
        self.install_page_extensions()
        # Pin the baseline as the MINIMUM score over a short rapid burst right after reset. A freshly
        # restarted game is at its score floor (≈0) immediately after reset. Under the token clock,
        # every read now observes that same frozen instant; under the wall clock, taking the minimum
        # still captures the floor closest to the true fresh start.
        self._score_start = None
        self._score_best = None
        floor = None
        # A held (deferred_start) episode cannot move, so its burst costs no episode time. A
        # wall-clock game that runs during reset takes one read so setup stays short.
        burst = 1 if clock_mode != "token" and not self.deferred_start else 10
        for index in range(burst):
            st = self._state() or {}
            v = self._numeric_score(st)
            if v is not None:
                floor = v if floor is None else min(floor, v)
            if index + 1 < burst:
                time.sleep(0.12)
        if floor is not None:
            self._score_start = floor
            self._score_best = floor
        st = self._state() or {}
        # A token clock that is already active owns game time, so releasing the reloaded loader
        # here advances nothing. Wall-clock episodes stay held until start_episode().
        if (
            self.deferred_start
            and clock_mode == "token"
            and (getattr(self, "_clock_config", None) or {}).get("active")
        ):
            cdp_eval(self.dbg_port, _ACTIVATE)
        # benchmark_seed.js publishes the seed driving the page as window.__benchmarkSeed. A missing
        # value means the registration was lost and the game is drawing native randomness.
        applied = cdp_eval(
            self.dbg_port,
            "Number.isInteger(window.__benchmarkSeed) ? window.__benchmarkSeed : null",
        )
        if applied != self.seed:
            raise RuntimeError(f"game applied seed {applied!r}, expected {self.seed}")
        self.applied_seed = applied
        return {
            "seed": self.seed,
            "applied_seed": applied,
            "score_start": self._score_start,
            "score_best": self._score_best,
            "status": _dig(st, "status"),
            "is_actionable": _dig(st, "is_actionable"),
            "page_scripts_reinstalled": page_scripts_reinstalled,
        }

    def start_episode(self):
        """Release the held wall-clock episode once all framework setup is complete.

        The origin is taken before the release, so the game's own start sequence (title key press,
        launch countdown) counts against the agent and never in its favour. The first observation
        is captured only after the game reports an actionable state.
        """
        if (getattr(self, "_clock_config", {}) or {}).get("mode") == "token":
            return super().start_episode()
        if not self.deferred_start:
            return {
                "clock_origin": getattr(self, "_reset_started_at", None) or time.time(),
                "start_hold": False,
            }
        origin = time.time()
        cdp_eval(self.dbg_port, _ACTIVATE)
        actionable = False
        deadline = origin + 5.0
        while time.time() < deadline:
            st = self._state() or {}
            if _dig(st, "is_actionable") is True or _dig(st, "status") == "playing":
                actionable = True
                break
            time.sleep(0.02)
        if not actionable:
            raise RuntimeError("held game did not become actionable after start_episode()")
        return {
            "clock_origin": origin,
            "start_hold": True,
            "release_latency_s": round(time.time() - origin, 3),
        }

    # ---- progress accounting -----------------------------------------------
    def _numeric_score(self, st):
        """The game's current numeric score (score_field dotted-path), or None if absent/non-numeric."""
        try:
            return float(_dig(st or {}, self.score_field))
        except (TypeError, ValueError):
            return None

    def _sample(self, st):
        """Fold one live state read into score_start (first seen) / score_best (peak)."""
        val = self._numeric_score(st)
        if val is None:
            return
        if self._score_start is None:
            self._score_start = val
        self._score_best = val if self._score_best is None else max(self._score_best, val)

    def evaluation_snapshot(self):
        """Freeze every scorer input immediately when model inference ends."""
        st = self._state() or {}
        self._sample(st)
        return {
            "kind": "browser_game",
            "state": st,
            "score_start": self._score_start,
            "score_best": self._score_best,
            "score_field": self.score_field,
            "target_score": self.target_score,
        }

    def evaluate_snapshot(self, snapshot):
        first, best = snapshot.get("score_start"), snapshot.get("score_best")
        evaluation = self.evaluate_state(snapshot.get("state") or {}, first, best)
        # evaluate_state's own progress stands, None among it (tasks/progress.py).
        return {"progress": score_progress(first, best, self.target_score), **evaluation}

    def episode_over(self):
        # Auto-stop the instant the game reports it is decided (won or lost) OR the benchmark target
        # is reached. This is polled continuously by the runner (GuestEnv.stop_check), so it doubles
        # as the progress sampler — one live read feeds the terminal check, the target check and
        # score_best (no extra CDP calls).
        st = self._state()
        if not st:
            raise RuntimeError("game state backend returned no state")
        self._sample(st)
        if _dig(st, "terminal.isTerminal") is True:
            return True
        # Success contract parity: a game whose score reaches `target` should end NOW rather than
        # keep running until the wall clock (some games continue past the target, and their score
        # could drift back below target before the final read). Reuse the same target_reached logic
        # evaluate_snapshot() uses, against the peak sampled so far.
        ev = self.evaluate_state(st, self._score_start, self._score_best)
        return bool(ev.get("target_reached"))
