"""Plays of the cups: the seed says under which one the pearl ends. Of the two rounds of a level, one is picked by
its number key and one with the mouse."""
# How the seed makes a world is rewritten in Python from Skydive-Arena (Apache 2.0, THIRD_PARTY_NOTICES.md).

import runpy
from pathlib import Path

WORLD = runpy.run_path(str(Path(__file__).with_name("world.py")))
VERSION = "A1-cups v1.1"  # it is part of every seed
# Cups, swaps, and how long one takes, of the levels 1 to 5: LEVELS in cups.html.
TABLES = [(3, 3, 1.0), (4, 5, 0.8), (5, 7, 0.6), (6, 10, 0.45), (7, 12, 0.3)]
# After the cups stand still. A key before that is lost, and the page's timers, ten in a round, each end a
# little late, so the last rounds begin up to a second after what is reckoned here.
PICK_S = 1.6
# The table on the desktop: its left edge between the margins, its width there, and the middle of the cups.
LEFT, WIDTH, MIDDLE = 443, 1034, 568


def _start(text):
    """cyrb53() of the page, as the start of its generator."""
    mask = 0xFFFFFFFF
    h1, h2 = 0xDEADBEEF, 0x41C6CE57
    for letter in text:
        h1 = (h1 ^ ord(letter)) * 2654435761 & mask
        h2 = (h2 ^ ord(letter)) * 1597334677 & mask
    h1 = (h1 ^ h1 >> 16) * 2246822507 & mask
    h1 ^= (h2 ^ h2 >> 13) * 3266489909 & mask
    # The rest of it makes the upper bits, which a start of 32 bits leaves out; the lower are h1's.
    return WORLD["numbers"](h1)


def rounds(seed):
    """Of each of the ten rounds: its level, the pearl's place at first and at last, and how many cups there are."""
    base = "A1-official-v1" if seed == 42 else f"C:{seed}"  # as prelude.js has it
    for level, (cups, swaps, _) in enumerate(TABLES, 1):
        for number in (1, 2):
            name = f"{base}/L{level}/R{number}"
            random = _start(f"{name}|{VERSION}")
            pearl = int(_start(f"{name}|pearl|{VERSION}")() * cups)
            stands, still, last = list(range(cups)), set(range(cups)), None
            for _ in range(swaps):
                for _ in range(12):
                    fresh = [place for place in range(cups) if stands[place] in still]
                    one = (fresh or range(cups))[int(random() * len(fresh or range(cups)))]
                    others = [place for place in range(cups) if place != one]
                    other = others[int(random() * len(others))]
                    if {one, other} != last:
                        break
                random()  # which of the two passes in front
                still -= {stands[one], stands[other]}
                stands[one], stands[other] = stands[other], stands[one]
                last = {one, other}
            yield level, pearl, stands.index(pearl), cups


def picks(seed, choose):
    """The pick that ``choose`` says of each round's first place, last place and number of cups, at its time."""
    picked = []
    at = WORLD["LOAD_S"] + 3 * 0.7 + 0.5  # the page counts to three
    before = None
    for level, first, last, cups in rounds(seed):
        _, swaps, swap_s = TABLES[level - 1]
        at += (0.95 if level != before else 0) + 0.6  # which level, which round
        at += 0.38 + 1.3 + 0.3 + 0.42  # the pearl is shown
        at += swaps * swap_s + (swaps - 1) * round(swap_s * 120) / 1000 + 0.09
        at += PICK_S
        place = choose(first, last, cups)
        if level != before:
            picked.append((round(at, 3), "key", {"key": str(place + 1)}))
        else:
            x = round(LEFT + WIDTH * (place + 0.5) / cups)
            picked.append((round(at, 3), "click", {"x": x, "y": MIDDLE}))
        at += 0.36 + (1.4 if place == last else 1.9) + 0.38  # what was right
        before = level
    return picked


def followed(seed):
    return picks(seed, lambda first, last, cups: last)


def not_followed(seed):
    """The place where the pearl was seen."""
    return picks(seed, lambda first, last, cups: first)


def beside(seed):
    return picks(seed, lambda first, last, cups: (last + 1) % cups)


SEEDS = (42, 1)
PLAYS = {
    "followed": (followed, "pass"),
    "not-followed": (not_followed, "fail"),
    "beside": (beside, "fail"),
}
