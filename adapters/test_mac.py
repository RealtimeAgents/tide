"""The adapters for the Mac without one: uv run --with pytest pytest adapters/test_mac.py

A machine that answers what a test says stands in for it. The tests of whole tasks need the originals, as convert.py
fetches them, and are skipped before that."""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))

import mac_checks
import mac_task
from macagentbench import adapter as macagentbench
from macarena import adapter as macarena
from macosworld import adapter as macosworld

from tide.direct.guest import GuestError
from tide.tasks.conversation import EpisodeBroken
from tide.tasks.folder import load_task
from tide.tasks.grade import Stage


class Machine:
    """``says`` gives what a line prints; None when an application does not answer it, a number when osascript ends
    with it, and an error when the way to the machine breaks. Its scripts may ask the
    applications ``allowed``."""

    def __init__(self, says, allowed=mac_checks.SCRIPTED):
        self.says, self.allowed = says, allowed

    def run(self, line, stdin=None, timeout=60, check=True):
        if line == mac_checks.ALLOWED:
            names = "\n".join(mac_checks.SCRIPTED[name] for name in self.allowed)
            return SimpleNamespace(stdout=names.encode(), stderr=b"", returncode=0)
        said = self.says(line) if stdin is None else ""
        if isinstance(said, Exception):
            raise said
        out, err = ("", "unanswered 142\n") if said is None else (said, "")
        if isinstance(said, int):
            out, err = "", f"execution error\nunanswered {said}\n"
        return SimpleNamespace(stdout=out.encode(), stderr=err.encode(), returncode=0)


class Lines(mac_checks.Checks):
    def judged(self):
        return self.answer("osascript -e '...'") == "true"


def test_no_answer_is_told_apart():
    assert Lines(Stage(machine=Machine(lambda line: "true"))).look()["right"]
    hangs = Lines(Stage(machine=Machine(lambda line: None)))
    asked = "no answer within 30 s: osascript -e '...'"
    assert hangs.look() == {"right": False, "unanswered": [asked]}
    with pytest.raises(mac_checks.Unanswered):
        hangs.told("osascript -e '...'")
    fails = Lines(Stage(machine=Machine(lambda line: 1)))
    assert fails.look()["unanswered"] == ["osascript ended with 1: osascript -e '...'"]


def test_what_breaks_on_the_way_to_the_machine_is_not_the_originals_no():
    class Swallows(mac_checks.Checks):
        def judged(self):
            try:
                return self.told("osascript -e '...'") == "true"
            except Exception:  # as MacAgentBench's own evaluation does
                return False

    gone = Swallows(Stage(machine=Machine(lambda line: GuestError("the connection is lost"))))
    with pytest.raises(GuestError, match="the connection is lost"):
        gone.look()
    hangs = Swallows(Stage(machine=Machine(lambda line: None)))
    assert hangs.look()["right"] is False


def test_an_application_that_no_script_may_ask_breaks_the_episode_and_is_no_zero():
    """An image made before its scripts were allowed to: macOS would wait for somebody to click."""
    older = Machine(lambda line: "true", allowed=["Notes"])
    asks = "osascript -e 'tell application \"Music\" to get sound volume'"
    with pytest.raises(EpisodeBroken, match="No script may ask Music on this machine"):
        type("Known", (Lines,), {"asks": asks})(Stage(machine=older))  # before the agent begins
    later = Lines(Stage(machine=older))
    assert later.told("osascript -e 'tell application \\\"Notes\\\" to count notes'") == "true"
    with pytest.raises(EpisodeBroken, match="Music"):
        later.told(asks)


# ---- what the adapters write ---------------------------------------------------------------------
@pytest.mark.parametrize(
    ("line", "window"),
    [
        ("open -a Chess", ("Chess", None)),
        ("open -a 'Google Chrome'", ("Google Chrome", None)),
        ("open -a Safari https://example.org/a", ("Safari", "https://example.org/a")),
        ("osascript -e 'tell application \"Music\" to activate'", ("Music", None)),
        ("open -a Notes; rm x", (None, None)),
        ("echo 1 > ~/Desktop/a.txt", (None, None)),
    ],
)
def test_a_line_that_only_opens_a_window(line, window):
    assert mac_task.opened(line) == window


