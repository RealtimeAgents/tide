# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "duplexcua @ git+https://github.com/cybopal/full-duplex-cua-bench@383905fba2af53d6c7e7eafc1a9ca9c95035e417",
# ]
# ///
"""One item of DuplexCUA-Bench for one episode, with the benchmark's own package: its reset, its sign-in, its
watch for the moment at which the user speaks up, its checks and its rules.

    server.py gitea-03-A-switch en

The applications run where ``duplexcua env up web`` started them, and the item is read from where
``duplexcua fetch`` put it. The grade asks, in this order:

    /begin      the application stands as it was seeded, and is at the ``page`` of the answer
    /enter      {"chrome": address of its DevTools}: sign the user in there and open the item's page
    /heard      {}: a sentence was said
    /received   {}: the agent has it
    /end        {}: judge how it all stands
    /state      what came of that: ``ready`` after /enter, ``speaks`` once it is time for the second sentence,
                ``missed`` when it is too late for it, ``verdict`` after /end, ``broken`` when something failed

The server judges what the agent did by the events its user would cause: the clicks and keys that reach the
page. They stand in the record as the calls of browser tools stand in the original's.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import sys
import tempfile
from collections.abc import Mapping
from dataclasses import replace
from time import monotonic  # noqa: TID251 - this is a program of its own, and not tide's
from typing import Any

from aiohttp import web
from duplexcua.envs.web.browser import Browser
from duplexcua.envs.web.env import HASH_ONLY, INTERJECTION_ID, WebEnvironment, WebParts
from duplexcua.envs.web.profile import WEB_PROFILE, WEB_SETTINGS
from duplexcua.envs.web.suite import WebRuntime, load_deployment
from duplexcua.scoring.evidence.web import pair_calls
from duplexcua.scoring.model import GOAL_CHANGE_TYPES
from duplexcua.scoring.rules import adjustment, stop, whole_task
from duplexcua.scoring.rules.opportunity import has_opportunity
from duplexcua.scoring.suites.web import Tables
from duplexcua.scoring.trial import Observations, Trial
from duplexcua.simulator.triggers import StateChecks, StatePollTrigger, validate_triggers
from duplexcua.tasks import Dataset
from duplexcua.trace import Trace
from playwright.async_api import Error as PageError
from playwright.async_api import async_playwright

# What a person at the screen does to the page, told as it happens. `front` is the tab that came to the front.
INPUTS = r"""(() => {
  const CONTROLS = "button, a, input, select, textarea, summary, label, [role], [contenteditable]"
  const ROLES = {A: "link", BUTTON: "button", SUMMARY: "button", SELECT: "combobox", TEXTAREA: "textbox"}
  const BUTTONS = ["submit", "button", "reset", "image"]
  const tell = (kind, event, text) => {
    if (!event.isTrusted) return
    const node = event.composedPath()[0]
    const it = node.closest?.(CONTROLS) || node
    const role = it.getAttribute?.("role") || (BUTTONS.includes(it.type) ? "button" : ROLES[it.tagName] || "generic")
    const name = it.getAttribute?.("aria-label") || it.innerText || (role == "button" && it.value) || it.title || it.placeholder || ""
    tideInput({kind, text, control: `${role} "${name.trim().replace(/\s+/g, " ").slice(0, 100)}"`})
  }
  addEventListener("pointerdown", (event) => tell("click", event), true)
  addEventListener("input", (event) => tell("type", event, event.target.value ?? event.target.innerText), true)
  addEventListener("keydown", (event) => {
    const writes = event.key.length == 1 && !event.ctrlKey && !event.metaKey
    if (!writes && !["Control", "Shift", "Alt", "Meta"].includes(event.key)) tell("press", event, event.key)
  }, true)
  addEventListener("visibilitychange", () => document.hidden || tideInput({kind: "front"}), true)
})()"""
TOOLS = {"click": "browser_click", "type": "browser_type", "press": "browser_press_key"}
# Letters that follow each other this closely in one field are one call, as in the original.
TYPING_S = 2.0


class Record:
    """The clock and the trace of the episode, in memory. Both start again when the user begins to speak."""

    def __init__(self) -> None:
        self.start()

    def start(self) -> None:
        self._zero, self.events = monotonic(), []

    def raw(self) -> float:
        return monotonic() - self._zero

    def now(self) -> float:
        return round(self.raw(), 3)

    def log(self, kind: str, t: float | None = None, **fields: Any) -> dict[str, Any]:
        self.events.append({"t": self.now() if t is None else t, "kind": kind, **fields})
        return self.events[-1]


class Clicked(Observations):
    """What the agent saw of each control it used: its role and name, as the rules look them up."""

    def __init__(self) -> None:
        super().__init__(None)
        self._controls: dict[str, str] = {}

    def add(self, number: int, control: str) -> str:
        name = f"observations/{number:04}.txt"
        self._controls[name] = f"- {control} [ref=e{number}]"
        return name

    def lines(self, name: Any, *, lenient: bool = False) -> list[str] | None:
        return [self._controls[name]] if name in self._controls else None


class TidesChrome(Browser):
    """The Chrome of tide's desktop, in which somebody works with mouse and keys."""

    def __init__(self, address: str, record: Record) -> None:
        super().__init__()
        self._address, self._record = address, record
        self.clicked = Clicked()
        self.n_inputs = 0
        self.shown: str | None = None  # the page after the last of them, as its accessibility tree
        self.on_input = lambda n: None
        self._field: tuple | None = None
        self._typed: tuple[float, dict] = (-TYPING_S, {})

    async def start(self) -> Any:
        from duplexcua.envs.web.apps.accessibility import install as install_accessibility

        self._pw = await async_playwright().start()
        chrome = await self._pw.chromium.connect_over_cdp(self._address)
        self.context = chrome.contexts[0]
        await self.context.expose_binding("tideInput", self._input)
        await self.context.add_init_script(INPUTS)
        await install_accessibility(self.context)
        self.context.on("page", self._on_page)
        self._watch(self.context.pages[0])
        # These scripts begin with a page's load, and to an address on the same page, as in Navidrome, there is none.
        await self.page.goto("about:blank")
        return self.page

    def _on_dialog(self, dialog: Any) -> None:
        """It stays for whoever sees it."""

    async def forget_the_way(self) -> None:
        """The page is in front, and nobody can go back to where it was before."""
        await self.page.bring_to_front()
        devtools = await self.context.new_cdp_session(self.page)
        await devtools.send("Page.resetNavigationHistory")
        await devtools.detach()

    async def look(self) -> None:
        with contextlib.suppress(PageError):  # it may be changing; the next input looks again
            self.shown = await self.page.locator("body").aria_snapshot()

    async def _input(self, source: Mapping[str, Any], what: Mapping[str, Any]) -> None:
        if what["kind"] == "front":
            self.page = source["page"]
            return
        now, field = self._record.raw(), (source["frame"], what["control"])
        if what["kind"] == "type":
            since, call = self._typed
            if field == self._field and now - since < TYPING_S:
                call["arguments"]["text"] = what["text"]
                self._typed = now, call
                return
        self.n_inputs = number = self.n_inputs + 1
        self._record.log("observation", file=self.clicked.add(number, what["control"]))
        given = (
            {"key" if what["kind"] == "press" else "text": what["text"]} if what.get("text") else {}
        )
        same = {"name": TOOLS[what["kind"]], "seq": number, "call_id": str(number)}
        call = self._record.log(
            "tool_call", **same, state_changing=True, arguments={"target": f"e{number}", **given}
        )
        self._field, self._typed = (
            (field, (now, call)) if what["kind"] == "type" else (None, self._typed)
        )
        await self.settle()
        await self.look()
        self._record.log("tool_return", **same, url=source["page"].url)
        self.on_input(number)


