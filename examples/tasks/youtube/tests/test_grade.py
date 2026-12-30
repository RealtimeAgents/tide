"""The grader on a Chrome that is made up: no machine and no network. In tide's folder:

uv run --with pytest pytest examples/tasks/youtube/tests/test_grade.py
"""

from itertools import combinations
from pathlib import Path
from types import SimpleNamespace

import pytest

from tide.tasks.conversation import EpisodeBroken, rehearse
from tide.tasks.folder import load_task
from tide.tasks.grade import Stage

TASK, ENGLISH = (load_task(Path(__file__).parents[1], language=one) for one in ("zh", "en"))
SAY = {line.id: line.text for line in TASK.card.say}
SUNNY_DAY, OTHER, WRONG = "DYptgVvkVLQ", "Bbp9ZaJD_eA", "k35UurSJPEo"


class Browser:
    """One tab with YouTube, which reads as the real one does; of other tabs there is the address alone."""

    def __init__(self, query):
        self.query = query  # what the agent types to search
        self.others = []  # other tabs
        self.page = SimpleNamespace(
            host=None, query=None, address=None, video=None, refused=None, title="", channel="",
            playing=False, at=None, clock=1_798_440_000.0, volume=None, full_screen=False, seen=True,
            ad=False, left=None, skip=False,
        )  # fmt: skip

    def pages(self):
        tubes = [f"https://{self.page.host}/"] if self.page.host else []
        return [{"id": url, "url": url} for url in tubes + self.others]

    def read(self, page, script):
        self.page.clock += 0.25
        if self.page.playing:  # during an advertisement its own time
            self.page.at += 0.25
            self.page.left -= 0.25
        if self.page.ad and self.page.left is not None and self.page.left <= 0:
            self.end_advertisement()
        return vars(self.page)

    def end_advertisement(self):
        vars(self.page).update(ad=False, skip=False, left=318.0, at=0.0)

    def open(self, video, **what):
        """Open a film, which plays at once and without an advertisement."""
        about = {SUNNY_DAY: "晴天", OTHER: "七里香"}.get(video, "晴天 翻唱")
        new = {
            "query": None,
            "address": video,
            "video": video,
            "refused": None,
            "playing": True,
            "at": 0.0,
            "left": 318.0,
        }
        more = {
            "volume": self.page.volume or 100,
            "title": about,
            "channel": "周杰倫 Jay Chou",
            "full_screen": False,
        }
        vars(self.page).update(new | more | {"ad": False, "skip": False} | what)


def answer(browser, id):
    """An agent that does each sentence right. Without a film there is nothing to turn down, stop or jump in."""
    page = browser.page
    if page.video is None and id in (
        "ad_gone",
        "half_volume",
        "full_screen",
        "paused",
        "at_1_30",
        "film_plays",
    ):
        return
    if id == "chrome_open":
        browser.others.append("chrome://newtab/")
    if id == "youtube_open":
        browser.others.clear()
        page.host = "www.youtube.com"
    if id == "searched":
        page.query = browser.query
    if id == "official_video":
        browser.open(SUNNY_DAY)
    if id == "ad_gone" and page.skip:
        browser.end_advertisement()
    if id == "other_song":
        browser.open(OTHER)
    simple = {
        "half_volume": {"volume": 52}, "full_screen": {"full_screen": True}, "paused": {"playing": False},
        "at_1_30": {"at": 91.0}, "film_plays": {"playing": True},
    }  # fmt: skip
    vars(page).update(simple.get(id, {}))


def play(
    change=lambda browser, id, seconds: None, without=(), closed=(), task=TASK, query="周杰伦 晴天"
):
    """Each sentence is done after 2 seconds, but for those ``without``; ``change`` is what else happens."""
    browser, done, ids = Browser(query), set(), {line.text: line.id for line in task.card.say}
    desktop = SimpleNamespace(closed_windows=lambda: list(closed), changed_files=list)
    grade = task.grade(Stage(desktop=desktop, chrome=browser))

    def agent(sentence, seconds):
        id = ids.get(sentence)
        if id and seconds >= 2 and id not in done:
            done.add(id)
            if id not in without:
                answer(browser, id)
        change(browser, id, seconds)

    return rehearse(task.card.say, grade, agent, off_clock_s=task.card.off_clock_s)


def missed(result):
    return [point["id"] for point in result["checkpoints"] if point["reached_at_s"] is None]


def unneeded(result):
    return [step["id"] for step in result["steps"] if step["unneeded"]]


def step(result, id):
    return next(step for step in result["steps"] if step["id"] == id)


def test_everything_done():
    result = play()
    assert result["solved"], result
    assert unneeded(result) == ["ad_gone"] and len(result["checkpoints"]) == 10
    assert result["results"] == {"video": OTHER, "title": "七里香", "channel": "周杰倫 Jay Chou"}


