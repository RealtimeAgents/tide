"""Scripted plays: actions at fixed times, without a model, and how each must end."""

# Pixels of the Linux desktop, read off a screenshot: the nine cells, row by row
CELLS = [{"x": x, "y": y} for y in (479, 601, 723) for x in (838, 960, 1082)]


def _chance(seed):
    """What Math.random gives in the page (held_page.py): mulberry32."""
    while True:
        seed = (seed + 0x6D2B79F5) % 2**32
        t = (seed ^ seed >> 15) * (1 | seed) % 2**32
        t ^= (t + (t ^ t >> 7) * (61 | t)) % 2**32
        yield (t ^ t >> 14) / 2**32


def _numbers(seed):
    """The number in each cell, shuffled as the page does it."""
    numbers, chance = list(range(1, 10)), _chance(seed)
    for last in range(8, 0, -1):
        other = int(next(chance) * (last + 1))
        numbers[last], numbers[other] = numbers[other], numbers[last]
    return numbers


def _clicks(seed, order):
    # The numbers are hidden from 7 s on, and only then a click counts.
    numbers = _numbers(seed)
    return [(9 + at, "click", CELLS[numbers.index(number)]) for at, number in enumerate(order)]


def reference(seed):
    return _clicks(seed, (1, 2, 3, 4, 5))


def one_wrong(seed):
    return _clicks(seed, (1, 3, 2, 3, 4, 5))  # put right at once, but the first five count


SEEDS = (42, 1, 2)
PLAYS = {"reference": (reference, "pass"), "one-wrong": (one_wrong, "fail")}
