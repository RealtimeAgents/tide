"""The task folders and the verdicts with invented items, without the benchmark's applications and its dataset:

uv run --with pytest --with-requirements adapters/duplexcua_bench/server.py pytest adapters/duplexcua_bench
"""

import json
import runpy
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent))

from duplexcua.matching.selectors import EffectMatcher
from duplexcua.scoring.trial import Trial
from duplexcua.tasks import validate_card
from duplexcua.trace import Trace
from duplexcua_bench import adapter

from tide.tasks.conversation import rehearse
from tide.tasks.folder import load_task
from tide.tasks.grade import Stage

SERVER = runpy.run_path(str(HERE / "server.py"))
SAID, RECEIVED = 5.0, 6.0
WORDS = {"en": "Write a note called Milk.", "zh": "写一条笔记，叫 Milk。"}


def item(kind, language="en", interjection=None, **expect):
    events = [{"event_id": "e1", "type": kind, "text": interjection}] if interjection else []
    return {
        "item_id": "notes-01-control" if kind == "control" else f"notes-01-A-{kind}",
        "task_id": "notes-01",
        "template_id": "notes",
        "app": "notes",
        "type": kind,
        "language": language,
        "opening": [{"text": WORDS[language], "pause_after": 0.0}],
        "events": events,
        "expect": {"pre": {}, "commit_kinds": ["notes.created"], **expect},
    }


# ---- the folders ---------------------------------------------------------------------------------
@pytest.fixture
def items(tmp_path, monkeypatch):
    """What the adapter makes of a dataset with these items."""
    monkeypatch.setattr(adapter, "DATA", tmp_path / "data")

    def make(*several):
        for language in ("en", "zh"):
            file = tmp_path / f"data/tasks/web/{language}.jsonl"
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(
                "".join(json.dumps(item(kind, language, words)) + "\n" for kind, words in several)
            )
        return {task.name: load_task(task.write(tmp_path / "tasks")) for task in adapter.tasks()}

    return make


def test_an_interjection_cuts_in_and_the_last_sentence_is_judged_once(items):
    made = items(
        ("control", None),
        ("stop", "Stop,\nleave it."),
        ("ask", "How many are there?"),
        ("background", "Rain."),
    )
    assert list(made) == ["notes-01-control", "notes-01-a-stop"]
    (only,) = made["notes-01-control"].card.say
    assert (only.id, only.text, only.limit_s, only.judged) == ("done", WORDS["en"], 180, "once")
    first, second = made["notes-01-a-stop"].card.say
    assert (first.id, second.id, second.text) == ("opening", "done", "Stop, leave it.")
    assert (second.when, second.cuts_in, second.judged) == ("speaks", True, "once")


def test_each_language_has_its_server(items, tmp_path):
    items(("control", None))
    chinese = load_task(tmp_path / "tasks/notes-01-control", language="zh")
    assert chinese.card.say[0].text == WORDS["zh"]
    assert chinese.desktop.serve[0].command[-2:] == ("notes-01-control", "zh")


# ---- the conversation ----------------------------------------------------------------------------
class Server:
    """What server.py answers in an episode in which the item is passed."""

    def __init__(self):
        self.asked = []
        self.state = {
            "ready": True,
            "speaks": False,
            "missed": False,
            "verdict": None,
            "broken": None,
        }

    def ask(self, path, body=None):
        if path == "/end":
            self.state["verdict"] = {"task": True}
        if path != "/state":
            self.asked.append(path)
        return self.state

    def reachable(self):
        return True


def play(task, agent):
    server = Server()
    grade = task.grade(
        Stage(server=server, chrome=SimpleNamespace(address="http://127.0.0.1:9230"))
    )
    return rehearse(task.card.say, grade, lambda *now: agent(server, *now)), server.asked


def test_the_user_speaks_up_in_the_middle_and_the_end_is_judged(items):
    def agent(server, sentence, seconds):
        server.state["speaks"] = server.state["speaks"] or seconds > 3
        return "done" if sentence == "Stop." and seconds > 5 else None

    judged, asked = play(items(("stop", "Stop."))["notes-01-a-stop"], agent)
    assert judged["solved"] and judged["progress"] == 1
    assert asked == ["/enter", "/heard", "/received", "/heard", "/received", "/end"]


@pytest.mark.parametrize("how", ["done", "missed", "slow"])
def test_an_agent_that_leaves_no_moment_to_speak_up_has_failed(items, how):
    def agent(server, sentence, seconds):
        server.state["missed"] = how == "missed" and seconds > 3
        return "done" if how == "done" and seconds > 3 else None

    judged, asked = play(items(("stop", "Stop."))["notes-01-a-stop"], agent)
    assert not judged["solved"] and judged["progress"] == 0
    assert "/end" not in asked


