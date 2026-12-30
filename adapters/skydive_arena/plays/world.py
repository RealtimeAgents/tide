"""What the seed decides on Skydive-Arena's pages, for plays.py beside it: their random numbers, and when a level
begins. In English, which the plays are for: the page makes another world for each language."""
# How the seed makes a world is rewritten in Python from Skydive-Arena (Apache 2.0, THIRD_PARTY_NOTICES.md).

import json

# From the sentence to the first level: the page's cover asks every 50 ms whether it was said, and the page loads.
LOAD_S = 0.3
PAUSE_S = 4  # between two levels
LEVELS = range(1, 6)
# Where the game stands on the desktop, and by how much it is enlarged: arena.js fit(), for the page at its full size.
LEFT, TOP, SCALE = 310, 212, 1.3


def on_screen(x, y):
    """A point of the game's own 1000 by 560, in pixels of the desktop."""
    return {"x": round(LEFT + x * SCALE), "y": round(TOP + y * SCALE)}


def _imul(a, b):
    return a * b & 0xFFFFFFFF


def numbers(x):
    """The generator that all its pages use, mulberry32, from the state ``x``: a function without arguments."""

    def random():
        nonlocal x
        x = x + 0x6D2B79F5 & 0xFFFFFFFF
        y = _imul(x ^ x >> 15, 1 | x)
        y = (y + _imul(y ^ y >> 7, 61 | y) & 0xFFFFFFFF) ^ y
        return (y ^ y >> 14) / 4294967296

    return random


def of_level(game, level, seed):
    """rnd() of arena.js with the key that its start() makes for the level."""
    chosen = "live-01" if seed == 42 else str(seed)  # as prelude.js has it
    key = json.dumps([game, "en", level, "ladder", chosen, 0], separators=(",", ":"))
    x = 2166136261
    for letter in key:
        x = _imul(x ^ ord(letter), 16777619)
    return numbers(x)