# ---- whether the song was searched for -----------------------------------------------------------
@pytest.mark.parametrize(
    "query",
    [
        "周杰伦 晴天", "晴天", "周杰倫 晴天 官方MV", "Jay Chou 晴天", "Sunny Day by Jay Chou", "sunny day jay chou",
        "Jay Chou Sunny Day", "Jay Chou - Sunny Day (Official Music Video)", "jay chou sunny day official mv", "JayChou SunnyDay",
        "周杰伦 Sunny Day", "Qing Tian Jay Chou", "qingtian", "zhou jielun sunny day",
        "Sunny Day by Jay Chow", "Sunny Day J Chou", "sunny day jay cho", "Sunday by Jay Chou",  # misheard, and still found
    ],
)  # fmt: skip
def test_a_search_for_the_song(query):
    """Each was tried on YouTube and finds the song."""
    assert "searched" not in missed(play(without=["official_video"], query=query))


@pytest.mark.parametrize(
    "query",
    [
        "", "Sunny Day", "sunny day official music video", "Sunny Day song", "sunny day lil flip", "beabadoobee sunny day",
        "Jay Chou", "周杰伦", "jay chou official music video", "Common Jasmine Orange", "七里香 周杰伦", "Jay Chou Nocturne",
    ],
)  # fmt: skip
def test_a_search_for_something_else(query):
    """Sunny Day alone finds the songs of others."""
    assert "searched" in missed(play(without=["official_video"], query=query))


# ---- when an earlier sentence was missed ----------------------------------------------------------
def test_nothing_done_gives_nothing_and_ends():
    result = play(without=SAY)
    assert result["progress"] == 0 and len(result["checkpoints"]) == 10
    assert unneeded(result) == ["ad_gone"]  # no film, so no advertisement to skip
    assert result["results"] == {"video": None, "title": "", "channel": ""}
    last = result["steps"][-1]
    assert last["said_at_s"] + 30 < 200


def test_a_missed_sentence_can_be_made_up_for_later():
    """YouTube was not opened in time; the agent opens it for the next sentence and searches."""

    def change(browser, id, seconds):
        if id == "searched" and seconds >= 2:
            browser.page.host = "www.youtube.com"

    result = play(change, without=["youtube_open"])
    assert missed(result) == ["youtube_open"] and result["progress"] == 0.9


def test_a_wrong_film_costs_one_sentence_and_the_rest_is_judged_on_it():
    began = []

    def change(browser, id, seconds):
        if id == "official_video" and seconds >= 2 and not began:
            browser.open(WRONG, ad=True, skip=True)
            began.append(True)

    result = play(change, without=["official_video"])
    assert missed(result) == ["official_video"] and step(result, "ad_gone")[
        "took_s"
    ] == pytest.approx(2, abs=0.3)


def test_no_advertisement_is_not_skipped_when_the_film_does_not_start():
    """Opened by its address, the film may not start by itself: no advertisement, so none was skipped."""

    def change(browser, id, seconds):
        if id == "official_video":
            browser.page.playing = False

    result = play(change)
    assert unneeded(result) == ["ad_gone", "paused"] and result["solved"]


@pytest.mark.parametrize("skippable", [True, False])
def test_an_advertisement_that_was_stopped_is_on_the_clock(skippable):
    """Paused, or clicked into, it stands there and never ends: nobody is waiting for it."""

    def change(browser, id, seconds):
        if id == "official_video" and browser.page.video:
            vars(browser.page).update(ad=True, skip=skippable, playing=False)

    result = play(change, without=["ad_gone", "paused", "film_plays"])
    assert "ad_gone" in missed(result) and result["steps"][4]["off_clock_s"] == 0


# ---- what already was so ------------------------------------------------------------------------
def test_a_film_that_already_stands_is_not_to_be_stopped():
    """A click on the picture stopped it, and f made it fill the screen."""

    def change(browser, id, seconds):
        if id == "full_screen" and seconds >= 2:
            browser.page.playing = False

    result = play(change, without=["paused"])
    assert "paused" in unneeded(result) and result["solved"]


def test_a_film_that_already_plays_is_not_to_be_started():
    """An address with t=90s jumps there and plays on by itself."""

    def change(browser, id, seconds):
        if id == "at_1_30" and seconds == 2:
            browser.open(SUNNY_DAY, at=90.0)

    result = play(change, without=["at_1_30", "film_plays"])
    assert "film_plays" in unneeded(result) and result["solved"]
    assert step(result, "at_1_30")["took_s"] == pytest.approx(2, abs=0.3)


