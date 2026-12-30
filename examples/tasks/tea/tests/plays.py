"""Scripted plays: actions at fixed times, without a model, and how each must end."""

import runpy
from pathlib import Path

SERVER = runpy.run_path(Path(__file__).parents[1] / "environment/server.py")
SEEDS = (42, 1, 2)
# Pixels of the Linux desktop, read off a screenshot
SWITCH = {"x": 960, "y": 400}
PLACES = [{"x": x, "y": 615} for x in (600, 840, 1080, 1320)]


def reference(seed):
    world = SERVER["World"](seed)  # what the seed decides
    on = 3
    off = on + (80 - SERVER["COLD"]) / world.degrees_per_s
    cups = off + 0.2  # the next look sees the kettle off, and the last sentence is said
    middle = [cups + (number + 0.5) * SERVER["CUP_S"] for number in range(5)]
    pours = [(at, "click", PLACES[place]) for at, place in zip(middle, world.places)]
    return [(on, "click", SWITCH), (off, "click", SWITCH), *pours]


def forgotten(seed):
    return reference(seed)[:1]  # switched on, and the water boils


PLAYS = {"reference": (reference, "pass"), "forgotten": (forgotten, "fail")}
