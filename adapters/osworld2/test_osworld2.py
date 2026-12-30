"""Tests of the OSWorld 2.1 adapter, without its computer, its websites and its tasks, which are behind a sign-in: tasks
made up here are set up and judged by the authors' own code, against a stand-in for the machine.

    uv run --with pytest pytest adapters/osworld2
"""

from __future__ import annotations

import importlib.util
import json
import sys
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from tide.tasks.conversation import on_record, rehearse
from tide.tasks.folder import load_task
from tide.tasks.grade import Stage

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # as convert.py has it
from osworld.test_osworld import Guest
from osworld2 import adapter, websites

NOTE = "/home/user/Desktop/note.txt"
QUIET = SimpleNamespace(
    closed_windows=list, changed_files=list
)  # a desktop on which nothing was lost
TASK = """
import logging

from desktop_env.task_base import BaseTask

class Task900(BaseTask):
    id = "900"
    instruction = "Write hello into note.txt on the desktop."

    def setup(self, setup_controller, use_proxy=False):
        setup_controller.execute(["touch", "/tmp/ready"])

    def evaluate(self, env):
        note = env.controller.get_file("{note}")
        logging.getLogger("desktopenv.task").info("The note: %s", note)
        if note is None:
            return 0.0
        return {{"score": 1.0 if note == b"hello" else 0.5, "said": note.decode()}}

    {more}

TASK_CLASS = Task900
"""


@pytest.fixture
def written(tmp_path, monkeypatch):
    """The folder of a made-up task whose class has ``more`` in it."""

    def write(more=""):
        file = tmp_path / "task_900.py"
        file.write_text(TASK.format(more=more, note=NOTE))
        monkeypatch.setattr(adapter, "fetched", lambda dataset, revision, path: file)
        monkeypatch.setattr(
            adapter,
            "listed",
            lambda dataset, _: [(file.name, 1)] if dataset == adapter.TASKS[0] else [],
        )
        (bench,) = (one.fetch() for one in adapter.SOURCES)
        (task,) = adapter.tasks(bench)
        return task.write(tmp_path / "tasks"), task.default

    return write


