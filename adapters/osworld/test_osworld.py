"""The converted tasks' grade against made-up states, without a virtual machine: a stand-in for OSWorld's guest
server has the files that an agent would have left.

    uv run --with pytest pytest adapters/osworld

The first run downloads the original, the files of five tasks and the packages of judge.py."""

from __future__ import annotations

import importlib.util
import json
import sys
from contextlib import nullcontext
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from types import SimpleNamespace
from urllib.parse import parse_qs

import pytest
from PIL import Image, ImageOps

from tide.tasks.grade import Stage

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from os_omni_linux import image as os_omni_linux
from osworld import adapter
from osworld import image as osworld
from osworld2 import image as osworld2

from tide.sandbox.linux_vm import disk_of, identity_file

HOME = "/home/user"
SETTINGS = f"{HOME}/.config/Code/User/settings.json"
BOOKMARKS = f"{HOME}/.config/google-chrome/Default/Bookmarks"


class Guest:
    """What answers as the server in OSWorld's guest does (its desktop_env/server/main.py)."""

    def __init__(self):
        self.files, self.asked = {}, []
        guest = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.answer(b'{"output": ""}')  # to /terminal, the original's first question

            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                what = self.path.removeprefix("/setup")
                if what == "/upload":
                    head = f"Content-Type: {self.headers['Content-Type']}\r\n\r\n".encode()
                    path, data = (
                        part.get_payload(decode=True)
                        for part in BytesParser().parsebytes(head + body).get_payload()
                    )
                    guest.files[path.decode()] = data
                    self.answer(b"")
                elif what == "/file":
                    data = guest.files.get(parse_qs(body.decode())["file_path"][0])
                    self.answer(data or b"", 404 if data is None else 200)
                else:
                    guest.asked.append((what, body.decode()))
                    says = {
                        "Bookmarks": BOOKMARKS,
                        "platform.system": "Linux",
                        "platform.machine": "x86_64",
                    }
                    said = next((says[word] for word in says if word in body.decode()), "")
                    done = {
                        "status": "success",
                        "output": f"{said}\n",
                        "error": "",
                        "returncode": 0,
                    }
                    self.answer(json.dumps(done).encode())

            def answer(self, data, code=200):
                self.send_response(code)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *_):
                pass

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self._server.server_port
        Thread(target=self._server.serve_forever, daemon=True).start()

    def forward(self, port):
        return nullcontext(self.port)  # nothing here asks Chrome's debugger or VLC


@pytest.fixture(scope="module")
def converted(tmp_path_factory):
    output = tmp_path_factory.mktemp("osworld")
    found = {task.name: task for task in adapter.tasks(*(one.fetch() for one in adapter.SOURCES))}
    return lambda name: found[name].write(output)


def played(folder, left, agent_said="done"):
    """The score of the task in ``folder`` when the agent has ``left`` these files, and the guest."""
    spec = importlib.util.spec_from_file_location("grade", folder / "tests/grade.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.READY_S = module.SETTLED_S = 0
    guest = Guest()
    grade = module.OSWorld(Stage(machine=guest, desktop=SimpleNamespace()))
    grade.agent_said = agent_said
    guest.asked.clear()
    guest.files.update(left)
    state = grade.look()
    grade.close()
    assert grade.done(state) == (grade.score() == 1)
    return grade.score(), guest


def test_a_setting_of_vs_code(converted):
    folder = converted("vs-code-9d425400")
    assert played(folder, {})[0] == 0
    assert played(folder, {SETTINGS: b'{"workbench.editor.wrapTabs": true}'})[0] == 1
    assert played(folder, {SETTINGS: b'{"editor.wordWrap": "on"}'})[0] == 0


def test_a_folder_of_bookmarks(converted):
    folder = converted("chrome-2ad9387a")

    def bar(*names):
        children = [{"type": "folder", "name": name, "children": []} for name in names]
        return {BOOKMARKS: json.dumps({"roots": {"bookmark_bar": {"children": children}}}).encode()}

    assert played(folder, {})[0] == 0
    assert played(folder, bar("Favorites"))[0] == 1
    assert played(folder, bar("Favourites"))[0] == 0


def test_a_spreadsheet(converted):
    folder = converted("libreoffice-calc-7e429b8d")
    task = json.loads((folder / "tests/osworld.json").read_text())
    gold = (folder / "tests/files" / task["evaluator"]["expected"]["dest"]).read_bytes()
    score, guest = played(folder, {})
    assert score == 0  # as the setup left it
    # The original saves the document for the agent before it looks.
    assert [what for what, _ in guest.asked][:1] == ["/activate_window"]
    assert any("hotkey" in body and "ctrl" in body for _, body in guest.asked)
    assert played(folder, {task["evaluator"]["result"]["path"]: gold})[0] == 1


def test_a_picture(converted, tmp_path):
    folder = converted("gimp-72f83cdc")
    files = {file.name.partition("_")[2]: file for file in (folder / "tests/files").iterdir()}

    def exported(change):
        with Image.open(files["berry.png"]) as picture:
            change(picture).save(tmp_path / "berry.png")
        return {f"{HOME}/Desktop/berry_mirror.png": (tmp_path / "berry.png").read_bytes()}

    assert played(folder, {})[0] == 0
    assert played(folder, exported(ImageOps.mirror))[0] == 1
    assert played(folder, exported(ImageOps.flip))[0] == 0  # upside down


def test_what_cannot_be_done(converted):
    folder = converted("os-b3d4a89c")
    assert played(folder, {}, "fail")[0] == 1
    assert played(folder, {}, "done")[0] == 0
    assert played(folder, {}, None)[0] == 0  # the time was up


def test_giving_up_what_can_be_done(converted):
    left = {SETTINGS: b'{"workbench.editor.wrapTabs": true}'}
    assert played(converted("vs-code-9d425400"), left, "fail")[0] == 0


@pytest.mark.parametrize(
    "script", [osworld, osworld2, os_omni_linux], ids=["osworld", "osworld2", "os_omni_linux"]
)
def test_a_computer_that_is_there_is_made_anew_only_when_asked(
    script, tmp_path, monkeypatch, capsys
):
    made = []
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(script, "problem", lambda: None)
    own = "_original" if hasattr(script, "_original") else "original"
    monkeypatch.setattr(script, own, lambda *_: None)
    monkeypatch.setattr(script, "make", lambda image, *_, **__: made.append(image))

    def run(*options):
        monkeypatch.setattr(sys, "argv", ["image.py", *options])
        script.main()

    with pytest.raises(SystemExit, match="0"):
        run("--help")
    assert made == []
    run()
    assert made == [script.IMAGE]
    for file in (disk_of(script.IMAGE), identity_file(script.IMAGE)):
        file.parent.mkdir(parents=True, exist_ok=True)
        file.touch()
    run()
    assert made == [script.IMAGE] and "is there already" in capsys.readouterr().out
    run("--rebuild")
    assert made == [script.IMAGE] * 2
