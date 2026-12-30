"""The converted tasks' grade against made-up states, without a virtual machine: a stand-in for OS-Omni's guest server
has the files that an agent would have left, and says what a command would print.

    uv run --with pytest pytest adapters/os_omni_linux

The first run downloads the original, the tasks' documents and the packages of judge.py."""

from __future__ import annotations

import importlib.util
import json
import sys
from contextlib import nullcontext
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit

import pytest

from tide.tasks.folder import load_task
from tide.tasks.grade import Stage

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from os_omni_linux import adapter


class Guest:
    """What answers as the server on OS-Omni's machine does (its platforms/linux/guest/runtime_server.py). It reaches
    no https address, so that a document that does not come with the task is missed."""

    def __init__(self, prints=""):
        self.files, self.ran, self.prints = {}, [], prints
        guest = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.answer({"width": 1920, "height": 1080, "ui_nodes": []})

            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                kind = self.headers["Content-Type"]
                if kind.startswith("multipart"):
                    head = f"Content-Type: {kind}\r\n\r\n".encode()
                    parts = BytesParser().parsebytes(head + body).get_payload()
                    path, *data = (part.get_payload(decode=True) for part in parts)
                    if self.path == "/setup/upload":
                        guest.files[path.decode()] = data[0]
                        return self.answer({"status": "success"})
                    return self.answer(guest.files.get(path.decode()))
                asked = json.loads(body)
                if self.path == "/setup/download":
                    there = urlsplit(asked["url"])
                    if there.scheme != "file":
                        return self.answer(None)
                    guest.files[asked["path"]] = guest.files[there.path]
                    return self.answer({"status": "success"})
                assert self.path == "/run_bash_script", self.path
                guest.ran.append(asked["script"])
                code = int("urlopen(url)" in asked["script"] and "https://" in asked["script"])
                return self.answer({"output": guest.prints, "error": "", "returncode": code})

            def answer(self, said):
                """JSON, the bytes of a file, or None where there is none."""
                as_json = isinstance(said, dict)
                data = json.dumps(said).encode() if as_json else said or b"{}"
                self.send_response(404 if said is None else 200)
                self.send_header("Content-Type", "application/json" if as_json else "file")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *_):
                pass

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        Thread(target=self._server.serve_forever, daemon=True).start()

    # ---- the machine, as tide gives it to a grade
    def run(self, line, *, timeout=60):
        pass

    def put(self, source, destination):
        assert Path(source).is_file()

    def forward(self, port):
        return nullcontext(self._server.server_port)


@pytest.fixture(scope="module")
def converted(tmp_path_factory):
    output = tmp_path_factory.mktemp("os-omni-linux")
    found = {task.name: task for task in adapter.tasks(*(one.fetch() for one in adapter.SOURCES))}
    return lambda name: found[name].write(output)


def played(folder, guest, left=lambda files: None):
    """The verdict on the task in ``folder``, once an agent has changed the ``guest``'s files by ``left``."""
    spec = importlib.util.spec_from_file_location("grade", folder / "tests/grade.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    grade = module.OSOmni(Stage(machine=guest))
    try:
        left(guest.files)
        state = grade.look()
        assert grade.results()["os_omni"].startswith(state["status"])
        assert grade.broken(state) is None  # the machine is there: an ERROR of theirs is no verdict and no pass
        return grade.done(state)
    finally:
        grade.close()


def test_which_are_taken():
    bench = adapter.original.CODE.fetch()
    all_of_them = adapter.original.specs(bench, "linux")
    left_out = {name for name, spec in all_of_them.items() if adapter.why_not(spec)}
    assert len(all_of_them) == 48
    assert left_out == {
        "deltachat_group_ops_sprint_hard",
        "deltachat_reply_alice_hard",
        "deltachat_reply_bob_easy",
    }
    assert not list((bench / "initializers").rglob("deltachat_guest_seed.py"))


def test_a_presentation(converted):
    folder = converted("impress-set-green-background-easy")
    given = json.loads((folder / "tests/case.json").read_text())["evaluation"]["params"]
    actual, expected = given["actual_path"], given["expected_path"]
    assert not played(folder, Guest())  # as the set-up left it
    assert played(folder, Guest(), lambda files: files.update({actual: files[expected]}))


def test_a_spreadsheet_with_only_the_original_benchmarks_part_done(converted):
    folder = converted("calc-freeze-header-range-hard")
    given = json.loads((folder / "tests/case.json").read_text())["evaluation"]["params"]
    actual, expected = given["actual_path"], given["expected_path"]
    assert not played(folder, Guest())
    # The panes are frozen, as OSWorld asks; OS-Omni asks for a zoom, a name and colours, too.
    assert not played(folder, Guest(), lambda files: files.update({actual: files[expected]}))


def test_what_a_command_says(converted):
    folder = converted("gimp-calc-image-metadata-hard")
    given = json.loads((folder / "tests/case.json").read_text())["evaluation"]["params"]
    guest = Guest()
    assert not played(folder, guest)
    # The picture was fetched from the task's folder, as no site can be reached.
    picture = (folder / "tests/files/0.jpeg").read_bytes()
    assert guest.files["/tmp/os-omni-files/0.jpeg"] == picture
    assert any('url = "file:///tmp/os-omni-files/0.jpeg"' in script for script in guest.ran)
    assert played(folder, Guest(prints=given["stdout_contains"]))


def test_a_set_up_that_fails_is_nobodys_fault(converted):
    folder = converted("gimp-calc-image-metadata-hard")
    file = folder / "tests/case.json"
    # So the picture is looked for at its own address.
    file.write_text(json.dumps(json.loads(file.read_text()) | {"files": {}}))
    with pytest.raises(RuntimeError, match="set-up failed"):
        played(folder, Guest())


def test_two_tasks_in_one_process(converted):
    """Each is judged by its own case, and tide takes both."""
    for name in ("impress-set-green-background-easy", "calc-freeze-header-range-hard"):
        folder = converted(name)
        assert load_task(folder).desktop.computer.image == "os-omni-linux"
        guest = Guest()
        assert not played(folder, guest)
        wanted = json.loads((folder / "tests/case.json").read_text())["evaluation"]["params"]
        assert wanted["actual_path"] in guest.files
