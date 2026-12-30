"""MiniWoB++ (arXiv 1802.08802, Farama): small web pages with an instruction on each and a countdown of 10 to
30 seconds that runs on while the agent thinks."""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path

from kit import Git, TaskFolder

SOURCES = (
    Git(
        "https://github.com/Farama-Foundation/miniwob-plusplus",
        "9817e4c9618092f2db8962e13690ed718d3f4db8",
    ),
)
HERE = Path(__file__).parent
# The words of a task stand on its page and change with the seed.
WORDS = "Do what the yellow box at the top of the page says."
# The reward is 1 for a task done right, and that is asked for (get_binary_reward in miniwob/reward.py), but
# for these: here it says how near the answer came or how much was caught, and 1 is out of reach. From where on
# that counts as done the library leaves to its user (get_thresholded_reward).
ENOUGH = {
    "bisect-angle": 0.8,  # a tenth of the angle beside its middle
    "circle-center": 0.8,  # a fifth of the radius beside the centre
    "find-midpoint": 0.8,  # 6 of the page's 160 pixels beside it
    "right-angle": 0.9,  # 9 degrees off
    "use-colorwheel": 0.9,  # the colour that is chosen at the start comes to 0.86 for purple
    "use-colorwheel-2": 0.95,  # and here to 0.9 or more at one seed in thirty
    "chase-circle": 0.5,  # half of the time in the circle
    "moving-items": 0.5,  # 8 of 10 caught
}
LEFT_OUT = {
    "hover-shape": "nothing one does there is ever rewarded",
    # Tried in today's Chrome, also at the page's own size: a click on an item counts in the second in which the
    # menu unfolds, and not after it.
    "click-pie": "its menu takes no click once it stands still",
    "click-pie-nodelay": "its menu takes no click",
}
# People wrote the sentences of these pages. In five of 158 the sender and the receiver have changed places, so that
# who does what the sentence says is told it was wrong. They are turned round here.
SENTENCES = "common/special/email-inbox-nl"
TURNED = (
    "Find the email from DEST and forward it to NAME.",
    "Find yesterday's emails from DEST and forward them to NAME.",
    "Forward DEST's email from yesterday to NAME.",
    "Forward all messages from DEST to NAME.",
    "Send NAME the message from DEST.",
)
# The library has no environment for the pages on which the agent has to wait for something to happen
# (docs/_scripts/gen_env_list.py). Of those it has, the price on this one changes by itself.
MOVES_TOO = {"stock-market"}
# What a look may add to the page's own countdown, which is to end the episode and not tide's.
AFTER_S = 2


def _sentences(file: Path) -> str:
    text = file.read_text()
    for line in TURNED:
        right = line.replace("DEST", "?").replace("NAME", "DEST").replace("?", "NAME")
        text = text.replace(f'"{line}"', f'"{right}"')
    return text


def tasks(bench: Path, limit_s: str = "") -> Iterator[TaskFolder]:
    """``limit_s``: seconds for every task instead of the page's own."""
    html = bench / "miniwob/html"
    core = (html / "core/core.js").read_text()
    environments = (bench / "miniwob/envs/miniwob_envs.py").read_text()
    for file in sorted((html / "miniwob").glob("*.html")):
        name, page = file.stem, file.read_text()
        if name in LEFT_OUT:
            continue
        [own_ms] = re.findall(r"^core\.EPISODE_MAX_TIME = (\d+)", page, re.MULTILINE) or re.findall(
            r"^core\.EPISODE_MAX_TIME = (\d+)", core, re.MULTILINE
        )
        seconds = int(limit_s or int(own_ms) // 1000)
        address = f"index.html?task={name}" + (f"&limit_s={limit_s}" if limit_s else "")
        # The files it names, and of a library its whole folder.
        needed = re.findall(r'\.\./(common/special/[^/"]+|(?:core|common)/[^/"]+)', page)
        yield TaskFolder(
            name=name,
            say=[{"id": "done", "text": WORDS, "limit_s": seconds + AFTER_S}],
            grade=(HERE / "grade.py")
            .read_text()
            .replace("ENOUGH = 1", f"ENOUGH = {ENOUGH.get(name, 1)}"),
            desktop={
                "serve": {
                    "command": ["python3", "held_page.py", "site", address],
                    "begin": "/begin",
                }
            },
            environment={
                "held_page.py": HERE.parent / "held_page.py",
                "site/index.html": HERE / "index.html",
                f"site/miniwob/{file.name}": file,
                **{f"site/{path}": html / path for path in dict.fromkeys(needed)},
                **(
                    {
                        f"site/{SENTENCES}/templates.js": _sentences(
                            html / SENTENCES / "templates.js"
                        )
                    }
                    if SENTENCES in needed
                    else {}
                ),
            },
            tide={"observations": ["screenshot"]},
            origin={
                "id": f"miniwob/{name}",
                "moves": f'subdomain = "{name}"' not in environments or name in MOVES_TOO,
            },
        )