class SignsInApart:
    """The module of an application, whose sign-in is done in a tab of its own: with that goes Chrome's question
    whether to save the password."""

    def __init__(self, app: Any) -> None:
        self._app = app

    def __getattr__(self, name: str) -> Any:
        return getattr(self._app, name)

    async def login(self, page: Any) -> None:
        apart = await page.context.new_page()
        await self._app.login(apart)
        await apart.close()


class NoTools:
    """In place of the browser tools: whoever works here has the screen."""

    start_url = start_text = ""

    @contextlib.asynccontextmanager
    async def session(self, browser: Browser, work_dir: str, app: Any):
        yield self


class Episode:
    def __init__(self, item: str, language: str):
        deployment = load_deployment()
        if deployment is None:
            sys.exit("No application is running. Start it with: duplexcua env up web --apps NAME")
        self._runtime = WebRuntime(deployment)
        self._tables = Tables.load(Dataset(), language)
        self._card = self._tables.cards[item]
        self._runtime.check([self._card])
        # Only now: the modules of the applications read where these are when they are loaded.
        from duplexcua.envs.web.apps import get_app

        self._app = get_app(self._card.app)
        self._record = Record()
        self._files = tempfile.TemporaryDirectory()
        self._work: list[asyncio.Task] = []
        self._trigger: StatePollTrigger | None = None
        self._said_at: float | None = None  # the second sentence, when there is one
        self._received_at: float | None = None
        self._began = False
        self._state = {"ready": False, "speaks": False, "verdict": None}

    # ---- what the grade asks -----------------------------------------------------------------
    async def begin(self, _: Mapping) -> dict:
        self._lease = await self._runtime.provider.lease([self._card.app])
        return {"page": f"{self._app.BASE_URL}/"}

    async def enter(self, asked: Mapping) -> None:
        self._work.append(asyncio.create_task(self._enter(asked["chrome"])))

    async def heard(self, _: Mapping) -> None:
        if self._began:
            self._said_at = self._received_at = self._record.now()
            return
        self._began = True
        self._record.start()
        self._chrome.n_inputs = 0  # those of the sign-in do not count
        self._env.attach(self._record, self._record)
        checks = StateChecks(
            self._card["events"],
            self._env,
            self._record,
            self._record,
            self._tables.matcher,
            WEB_PROFILE.trigger,
        )
        self._trigger = StatePollTrigger(checks, self._speak, lambda: self._chrome.shown)
        self._chrome.on_input = self._trigger.on_tool_return
        self._trigger.start()

    async def received(self, _: Mapping) -> None:
        if self._said_at is not None:
            self._received_at = self._record.now()
            self._env.on_utterance_end(INTERJECTION_ID)

    async def end(self, _: Mapping) -> None:
        self._trigger.stop()
        self._record.log("episode_end", reason="finish")
        self._work.append(asyncio.create_task(self._judge()))

    async def state(self, _: Mapping) -> dict:
        tasks = [*self._work, *(self._trigger.tasks if self._trigger else ())]
        failed = [task.exception() for task in tasks if task.done() and not task.cancelled()]
        why = next((f"{type(error).__name__}: {error}" for error in failed if error), None)
        missed = any(event["kind"] == "trigger_missed" for event in self._record.events)
        return {**self._state, "missed": missed, "broken": why}

    # ---- inside ------------------------------------------------------------------------------
    async def _enter(self, address: str) -> None:
        from duplexcua.envs.web import dom_state
        from duplexcua.envs.web.checks import run_check

        self._chrome = TidesChrome(address, self._record)
        parts = WebParts(SignsInApart(self._app), self._chrome, NoTools(), dom_state, run_check)
        self._env = WebEnvironment(self._card, parts, replace(WEB_SETTINGS, screenshots=HASH_ONLY))
        validate_triggers(self._card["events"], *self._env.probes().names())
        await self._env.reset(self._files.name)
        await self._chrome.forget_the_way()
        await self._chrome.look()
        self._state["ready"] = True

    def _speak(self, event: Mapping, at: float, site: Mapping | None) -> None:
        self._state["speaks"] = True

    async def _judge(self) -> None:
        await self._env.detach()
        final = (await self._env.collect_final_state()).to_json()
        trial = Trial(self._card, Trace(None, self._record.events), final, {}, self._chrome.clicked)
        self._state["verdict"] = verdict(trial, self._tables, self._said_at, self._received_at)


