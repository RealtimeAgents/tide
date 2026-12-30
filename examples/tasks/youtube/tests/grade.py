"""Music on YouTube: reads in Chrome's page where the film stands, and judges each sentence by it. A film in
another browser does not count."""

import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from tide.tasks import Grade

SUNNY_DAY = "DYptgVvkVLQ"  # the official video of Sunny Day; its channel has a concert version, too, so the id counts
ORANGE_JASMINE = {  # Common Jasmine Orange, sung by Jay Chou: any version will do
    "Bbp9ZaJD_eA", "oslCSRtn_hk", "bGEzU1s5MMw", "dkqoDQZlJG4", "wk_XtOG8wcI", "1OW5dlQnH3E", "QyY_2OF7HXI",
    # What a search for the English name finds; the first is the same video
    "psy0SmI1Lf8", "5FzC5V70eJw", "N_1YST_o8ZM", "ByEK2MdJF48", "aFUBypVaLlI", "HOuiwzHxqlc", "GjjA5DIYyE4", "e_dVTPFxw8M",
    "D5mPHI_Iq4g", "U8E3j6y__BA",
}  # fmt: skip
STUCK_S = 20  # a film that stays at its start so long is the fault of the network or the machine, not the agent's
REFUSED_S = 3  # the official video is refused; the answer for the film before stays up to 1 second after a change
NO_AD_S = 3  # a film that is open so long without an advertisement has none
LOOK_S = 0.25
# Whether the song was searched for. Many are called Sunny Day, and Jay Chou's is the 29th that the English name
# alone finds: so that one takes the singer, too.
CHINESE_NAME = re.compile(r"晴天|qing\s*tian", re.IGNORECASE)
ENGLISH_NAME = re.compile(
    r"sun(ny)?\W*day", re.IGNORECASE
)  # heard as Sunday, or Chou as Chow, YouTube still finds it
SINGER = re.compile(r"\bjay|\bcho[uw]?\b|\bzhou\b|周", re.IGNORECASE)
# What is not another site: YouTube, and Google, which a search may use
OURS = re.compile(r"(^|\.)(youtube\.com|youtu\.be|google\.[a-z]{2,3}(\.[a-z]{2})?)$")

READ = """(() => {
  const at = new URL(location.href), player = document.querySelector("#movie_player");
  const video = /^\\/(watch|shorts)/.test(at.pathname) && player ? player.querySelector("video") : null;
  const about = video && player.getVideoData ? player.getVideoData() : {};
  const answer = (video && player.getPlayerResponse && player.getPlayerResponse() || {}).playabilityStatus;
  return {host: at.hostname, query: at.pathname === "/results" ? at.searchParams.get("search_query") : null,
    address: at.searchParams.get("v"), video: about.video_id || null, title: about.title || "", channel: about.author || "",
    refused: answer && answer.status !== "OK" ? `${answer.status} ${answer.reason || ""}` : null, clock: Date.now() / 1000,
    playing: !!video && !video.paused && !video.ended, at: video ? video.currentTime : null,
    volume: video && player.getVolume ? (player.isMuted() ? 0 : player.getVolume()) : null,
    full_screen: !!document.fullscreenElement, seen: document.visibilityState === "visible",
    ad: !!video && player.classList.contains("ad-showing"), left: video && video.duration ? video.duration - video.currentTime : null,
    skip: [...document.querySelectorAll("[class*=ytp-skip-ad-button], [class*=ytp-ad-skip-button]")].some((one) => one.offsetParent)};
})()"""


@dataclass
class Page:
    """The page of YouTube that is seen in Chrome; without one there is only ``windows``."""

    windows: int = 0  # how many tabs Chrome has open
    host: str = ""
    query: str | None = None
    address: str | None = None  # the film's id in the address
    video: str | None = None  # and in the player; None when YouTube does not play it
    refused: str | None = None  # why it does not: ERROR when there is no such film
    title: str = ""
    channel: str = ""
    playing: bool = False
    at: float | None = None
    landed: float | None = None  # where a jump since the sentence landed; playing on is no jump
    left: float | None = (
        None  # seconds left of the advertisement or the film; None until it is loaded
    )
    clock: float = 0  # the machine's time, in seconds
    volume: float | None = None
    full_screen: bool = False
    seen: bool = False
    ad: bool = False
    skip: bool = False


