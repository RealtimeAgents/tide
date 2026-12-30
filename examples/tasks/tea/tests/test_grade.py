"""The grade by itself: the page and its server are pretended, and time passes at once."""

from pathlib import Path
from types import SimpleNamespace

from tide.tasks.conversation import rehearse
from tide.tasks.folder import load_task
from tide.tasks.grade import Stage

TASK = load_task(Path(__file__).parents[1])
ON, OFF, POUR = (line.text for line in TASK.card.say)


def play(agent, page_open=True):
    """The evaluation of an episode in which ``agent(world, sentence, seconds)`` changes the world: tide
    calls it before every look, with the sentence said last and the seconds since."""
    world = {"on": False, "degrees": 20, "filled": 0, "spilled": 0}
    server = SimpleNamespace(page="/", ask=lambda path, body=None: world, reachable=lambda: True)
    chrome = SimpleNamespace(page_at=lambda address: {"url": address} if page_open else None)
    grade = TASK.grade(Stage(chrome=chrome, server=server))
    return rehearse(TASK.card.say, grade, lambda *said: agent(world, *said))


def makes_tea(world, sentence, seconds):
    if sentence == ON and seconds >= 2:
        world["on"] = True
    if sentence == OFF:
        world["degrees"] = min(80, 20 + int(3 * seconds))
        world["on"] = world["degrees"] < 80
    if sentence == POUR:
        world["filled"] = int(seconds / 3)


def test_the_whole_task():
    evaluation = play(makes_tea)
    assert evaluation["solved"] and evaluation["progress"] == 1
    assert [step["took_s"] for step in evaluation["steps"][:2]] == [2, 20]


def test_doing_nothing_is_worth_nothing():
    assert play(lambda *_: None)["progress"] == 0


def test_too_hot_is_not_done():
    def agent(world, sentence, seconds):
        makes_tea(world, sentence, seconds)
        if world["degrees"] == 80:
            world["degrees"] = 86

    evaluation = play(agent)
    assert not evaluation["solved"] and evaluation["progress"] == 4 / 5


def test_boiling_water_ends_the_task():
    def agent(world, sentence, seconds):
        world["on"] = True
        world["degrees"] = min(100, 20 + int(3 * seconds))

    evaluation = play(agent)
    assert evaluation["steps"][1]["lost"] == "The water boiled"
    assert evaluation["progress"] == 1 / 5


def test_two_cups_reach_one_goal():
    def agent(world, sentence, seconds):
        makes_tea(world, sentence, seconds)
        world["filled"] = min(2, world["filled"])

    assert play(agent)["progress"] == 3 / 5


def test_a_closed_page_is_a_fault():
    evaluation = play(makes_tea, page_open=False)
    assert evaluation["progress"] == 1 and not evaluation["solved"]
