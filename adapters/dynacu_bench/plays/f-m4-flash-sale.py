"""Scripted plays: actions at fixed times, without a model, and how each must end."""

# Pixels of the Linux desktop, read off a screenshot
FIELD, APPLY = {"x": 1197, "y": 369}, {"x": 1355, "y": 369}


def _with(code):
    # The pop-up stands from 6 to 10 s.
    return [(11, "click", FIELD), (12, "type", {"text": code}), (13, "click", APPLY)]


def reference(seed):
    return _with("FLASH40")


def misread(seed):
    return _with("FLASH4O")  # the letter


# The page is the same at every seed.
SEEDS = (42,)
PLAYS = {"reference": (reference, "pass"), "misread": (misread, "fail")}