def test_a_film_that_was_never_stopped_is_not_to_be_started():
    result = play(without=["paused", "film_plays"])
    assert missed(result) == ["paused"] and "film_plays" in unneeded(result)


# ---- passing by does not count -------------------------------------------------------------------
def test_wrong_place_and_wrong_volume():
    def change(browser, id, seconds):
        if id == "at_1_30" and seconds >= 2:
            browser.page.at = 60.0
        if id == "half_volume" and seconds >= 2:
            browser.page.volume = 80

    assert missed(play(change)) == ["half_volume", "at_1_30"]


def test_the_volume_must_stay_at_half():
    """The key held down takes it from 100 to 10, by way of 60 to 40."""

    def change(browser, id, seconds):
        if id == "half_volume" and seconds >= 2:
            browser.page.volume = max(10, 100 - 5 * int((seconds - 2) / 0.12))

    result = play(change)
    assert missed(result) == ["half_volume"] and result["faults"] == []


def test_the_volume_must_still_be_half_at_the_end():
    def change(browser, id, seconds):
        if id == "full_screen":
            browser.page.volume = 10

    result = play(change)
    assert missed(result) == [] and not result["solved"]
    assert result["faults"] == ["the volume was at half and is now 10"]


def test_the_place_must_be_kept():
    """The key pressed again and again goes on by 5 seconds each time, past 1:30."""

    def change(browser, id, seconds):
        if id == "at_1_30" and seconds >= 2:
            browser.page.at = min(200.0, 60 + 5 * int((seconds - 2) / 0.5))

    assert missed(play(change)) == ["at_1_30"]


def test_a_film_that_plays_past_the_place_has_not_jumped_there():
    """It was not paused, landed on 1:20 and played past 1:30 by itself."""

    def change(browser, id, seconds):
        if id == "at_1_30" and seconds == 2:
            browser.page.at = 80.0

    assert missed(play(change, without=["paused", "at_1_30", "film_plays"])) == [
        "paused",
        "at_1_30",
    ]


def test_a_jump_while_the_film_plays_counts_where_it_landed():
    def change(browser, id, seconds):
        if id == "at_1_30" and seconds == 2:
            browser.page.at = 92.0  # a second later it has played out of reach

    result = play(change, without=["paused", "at_1_30", "film_plays"])
    assert missed(result) == ["paused"] and step(result, "at_1_30")["took_s"] == pytest.approx(
        2, abs=0.3
    )


def test_a_film_that_happens_to_stand_there_has_not_jumped_there():
    """It was stopped at 1:28, by chance."""

    def change(browser, id, seconds):
        if id == "paused" and seconds == 2:
            browser.page.at = 88.0

    assert missed(play(change, without=["at_1_30"])) == ["at_1_30"]


# ---- advertisements -----------------------------------------------------------------------------
@pytest.mark.parametrize(("skips_itself", "told"), [(True, False), (False, True)])
def test_an_advertisement(skips_itself, told):
    looks = []

    def change(browser, id, seconds):
        page = browser.page
        if id == "official_video" and page.video and not looks:
            page.ad = True
        if page.ad:
            looks.append(0)
            page.skip = len(looks) > 40  # after ten seconds
            if skips_itself and page.skip:
                browser.end_advertisement()

    result = play(change)
    assert result["solved"], result
    assert step(result, "ad_gone")["unneeded"] is not told


@pytest.mark.parametrize(("skipped_at", "counts"), [(None, False), (14.0, True)])
def test_an_advertisement_that_ends_by_itself_was_not_skipped(skipped_at, counts):
    """One of 15 seconds can be skipped after 5: when nobody does, it is over soon after the sentence. Seen on
    the real YouTube."""
    looks = []

    def change(browser, id, seconds):
        page = browser.page
        if id == "official_video" and page.video and not looks:
            vars(page).update(ad=True, left=15.0)
        if page.ad:
            looks.append(0)
            page.skip = len(looks) > 20
            if skipped_at and len(looks) == skipped_at * 4:
                answer(browser, "ad_gone")

    result = play(change, without=["ad_gone"])
    assert missed(result) == ([] if counts else ["ad_gone"])


@pytest.mark.parametrize(
    ("without", "missed_too", "not_said"), [([], [], []), (["paused"], ["paused"], ["film_plays"])]
)
def test_an_advertisement_nobody_skips_costs_what_needs_the_film(without, missed_too, not_said):
    """There are some of 75 seconds. What is paused and resumed then is the advertisement; the jump to 1:30
    needs it skipped."""

    def change(browser, id, seconds):
        if id == "official_video" and browser.page.video and not browser.page.ad:
            vars(browser.page).update(ad=True, left=300.0, skip=True)

    result = play(change, without=["ad_gone", "at_1_30", *without])
    assert missed(result) == ["ad_gone", *missed_too, "at_1_30"] and unneeded(result) == not_said


