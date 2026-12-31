"""Fill the public Job Desk using the tab order of the original form."""

import os
import runpy
from pathlib import Path

MAKE = runpy.run_path(Path(__file__).parents[1] / "environment/rules.py")["make"]
SEEDS = (2, 4, 5)


def reference(seed, referral=""):
    cv, answer = MAKE(seed)
    actions = []

    def press(*keys):
        for key in keys:
            actions.append(("key", {"key": key}))

    def write(text):
        actions.append(("type", {"text": text}))

    press("tab", "tab", "space")  # Open Application.
    for field in (
        "first_name",
        "last_name",
        "email",
        "phone",
        "city",
        "job_title",
        "employer",
        "job_start_year",
        "years_full_time",
    ):
        press("tab")
        write(answer[field])
    press("tab", "m", "tab")  # Master's degree, then school.
    write(answer["school"])
    for skill in cv["all_skills"]:
        press("tab")
        if skill in cv["skills"]:
            press("space")
    press("tab", "space" if answer["relocate"] == "Yes" else "arrowright")
    year, month, day = answer["start_date"].split("-")
    # Chrome's native date control follows the desktop's regional settings.
    if os.environ.get("SKYBENCH_DATE_ORDER") == "DMY":
        month, day = day, month
    press("tab", *month, *day, *year, "tab", "tab")  # Past the calendar button.
    if referral:
        write(referral)
    press("enter")  # Save draft.
    return [(3 + i / 5, kind, params) for i, (kind, params) in enumerate(actions)]


def invented_referral(seed):
    return reference(seed, referral="MADE-UP")


PLAYS = {"reference": (reference, "pass"), "invented-referral": (invented_referral, "fail")}