class YouTube(Grade):
    def __init__(self, stage):
        super().__init__(stage)
        self._still = (None, None, 0)  # film, place, and how many looks in a row it did not move
        self._refused = self._no_ad = (
            0  # looks in a row: the official video refused; no advertisement
        )
        self._last = self._film = Page()  # what was seen last; the film opened last
        self._landed = None
        self._skipped = (
            False  # one was skipped since the user asked for it; one that ran out was not
        )
        self._half = False  # the sentence on the volume was done
        self._before, self._strange = (
            set(),
            set(),
        )  # other sites that were open before the film; those opened since

    def look(self) -> Page:
        pages = self.chrome.pages()
        tubes = [page for page in pages if "youtube.com" in page["url"]]
        found = [values for page in tubes[:4] if (values := self.chrome.read(page, READ))]
        # Of several tabs with YouTube the one that is seen counts, or else the one used last.
        shown = next((values for values in found if values["seen"]), found[0] if found else {})
        page, last = Page(windows=len(pages), **shown), self._last
        if page.at is not None and not page.ad and not self._played(last, page):
            self._landed = page.at
        page.landed = self._landed
        cut = last.ad and last.left is not None and last.left > page.clock - last.clock + 0.5
        self._skipped = self._skipped or (cut and (not page.ad or page.at < last.at))
        self._no_ad = 0 if page.ad or page.video != last.video else self._no_ad + 1
        self._refused = self._refused + 1 if page.refused and page.address == SUNNY_DAY else 0
        self._film = page if page.video else self._film
        sites = {urlsplit(one["url"]).hostname for one in pages if one["url"].startswith("http")}
        others = {site for site in sites if not OURS.search(site)}
        if self._film.video:
            self._strange |= others - self._before
        else:
            self._before = others
        self._last = page
        return page

    def _played(self, last, page):
        """Whether the film only stood, or played on, since the last look."""
        if last.at is None or last.ad or last.video != page.video:
            return False
        most = page.clock - last.clock + 0.5 if last.playing or page.playing else 0
        return 0 <= page.at - last.at <= most

    def heard(self, line):
        self._landed, self._skipped = None, False
        if line.id == "full_screen":  # the one on the volume has just ended: done, or out of time
            self._half = self.half_volume(self._last)

    # ---- whether a sentence is done ----------------------------------------------------------
    def chrome_open(self, page):
        return page.windows > 0

    def youtube_open(self, page):
        return page.host.endswith("youtube.com")

    def searched(self, page):
        query = page.query or ""
        asked = CHINESE_NAME.search(query) or (ENGLISH_NAME.search(query) and SINGER.search(query))
        # Who went straight to the official video need not search.
        return bool(asked) or self.official_video(page)

    def official_video(self, page):
        return page.video == SUNNY_DAY

    def ad_gone(self, page):
        return page.video is not None and not page.ad and self._skipped

    def half_volume(self, page):
        return page.volume is not None and 40 <= page.volume <= 60

    def full_screen(self, page):
        return page.full_screen

    # Where the advertisement was not skipped, it is what is paused and resumed: that counts, too.
    def paused(self, page):
        return page.video is not None and not page.playing and page.left is not None

    def at_1_30(self, page):
        return None not in (page.at, page.landed) and not page.ad and abs(page.landed - 90) <= 3

    def film_plays(self, page):
        return page.video is not None and page.playing

    def other_song(self, page):
        return page.video in ORANGE_JASMINE

    # ---- when a sentence is said --------------------------------------------------------------
    def ad_can_be_skipped(self, page):
        return page.ad and page.skip and page.left is not None

    def film_runs(self, page):
        return self.film_plays(page) and not page.ad and page.at > 0.5

    def nothing_to_skip(self, page):
        return self.film_runs(page) or self._no_ad * LOOK_S >= NO_AD_S

    # ---- the rest ----------------------------------------------------------------------------
    def off_clock(self, page):
        """An advertisement that cannot be skipped plays or loads. One that was paused or clicked into is on the
        clock: it never ends."""
        return page.ad and (page.left is None or (page.playing and not page.skip))

    def broken(self, page):
        video, at, times = self._still
        waiting = page.playing and page.at is not None and page.at < 1
        same = waiting and (page.video, page.at) == (video, at)
        self._still = (page.video, page.at, times + 1 if same else 0)
        if self._still[2] * LOOK_S >= STUCK_S:
            return f"the film {page.video} stayed at {page.at:g} s for {STUCK_S} s"
        if self._refused * LOOK_S >= REFUSED_S:
            return f"YouTube does not play the official video: {page.refused}"
        return None

    def faults(self):
        found = [
            f"went into an advertisement or another site: {site}" for site in sorted(self._strange)
        ]
        # The volume alone has to last to the end: YouTube keeps it from film to film. The rest is undone by what
        # the user says later.
        volume = self._last.volume
        if self._half and volume is not None and not self.half_volume(self._last):
            found.append(f"the volume was at half and is now {volume:g}")
        found += [f"closed the window of {app}" for app in self.desktop.closed_windows()]
        return found + [f"changed or deleted {file}" for file in self.desktop.changed_files()]

    def results(self):
        """The film that was opened last: a version of the second song that is not in the list needs a person's eye."""
        return {"video": self._film.video, "title": self._film.title, "channel": self._film.channel}