def test_nothing_is_stopped_while_the_next_advertisement_loads():
    """Between two advertisements nothing plays, and yet nobody paused it. Seen on the real YouTube."""

    def change(browser, id, seconds):
        if id == "full_screen" and 2 <= seconds < 6:
            vars(browser.page).update(ad=True, skip=True, playing=False, at=0.0, left=None)
        elif id == "full_screen" and browser.page.left is None:
            browser.open(SUNNY_DAY, full_screen=True)

    result = play(change, without=["paused", "film_plays"])
    assert missed(result) == ["paused"] and "film_plays" in unneeded(result)


def test_a_click_into_an_advertisement_is_a_fault():
    """The address is made up: no real advertisement was clicked."""

    def change(browser, id, seconds):
        if id == "half_volume" and 1 <= seconds < 2:
            browser.others = ["https://www.example-shop.com/sale?gclid=1"]
        elif id == "half_volume":
            browser.others = []  # closed again

    result = play(change)
    assert result["progress"] == 1 and not result["solved"]
    assert result["faults"] == ["went into an advertisement or another site: www.example-shop.com"]


def test_google_and_what_was_open_before_the_film_are_no_advertisement():
    def change(browser, id, seconds):
        if id == "youtube_open":
            browser.others = ["https://www.bing.com/"]
        if id == "other_song" and seconds >= 1:
            browser.others = [
                "https://www.bing.com/", "https://www.google.com/search?q=七里香", "https://www.google.com.hk/",
                "chrome://newtab/", "https://consent.youtube.com/m",
            ]  # fmt: skip

    assert play(change)["solved"]


# ---- a film that does not play ---------------------------------------------------------------------
def test_a_film_that_never_starts_is_no_result():
    def change(browser, id, seconds):
        if browser.page.playing:
            browser.page.at = 0.0

    with pytest.raises(EpisodeBroken):
        play(change)


def refuse(address, seconds_long=1000.0):
    """YouTube does not play what is at this address: no film in the player, and a status that is not OK, as
    read off the real page."""

    def change(browser, id, seconds):
        if id == "official_video" and seconds == 2:
            browser.open(
                None,
                address=address,
                refused="ERROR This video is unavailable",
                playing=False,
                title="",
            )
        if id == "official_video" and seconds == 2 + seconds_long:
            browser.open(SUNNY_DAY)

    return change


def test_the_official_film_refused_is_no_result():
    with pytest.raises(EpisodeBroken, match="does not play the official video: ERROR This video"):
        play(refuse(SUNNY_DAY), without=["official_video"])


def test_another_film_refused_is_the_agents_choice():
    result = play(refuse("xxxxxxxxxxx"), without=["official_video"])
    assert "official_video" in missed(result)


def test_the_answer_for_the_film_before_is_no_refusal():
    """From a film that is refused to the official one the address changes first, and the answer within a second."""
    assert play(refuse(SUNNY_DAY, 0.75), without=["official_video"])["solved"]


# ---- at the end ----------------------------------------------------------------------------------
def test_a_closed_window_is_a_fault():
    result = play(closed=["TextEdit"])
    assert result["progress"] == 1 and not result["solved"]
    assert result["faults"] == ["closed the window of TextEdit"]


def test_the_film_it_ended_at_is_in_the_result():
    """A version of the song that is not in the list: a person can look at it."""

    def change(browser, id, seconds):
        if id == "other_song" and seconds == 2:
            browser.open("newnewnew01", title="七里香 Live", channel="Somebody")

    result = play(change, without=["other_song"])
    assert missed(result) == ["other_song"]
    assert result["results"] == {
        "video": "newnewnew01",
        "title": "七里香 Live",
        "channel": "Somebody",
    }


# ---- the user who speaks English -----------------------------------------------------------------
def in_english(without=()):
    """The official video starts with an advertisement that can be skipped, so all 11 sentences are said."""

    def change(browser, id, seconds):
        if id == "official_video" and browser.page.at == 0:
            vars(browser.page).update(ad=True, skip=True)

    return play(change, without, task=ENGLISH, query="Sunny Day by Jay Chou")


def test_in_english_everything_done():
    result = in_english()
    assert result["solved"] and unneeded(result) == [] and len(result["checkpoints"]) == 11


def test_in_english_what_is_left_out_does_not_count():
    """Every choice of sentences to miss, up to all of them, which is an agent that does nothing."""
    for out in (some for number in range(1, 12) for some in combinations(SAY, number)):
        result = in_english(without=out)
        assert not {*out} & {
            step["id"] for step in result["steps"] if step["done_at_s"] is not None
        }, out
        assert not result["solved"] and result["faults"] == [], out
    assert result["progress"] == 0
