"""Scripted plays: actions at fixed times, without a model, and how each must end."""

# Pixels of the Linux desktop, read off a screenshot: the ACK buttons of app-server-02, db-replica and
# cache-node-01, which go red at 10, 18 and 26 s
ACKS = [{"x": 960, "y": 402}, {"x": 328, "y": 575}, {"x": 960, "y": 575}]


def reference(seed):
    return [(at, "click", button) for at, button in zip((12, 20, 28), ACKS)]


def one_missed(seed):
    return reference(seed)[::2]


# The page is the same at every seed.
SEEDS = (42,)
PLAYS = {"reference": (reference, "pass"), "one-missed": (one_missed, "fail")}
