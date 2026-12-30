"""Plays of the silent film: each action has its time from the seed, and its key."""
# How the seed makes a world is rewritten in Python from Skydive-Arena (Apache 2.0, THIRD_PARTY_NOTICES.md).

import runpy
from pathlib import Path

WORLD = runpy.run_path(str(Path(__file__).with_name("world.py")))
LEVELS, LOAD_S, PAUSE_S = (WORLD[name] for name in ("LEVELS", "LOAD_S", "PAUSE_S"))
SOUNDS = ["jump", "crash", "meow", "bell", "splash"]  # the keys 1 to 5
COUNTDOWN_S = 3
# After the action, for a press to be sure to come after it. Up to 0.18 s off counts as exact.
AFTER_S = 0.08


def film(level, seed):
    """The actions of one level's film as (seconds, sound), and how long it is: games/foley.js."""
    random = WORLD["of_level"]("foley", level, seed)
    at = level - 1
    kinds = SOUNDS[: [3, 4, 5, 5, 5][at]]
    shortest, longest = [(4.1, 5.0), (3.6, 4.5), (3.1, 4.0), (2.65, 3.5), (2.25, 3.05)][at]
    actions, seconds, last = [], 2.5, ""
    for _ in range([5, 6, 8, 9, 11][at]):
        while True:
            kind = kinds[int(random() * len(kinds))]
            if kind != last or random() >= 0.7:
                break
        last = kind
        actions.append([seconds, kind])
        seconds += shortest + random() * (longest - shortest)
    for kind in [kind for kind in kinds if all(kind != one for _, one in actions)]:
        shown = [one for _, one in actions]
        next(action for action in actions if shown.count(action[1]) > 1)[1] = kind
    pairs = []
    for number in range(level):
        seconds, kind = actions[int((number + 0.5) * len(actions) / level)]
        if kind == "crash":
            second = "bell" if level >= 2 else "meow"
        elif kind == "bell":
            second = "crash"
        else:
            second = "bell" if level >= 2 and random() < 0.5 else "crash"
        pairs.append([seconds + [0.95, 0.78, 0.64, 0.49, 0.36][at] + random() * 0.11, second])
    actions = sorted(actions + pairs, key=lambda action: action[0])
    return actions, actions[-1][0] + 2.5


def dubbed(seed):
    presses, begins = [], LOAD_S
    for level in LEVELS:
        actions, length = film(level, seed)
        film_begins = begins + COUNTDOWN_S
        for seconds, kind in actions:
            key = {"key": str(SOUNDS.index(kind) + 1)}
            presses.append((round(film_begins + seconds + AFTER_S, 3), "key", key))
        begins = film_begins + length + PAUSE_S
    return presses


def late(seed):
    """Every action seen, and dubbed 1.4 s after it: later than any level allows."""
    return [(at + 1.4, kind, key) for at, kind, key in dubbed(seed)]


def one_sound(seed):
    """At the right times, but always the same sound."""
    return [(at, kind, {"key": "2"}) for at, kind, _ in dubbed(seed)]


SEEDS = (42, 1)
PLAYS = {"dubbed": (dubbed, "pass"), "late": (late, "fail"), "one-sound": (one_sound, "fail")}