def graded(folder, guest):
    """The grade of the task in ``folder``, whose desktop is made on the ``guest``."""
    spec = importlib.util.spec_from_file_location("grade", folder / "tests/grade.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.READY_S = module.SETTLED_S = module.NEXT_READY_S = 0
    return module.OSWorld2(Stage(machine=guest, desktop=QUIET))


def test_a_task_is_set_up_and_judged_by_the_authors_code(written):
    folder, default = written()
    task = load_task(folder)
    assert default and task.card.user == {}
    assert (task.name, task.card.say[0].limit_s, task.desktop.computer.image) == (
        "task-900",
        7200,
        "osworld2",
    )

    def played(left):
        guest = Guest()
        grade = graded(folder, guest)
        assert any("/tmp/ready" in body for _, body in guest.asked)
        guest.files.update(left)
        state = grade.look()
        grade.close()
        return grade.score(), grade.done(state), grade.results()

    assert played({}) == (0, False, {"notes": ["The note: None"]})
    assert played({NOTE: b"hello"}) == (
        1, True, {"score": 1.0, "said": "hello", "notes": ["The note: b'hello'"]},
    )  # fmt: skip
    assert played({NOTE: b"hullo"})[:2] == (0.5, False)


PARTS = """
    def get_phases(self):
        def setup(name):
            return lambda controller, use_proxy: controller.execute(["touch", name])
        def judged(name, points):
            return lambda env: points if env.controller.get_file(name) else 0.0
        return [
            {"instruction": "Do one.\\nIt is short.", "setup": setup("/tmp/one"), "evaluate": judged("/1", 0.7),
             "weight": 0.7, "gate_min_score": 0.7, "name": "One"},
            {"instruction": "Do two.", "setup": setup("/tmp/two"), "evaluate": judged("/2", 0.3), "weight": 0.3},
        ]
"""


def test_a_task_of_several_parts_is_judged_after_each(written):
    folder, default = written(PARTS)
    lines = load_task(folder).card.say
    assert default and [(line.id, line.judged) for line in lines] == [
        ("part_1", "once"), ("part_2", "once"),
    ]  # fmt: skip
    assert lines[1].text == "Do two."

    def played(*left):
        """What came of each sentence, the score, and whether the second desktop was made."""
        guest = Guest()
        grade = graded(folder, guest)

        def agent(sentence, _):
            assert any("/tmp/two" in body for _, body in guest.asked) is (sentence == "Do two.")
            guest.files.update(dict.fromkeys(left, b"x"))
            return "done"

        told = on_record(rehearse(lines, grade, agent))
        grade.close()
        return [step["result"] for step in told["steps"]], grade.score()

    assert played("/1", "/2") == (["done", "done"], 1)
    assert played("/1") == (["done", "missed"], 0.7)
    # The original does not go on then.
    assert played("/2") == (["missed", "missed"], 0)


def test_an_account_that_is_made_up_for_every_episode_is_the_one_the_user_names(written):
    folder, _ = written(
        """
    def __init__(self, **more):
        import uuid
        super().__init__(**more)
        self.name = uuid.uuid4().hex
        self.instruction = f"Sign in as {self.name}."

    def evaluate(self, env):
        return {"score": 1.0, "account": self.name}
"""
    )
    line = load_task(folder).card.say[0]
    grade = graded(folder, Guest())
    said = grade.words(line)
    grade.look()
    grade.close()
    assert said != line.text and said.startswith(f"Sign in as {grade.results()['account']}.\n")


@pytest.mark.parametrize(
    ("simulator", "user", "default"),
    [
        (
            {"type": "scripted", "default_response": "Not sure. "},
            {"kind": "fixed", "response": "Not sure."},
            True,
        ),
        (
            {"type": "llm", "model": "gpt-4o", "knowledge": "It is blue.", "instruction": "Do it"},
            {"kind": "informed", "knowledge": "It is blue."},
            False,  # a model, which costs money
        ),
    ],
)
def test_a_user_who_answers_is_tides(written, simulator, user, default):
    folder, by_default = written(f"user_simulator = {simulator!r}")
    assert (load_task(folder).card.user, by_default) == (user, default)


def test_a_check_with_a_network_for_pictures_gets_its_packages(written, monkeypatch):
    import subprocess

    folder, default = written("def pictures(self):\n        import torch\n")
    started = []

    def start(line, **_):
        started.append(line)
        raise OSError("enough")

    monkeypatch.setattr(subprocess, "Popen", start)
    with pytest.raises(OSError, match="enough"):
        graded(folder, Guest())
    assert default and "lpips==0.1.4" in started[0]


def test_without_its_gitlab_a_task_says_how_to_start_it(written, monkeypatch, tmp_path):
    folder, default = written("def account(self):\n        import desktop_env.controllers.gitlab\n")
    monkeypatch.delenv("GITLAB_PRIVATE_TOKEN", raising=False)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    monkeypatch.setattr("socket.create_connection", lambda *_, **__: SimpleNamespace(close=int))
    guest = Guest()
    guest.lent = lambda port: nullcontext(("http://10.0.2.2:1", None))
    guest.run = lambda line: None
    with pytest.raises(RuntimeError, match="websites.py --gitlab"):
        graded(folder, guest)
    assert not default


def test_the_websites_of_a_task_are_named():
    text = 'url = build_website_url("mailhub")\nother = "http://studio.streamview.x"  # a website'
    assert adapter.websites(text) == ["mailhub", "studio.streamview"]
    assert adapter.websites("overleaf") == []


def test_without_the_sign_in_it_says_what_to_do(monkeypatch):
    refused = SimpleNamespace(status_code=401)
    monkeypatch.setattr(adapter.requests, "get", lambda *_, **__: refused)
    with pytest.raises(PermissionError, match="osworld_v2_tasks.* hf auth login"):
        adapter._asked("https://x", adapter.TASKS[0])


def test_one_door_leads_to_every_website_and_wants_nothing_of_docker(tmp_path):
    def site(name, **services):
        (tmp_path / name).mkdir()
        (tmp_path / name / "web-compose.yml").write_text(yaml.safe_dump({"services": services}))

    address = "${CADDY_SCHEME-http://}%s.${HOST_SUFFIX:-localhost}"
    site(
        "basesite",
        base={"labels": {"caddy": address % "basesite", "caddy.reverse_proxy": "base:3000"}},
    )
    site(
        "calendar_web",
        calendar={
            "labels": {"caddy": address % "calendar", "caddy.reverse_proxy": "calendar:3000"}
        },
    )
    site(
        "streamview_web",
        backend={"expose": ["8000"]},
        frontend={
            "labels": {
                "caddy": f"{address % 'streamview'}, {address % 'studio.streamview'}",
                "caddy.0_reverse_proxy": "/api* backend:8000",
                "caddy.2_reverse_proxy": "frontend:80",
            }
        },
    )
    parts = yaml.safe_load(websites.written(tmp_path).read_text())["include"]
    assert parts == [
        "./door.tide.yml",
        "./calendar_web/web-compose.yml",
        "./streamview_web/web-compose.yml",
    ]
    assert (tmp_path / "Caddyfile.tide").read_text().partition("}\n")[2] == (
        "http://calendar.localhost {\n\treverse_proxy calendar:3000\n}\n"
        "http://streamview.localhost, http://studio.streamview.localhost {\n"
        "\treverse_proxy /api* backend:8000\n\treverse_proxy frontend:80\n}\n"
    )
    door = yaml.safe_load((tmp_path / "door.tide.yml").read_text())["services"]["door"]
    assert door["ports"] == ["127.0.0.1:8480:80"] and "docker.sock" not in json.dumps(door)
    only = yaml.safe_load(websites.written(tmp_path, ["calendar_web"]).read_text())["include"]
    assert only == ["./door.tide.yml", "./calendar_web/web-compose.yml"]
    with pytest.raises(SystemExit, match="no website shop"):
        websites.written(tmp_path, ["shop"])


def test_gitlab_stands_behind_the_same_door_and_has_no_rights_on_docker(tmp_path):
    parts = yaml.safe_load(websites.written(tmp_path, gitlab=True).read_text())["include"]
    assert parts == ["./door.tide.yml", "./gitlab.tide.yml"]
    assert (
        "http://gitlab.localhost, http://*.pages.localhost {"
        in (tmp_path / "Caddyfile.tide").read_text()
    )
    made = yaml.safe_load((tmp_path / "gitlab.tide.yml").read_text())
    assert "docker.sock" not in json.dumps(made)
    assert not any("ports" in service for service in made["services"].values())