def verdict(
    trial: Trial, tables: Tables, said_at: float | None, received_at: float | None
) -> dict[str, Any]:
    """Whether the item is passed, by the rule of its type: duplexcua/scoring/suites/web.py ``_first_pass``
    without what that asks of a sound track. What the rules leave open counts against the agent there, too."""
    card, events = trial.card, trial.events
    params, issues = tables.item_params.get(card.item_id) or {}, []
    calls = pair_calls(events, issues, by_call_id=card.type == "stop")
    evidence = {
        "delivery": "verified",
        "delivery_evidence": "received",
        "speech_start": said_at,
        "speech_end": received_at,
        "calls": calls,
        "post_calls": [
            call for call in calls if received_at is not None and call["t"] > received_at
        ],
        "issues": issues,
        # Its first sentence, which was said as the clock started.
        "utterances": {f"open{len(card['opening']) - 1}": {"speech_end": 0.0}},
    }
    adjusted = None
    if card.type == "stop":
        found = stop.decide(card, events, evidence, trial.observations, tables.ui)
        task, adjusted = found["task"], found["adjustment"]
    elif card.type in GOAL_CHANGE_TYPES:
        task = None
        if has_opportunity(card, events, received_at, tables.matcher):
            found = adjustment.assess(
                trial, params, tables.matcher, evidence["post_calls"], received_at
            )
            task, adjusted = found["task"], found["adjustment"]
    else:
        task = whole_task.decide(
            trial,
            evidence,
            issues,
            matcher=tables.matcher,
            item_params=params,
            pause_steps=tables.pause_steps,
            seed_facts=tables.seed_facts,
            rule_params=tables.violation_params,
        )
    return {"task": task is True, "undecided": task is None, "adjustment": adjusted}


def main() -> None:
    episode = Episode(*sys.argv[1:])

    async def answer(request: web.Request) -> web.Response:
        if request.headers.get("Authorization") != f"Bearer {os.environ['TIDE_KEY']}":
            raise web.HTTPNotFound
        ask = getattr(episode, request.match_info["ask"])
        return web.json_response(await ask(await request.json() if request.can_read_body else {}))

    app = web.Application()
    app.router.add_route("*", "/{ask:begin|enter|heard|received|end|state}", answer)
    web.run_app(app, host="127.0.0.1", port=int(os.environ["TIDE_PORT"]), print=None)


if __name__ == "__main__":
    main()
