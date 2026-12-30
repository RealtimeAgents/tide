"""Plays of the penguin. The seed says where the gaps and the icicles are, and how it walks then follows. A bridge is
drawn from bank to bank, and a roof under an icicle, as soon as the far end of it is on the screen."""
# How the seed makes a world is rewritten in Python from Skydive-Arena (Apache 2.0, THIRD_PARTY_NOTICES.md).

import math
import runpy
from pathlib import Path

WORLD = runpy.run_path(str(Path(__file__).with_name("world.py")))
WIDTH = 1000  # of the game, in points of its own
STEP_S = 0.01
DRAG_S = 0.5  # what a drag is asked to take,
DRAW_S = 0.7  # and what it does
BETWEEN_S = 0.3  # two strokes
HOME_S = 2.7  # from the penguin's coming home to the end of the level, as measured


def level_of(number, seed):
    """Of a level: its gaps as (left, right, y of the left bank, y of the right one), its icicles as (x, y of the
    bank below), and where its home is and its end. As games/penguin.js makes them."""
    random = WORLD["of_level"]("penguin", number, seed)
    hard = (number - 1) / 4

    def between(low, high):
        return low + (high - low) * random()

    count = [3, 3, 4, 4, 5][number - 1]
    kinds = ["plain"] * count
    if number >= 3:
        kinds[1] = "floe"
    if number >= 4:
        kinds[-1] = "floe"
    if number == 5:
        kinds[2] = "lift"
    x, y, gaps, banks = 380, 390, [], [(-400, 780, 390)]
    for at, kind in enumerate(kinds):
        if kind == "floe":
            width, step = between(300, 345), between(-40, 30)
        elif kind == "lift":
            width, step = between(225, 250), -between(120, 140)
        else:
            width = between(105 + 60 * hard, 140 + 95 * hard)
            step = (random() * 2 - 1) * (25 + 75 * hard)
        beyond = min(440, max(250, y + step))
        gaps.append((x, x + width, y, beyond))
        for _ in range(3 if kind == "plain" else 5):  # the fish, and what floats there
            random()
        x, y = x + width, beyond
        banks.append((x, 470 if at == count - 1 else between(210, 300), y))
        x += banks[-1][1]
    for _, width, _ in banks:
        for _ in range(8 * (3 + int(width / 120))):  # the cracks in the ice
            random()
    icicles, below = [], []
    wide = [bank for bank in banks[1:-1] if bank[1] >= 200]
    for at in range(min(number - 2, len(wide))):
        bank = wide[(at * 2 + int(random() * 2)) % len(wide)]
        if bank in below:
            bank = wide[at % len(wide)]
        if bank not in below:
            below.append(bank)
            icicles.append((bank[0] + bank[1] * between(0.42, 0.62), bank[2]))
    return gaps, icicles, banks[-1][0] + 150, x


def strokes(number, seed):
    """The strokes of a level as (seconds, [points of the game]), and when the penguin is at home."""
    gaps, icicles, home, end = level_of(number, seed)
    # A bridge is one straight line, longer than the gap, which leaves room for a page that is up to 0.4 s behind.
    # It ends above the far bank, or the penguin would stand before that one's edge.
    ways = [[(a - 45, y), (b + 45, z - 8)] for a, b, y, z in gaps]
    # Where the page itself shows the roof; right to left, away from the penguin that comes.
    ways += [[(x - 57, max(162, y - 132)), (x + 57, max(162, y - 132))] for x, y in icicles]
    ways.sort(key=lambda way: way[-1][0])
    usual = 58 + 30 * (number - 1) / 4  # its speed; downhill it slides
    # It sets off by itself then, or 0.7 s after the first bridge. That is drawn too late to matter, so that the walk
    # hangs on no stroke.
    sets_off = 6 - 2.5 * (number - 1) / 4
    drawn, second, free = [], 0.0, sets_off - 0.2
    walked, speed, seen = 150, usual, 0
    while walked < home:
        if ways and second >= free and ways[0][-1][0] + 10 < seen + WIDTH:
            way = ways.pop(0)
            (x1, y1), (x2, y2) = way
            # The picture moves on under the pointer.
            moves = usual * DRAW_S if seen > 0 else 0
            drawn.append((second, [(x1 - seen, y1), (x2 - seen - moves, y2)]))
            free = second + DRAW_S + BETWEEN_S
        second += STEP_S
        if second < sets_off:
            continue
        slope = next(((z - y) / (b - a) for a, b, y, z in gaps if a <= walked < b), 0)
        down = slope / math.hypot(1, slope)
        speed = max(usual, speed + (980 * down - 3.5 * (speed - usual)) * STEP_S)
        before, walked = walked, walked + speed / math.hypot(1, slope) * STEP_S
        # It slips about so far when it steps off a bridge.
        walked += 6 * sum(before < b + 45 <= walked for _, b, _, _ in gaps)
        seen += (min(end - WIDTH, max(0, walked - 300)) - seen) * 3.5 * STEP_S
    return drawn, second


def played(seed, shorter=0):
    """Each stroke of all levels as one drag, ``shorter`` than it should be."""
    actions, begins = [], WORLD["LOAD_S"]
    for number in WORLD["LEVELS"]:
        drawn, at_home = strokes(number, seed)
        for second, ((x1, y1), (x2, y2)) in drawn:
            start, end = WORLD["on_screen"](x1, y1), WORLD["on_screen"](x2 - shorter, y2)
            way = {"x1": start["x"], "y1": start["y"], "x2": end["x"], "y2": end["y"]}
            actions.append((round(begins + second, 3), "drag", {**way, "duration": DRAG_S}))
        begins += at_home + HOME_S + WORLD["PAUSE_S"]
    return actions


def bridged(seed):
    return played(seed)


def too_short(seed):
    """Every bridge ends before the far bank, and cannot be crossed."""
    return played(seed, shorter=80)


SEEDS = (42, 1)
PLAYS = {"bridged": (bridged, "pass"), "too-short": (too_short, "fail")}