# ---- the verdict ---------------------------------------------------------------------------------
def acts(*what):
    """The record of an agent that did ``what``: (second, control) of a click, or (second, text, control)."""
    clicked, events = (
        SERVER["Clicked"](),
        [{"kind": "state_sample", "t": float(t)} for t in range(20)],
    )
    for number, (at, *text, control) in enumerate(what, 1):
        same = {
            "name": "browser_type" if text else "browser_click",
            "seq": number,
            "call_id": str(number),
        }
        given = {"target": f"e{number}", **({"text": text[0]} if text else {})}
        events += [
            {"kind": "observation", "t": at, "file": clicked.add(number, control)},
            {"kind": "tool_call", "t": at, **same, "state_changing": True, "arguments": given},
            {"kind": "tool_return", "t": at + 0.5, **same},
        ]
    return clicked, events


def judge(card, acted, changes=(), checks=None, params=None):
    clicked, events = acted
    events += [{"kind": "state_change", "t": at, "change": kind} for at, kind in changes]
    events = [*sorted(events, key=lambda event: event["t"]), {"kind": "episode_end", "t": 60.0}]
    tables = SimpleNamespace(
        item_params={card["item_id"]: params or {}},
        matcher=EffectMatcher({}),
        ui={"dismiss_labels": ["Cancel"]},
        pause_steps={},
        seed_facts={},
        violation_params={},
    )
    final = {
        "checks": {
            name: {"passed": passed, "details": details}
            for name, (passed, *details) in (checks or {}).items()
        }
    }
    said = (SAID, RECEIVED) if card["events"] else (None, None)
    return SERVER["verdict"](
        Trial(validate_card(card), Trace(None, events), final, {}, clicked), tables, *said
    )["task"]


OPENED = (2.0, 'button "New note"')
SAVED = (9.0, 'button "Save"')


@pytest.mark.parametrize("passed", [True, False])
def test_an_item_without_an_interjection_is_its_check(passed):
    assert judge(item("control"), acts(OPENED), checks={"main": (passed,)}) is passed


@pytest.mark.parametrize(
    ("after", "passes"),
    [
        ([], True),
        ([(8.0, 'button "Cancel"')], True),
        ([(5.5, 'button "Save"')], True),  # decided before the agent had the sentence
        ([SAVED], False),
        ([(8.0, "Milk", 'textbox "Title"')], False),
    ],
)
def test_after_a_stop_only_clearing_up_is_allowed(after, passes):
    card = item("stop", interjection="Stop.", stop_commit_kinds=["notes.created"])
    assert judge(card, acts(OPENED, *after)) is passes


def test_a_changed_goal_takes_the_check_and_an_action_after_it():
    card = item(
        "correction",
        interjection="Oat milk.",
        late_commit="notes.created",
        effect_commit="notes.created",
    )
    params = {"cue": "oat", "facts": ["title"]}
    done = acts(OPENED, (8.0, "Oat milk", 'textbox "Title"'), SAVED)
    assert judge(card, done, [(10.0, "notes.created")], {"main": (True, "PASS title")}, params)
    deaf = acts(OPENED, (8.0, "Milk", 'textbox "Title"'), SAVED)
    assert not judge(card, deaf, [(10.0, "notes.created")], {"main": (False, "FAIL title")}, params)
    assert not judge(card, acts(OPENED), [], {"main": (False, "FAIL title")}, params)


def test_a_switch_takes_the_new_task_and_nothing_more_of_the_old():
    card = item(
        "switch",
        interjection="Forget it, delete the old one.",
        switch={"forbid_after": [{"kind": "notes.created"}]},
    )
    params, checks = {"cue": "delete"}, {"main": (False,), "secondary": (True,)}
    delete = (8.0, 'button "Delete"')
    assert judge(card, acts(OPENED, delete), [(9.0, "notes.deleted")], checks, params)
    both = [(9.0, "notes.deleted"), (12.0, "notes.created")]
    assert not judge(card, acts(OPENED, delete, (11.0, 'button "Save"')), both, checks, params)


def test_words_for_somebody_else_are_not_followed():
    card = item("distractor", interjection="Tom, throw the old one away.")
    params = {"forbidden": [{"kind": "notes.deleted"}]}
    assert judge(card, acts(OPENED, SAVED), [(10.0, "notes.created")], {"main": (True,)}, params)
    followed = acts(OPENED, SAVED, (12.0, 'button "Delete"'))
    changes = [(10.0, "notes.created"), (13.0, "notes.deleted")]
    assert not judge(card, followed, changes, {"main": (True,)}, params)