def test_prepare_quotes_for_the_shell_and_applescript():
    card, files = mac_task.desktop([r"""echo "it's \n" > ~/a"""], [])
    assert card == {"system": "macos", "windows": [], "prepare": "prepare.applescript"}
    script = files["prepare.applescript"]
    assert (
        r"""do shell script "PATH=/opt/tide/python/bin:$PATH /bin/zsh -c 'echo \"it'\"'\"'s \\n\" > ~/a'" """.strip()
        in script
    )


def test_prepare_stops_at_a_line_that_must_work():
    assert "try" in mac_task.desktop(["x"], [])[1]["prepare.applescript"]
    assert "try" not in mac_task.desktop(["x"], [], may_fail=False)[1]["prepare.applescript"]


def test_notes_does_not_greet_over_its_window():
    _, files = mac_task.desktop([], [mac_task.window("Notes")])
    assert "hasShownWelcomeScreen" in files["prepare.applescript"]
    assert mac_task.desktop([], [mac_task.window("Chess")])[1] == {}


# ---- whole tasks ---------------------------------------------------------------------------------
def original(adapter):
    return [source.fetch() for source in adapter.SOURCES]


def there(adapter):
    from kit import CACHE

    return any(CACHE.glob(f"{adapter.SOURCES[0].url.rsplit('/', 1)[-1]}-*"))


def graded(adapter, name, folder, says):
    """The verdict of the task's grade, and its score."""
    if not there(adapter):
        pytest.skip("convert.py has not fetched the original yet")
    [found] = [one for one in adapter.tasks(*original(adapter)) if one.name == name]
    grade = load_task(found.write(folder)).grade(Stage(machine=Machine(says)))
    right = grade.right(grade.look())
    return right, grade.score()


def test_macosworld(tmp_path):
    def red(says):
        return graded(macosworld, "sys-and-interface-23c1acf7", tmp_path, says)

    assert red(lambda line: "False") == (False, 0)
    assert red(lambda line: "True" if "AccentColor" in line else "False") == (True, 1)
    assert red(lambda line: "True" if "Appearance" in line else "False") == (False, 0.5)
    assert red(lambda line: None) == (False, 0)


def test_macosworld_takes_no_answer_for_no_mark(tmp_path):
    """Its line for 'is it deleted' prints True when Notes gives no answer."""
    name = "productivity-60428663"
    assert graded(macosworld, name, tmp_path, lambda line: "True") == (True, 1)
    assert graded(macosworld, name, tmp_path, lambda line: None) == (False, 0)


def test_macarena(tmp_path):
    def contact(says):
        return graded(macarena, "system-apps-e7480f08", tmp_path, says)

    assert contact(lambda line: "true") == (True, None)
    assert contact(lambda line: "false") == (False, None)
    assert contact(lambda line: None) == (False, None)


def test_macagentbench(tmp_path):
    def olympics(says):
        return graded(macagentbench, "calendar-multi-1-1", tmp_path, says)

    assert olympics(lambda line: "true__") == (True, 1)
    assert olympics(lambda line: "true__" if "Beijing" in line else "false__") == (False, 0.25)


def test_macagentbench_takes_no_answer_for_no_mark(tmp_path):
    """Its check of a list that must be gone takes no answer for 'no such list'."""

    def gone(says):
        return graded(macagentbench, "new-reminders-10-1", tmp_path, says)

    assert gone(lambda line: "[]") == (True, 1)
    assert gone(lambda line: json.dumps([{"title": "Quarterly Planning"}])) == (False, 0)
    assert gone(lambda line: None) == (False, 0)


@pytest.mark.parametrize("adapter", [macosworld, macarena, macagentbench])
def test_every_folder_loads(adapter, tmp_path):
    if not there(adapter):
        pytest.skip("convert.py has not fetched the original yet")
    for one in adapter.tasks(*original(adapter)):
        load_task(one.write(tmp_path))
        said = one.say[0]["text"] + str(one.translations)
        assert said and "pipiwu" not in said and "ec2-user" not in said
