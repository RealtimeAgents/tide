"""The user's side of an episode: what is said to the agent, when, and whether it was then done.

People do not hand over a whole task at once. They say one thing, watch the screen, and say the next
when it is time. A task states its sentences as data (Line, in its task.toml) and reads the screen's
programs in its Grade; the Conversation says each sentence at its time and measures how long the agent
took.

All of it runs on tide's computer. The agent's machine never holds what counts as done.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from itertools import pairwise
from typing import IO, TYPE_CHECKING, Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from tide.tasks.user import Confirmation, User

if TYPE_CHECKING:
    from tide.tasks.grade import Grade

EVENTS = "events.jsonl"  # what happened in an episode, among its records
LOOK_EVERY_S = 0.25
# The longest that may lie between two looks. A longer gap would decide by itself whether a sentence
# was done in time: the shortest limit in use is 10 seconds. The longest in recorded episodes was 2.9
# seconds, on a Mac with twice as many programs at work as it has processors.
LONGEST_GAP_S = 5.0
# How long the one look at a sentence judged once may take: a check may start an application.
JUDGE_S = 120
# How an agent ends its work: with the task done, or saying that it cannot be done.
Said = Literal["done", "fail"]
# What ended a sentence that was said and not done: its time was up, also for one that a person did later; the
# task was over, by its Grade's lost(); the agent had finished, or a product's run.sh; the person gave it up;
# or the agent broke down on it.
Ended = Literal["time_limit", "task_over", "agent_finished", "given_up", "error"]


class EpisodeBroken(RuntimeError):
    """The episode cannot be judged: the machine or the network failed, not the agent."""


class Words(BaseModel):
    """A sentence in one language."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    text: str = Field(min_length=1)
    # How it is said aloud, when not as ``text`` stands: what to say, and between that the seconds
    # of silence, such as [Make a folder, 1.2, and move the pictures into it].
    spoken: tuple[str | float, ...] = ()

    @field_validator("spoken")
    @classmethod
    def _begins_and_ends_with_words(cls, spoken: tuple) -> tuple:
        # The clock starts at the end of the speech, so that must not be a silence.
        if spoken and not (isinstance(spoken[0], str) and isinstance(spoken[-1], str)):
            raise ValueError("must begin and end with something to say")
        if any(not isinstance(part, str) and part <= 0 for part in spoken):
            raise ValueError("a silence must be longer than 0 seconds")
        return spoken


class Line(Words):
    """One sentence. ``id``, ``when`` and ``unless`` name conditions, methods of the task's Grade
    that take the state look() returned and say whether they hold."""

    id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")  # the condition that means it is done
    text: str = ""  # only a single sentence may leave it to instruction.md (folder.py)
    limit_s: float = Field(gt=0, allow_inf_nan=False)
    # How long it must stay done, for what a program shows in passing; it counts from the beginning.
    hold_s: float = Field(default=0, ge=0, allow_inf_nan=False)
    # For what can be done more or less, such as the points of a game: numbers that rise. The method
    # ``id`` returns a number then, and each goal it reaches counts as a sentence does; this one does
    # not count beside them. It is over when the highest is reached, or its time is.
    goals: tuple[Annotated[int | float, Field(gt=0)], ...] = ()
    # once: nobody looks while the agent works, but once afterwards, when it says that it has finished or
    # its time is up. For a check that changes what it looks at, or takes long. The last sentence only.
    judged: Literal["always", "once"] = "always"
    # Say it once this has held for ``for_s`` seconds on end; without it, at once. A user who has
    # waited ``patience_s`` seconds longer than that says it anyway.
    when: str | None = None
    for_s: float = Field(default=0, ge=0, allow_inf_nan=False)
    patience_s: float = Field(default=10, ge=0, allow_inf_nan=False)
    # Do not say it when this holds first: the agent has seen to it unasked, or it never came up.
    unless: str | None = None
    # The user does not wait for the sentence before this one to be done: this is said while the agent works on
    # that, once ``when`` has held for ``for_s``. That one is over then and in no score, and the condition of
    # this one says how everything should stand. Where that one is done, or its time up, before ``when`` held,
    # this is never said, and missed.
    cuts_in: bool = False

    @model_validator(mode="after")
    def _goals_make_sense(self) -> Line:
        if any(higher <= lower for lower, higher in pairwise(self.goals)):
            raise ValueError("goals must rise")
        if self.goals and self.hold_s:
            raise ValueError("hold_s has no meaning with goals: one that was reached stays reached")
        if self.cuts_in and (self.when is None or self.unless):
            raise ValueError("a sentence that cuts in has a when, and no unless")
        if self.judged == "once" and (self.goals or self.hold_s):
            raise ValueError("a sentence that is judged once has neither goals nor hold_s")
        return self

    @property
    def longest_speech_s(self) -> float:
        """The longest it can take to say aloud; no voice needs half a second for a letter."""
        parts = self.spoken or (self.text,)
        return sum(0.5 * len(part) if isinstance(part, str) else part for part in parts)


def in_the_score(step: Mapping[str, Any]) -> bool:
    """Whether a sentence counts, by its Step or what an evaluation keeps of it: not one that need not be
    said, nor one that the next took the place of."""
    return not step["unneeded"] and step.get("cut_off_at_s") is None


@dataclass
class Goal:
    goal: float
    reached_at_s: float | None = None


@dataclass
class Step:
    """What became of a line. Times are seconds since the conversation began."""

    id: str
    text: str
    said_at_s: float | None = None
    # The end of its speech, where its clock starts; None for one that was not said aloud.
    said_until_s: float | None = None
    # When the agent got it; None for one it never got.
    handed_over_at_s: float | None = None
    # Its time was up before the agent got it: it still worked on an earlier one, or did not listen.
    not_handed_over: bool = False
    done_at_s: float | None = None
    # From the sentence to its condition, without time off the clock; 0 for one that held before
    # the speech was over.
    took_s: float | None = None
    off_clock_s: float = 0.0
    unneeded: bool = False
    # Of a person, whom no limit stops: done, but after the limit; and given up.
    late: bool = False
    skipped: bool = False
    lost: str | None = None  # why it could no longer be done, by the task's Grade
    failed: str | None = None  # why the agent, or what hands it over, broke down on it
    judged_once: bool = False
    cut_off_at_s: float | None = None  # when the next sentence cut in, which took its place
    # When it was over, done or not, unless the next one cut in; and what ended it when it was not done.
    ended_at_s: float | None = None
    ended: Ended | None = None
    # Of a line with goals, which is done when it reaches the highest: the highest number seen.
    goals: list[Goal] = field(default_factory=list)
    best: float | None = None
    # What the agent had the user confirm after this sentence and before the next.
    confirmations: list[Confirmation] = field(default_factory=list)

    @property
    def counts(self) -> bool:
        """Whether it is in the score."""
        return in_the_score(vars(self))

    def checkpoints(self) -> list[dict]:
        """What it is in the score: one step, or as many as it has goals."""
        if self.goals:
            return [
                {"id": f"{self.id} {one.goal}", "reached_at_s": one.reached_at_s}
                for one in self.goals
            ]
        return [{"id": self.id, "reached_at_s": None if self.late else self.done_at_s}]

    def shown(self) -> dict:
        """What the page of a person who plays shows of it, once it was said."""
        if self.done_at_s is None:
            over = "now" if self.ended_at_s is None and self.cut_off_at_s is None else "over"
            became = "skipped" if self.skipped else "lost" if self.lost else over
        else:
            became = "late" if self.late else "done"
        shown = {"id": self.id, "text": self.text, "became": became, "took_s": self.took_s}
        if self.judged_once:
            shown["judged_once"] = True
        if self.goals:
            goals = [
                {"goal": one.goal, "reached": one.reached_at_s is not None} for one in self.goals
            ]
            shown |= {"goals": goals, "best": self.best}
        return shown


def on_record(evaluation: dict) -> dict:
    """``evaluation`` as a trial keeps it: what became of each sentence is one word (RESULTS) and, where
    there is more to say, why; nothing stands there twice, and what is not known is not there at all."""
    left_out = ("steps", "notes", "first_missed", "took_s")
    kept = {name: value for name, value in evaluation.items() if name not in left_out}
    problems = evaluation.get("notes", evaluation.get("problems", []))
    return kept | {
        "steps": [_step_on_record(step) for step in evaluation["steps"]],
        "problems": problems,
    }


def in_one_sentence(grade: dict, text: str, ended_at_s: float) -> dict:
    """The ``grade`` of a task that notes no sentences, as those of an installed bench, with what a folder's has: the
    task is the one sentence ``text``. When it was done the grade does not say, and so nothing does."""
    solved = grade["resolved"]
    step = {"id": "task", "text": text, "result": "done" if solved else "missed"}
    return grade | {
        "solved": solved,
        "scored_by_task": True,
        "steps": [step | {"said_at_s": 0.0, "ended_at_s": round(ended_at_s, 2)}],
        "faults": [],
        "results": {
            name: own for name, own in grade.items() if name not in ("resolved", "progress")
        },
    }


# What became of a sentence, whoever was to do it, an agent or a person: done; some of its goals reached;
# not done in its time; or in no score, as in_the_score. Only what is sure and what the score needs: what
# else was seen is in ``why`` and the times, without a word on whose fault it was, which nobody can tell.
RESULTS = ("done", "partly", "missed", "not_counted")


def _step_on_record(step: dict) -> dict:
    if "result" in step:
        return step
    result, why = _became(step)
    kept = {"id": step["id"], "text": step["text"], "result": result}
    # Not there in a step of an older tide, which did not note it: nothing else tells it for sure.
    kept["ended"], kept["why"] = step.get("ended"), why
    kept["said_at_s"], kept["said_until_s"] = step["said_at_s"], step["said_until_s"]
    kept["handed_over_at_s"] = step["handed_over_at_s"]
    kept["first_action_s"] = step.get("acted_s")
    kept["done_at_s"], kept["took_s"] = step["done_at_s"], step["took_s"]
    kept["cut_off_at_s"], kept["ended_at_s"] = step.get("cut_off_at_s"), step.get("ended_at_s")
    kept["off_clock_s"] = step["off_clock_s"] or None
    if step["goals"]:
        goals = [{name: v for name, v in one.items() if v is not None} for one in step["goals"]]
        kept |= {"best": step["best"], "goals": goals}
    asked = step.get("confirmations") or ()
    kept["confirmations"] = [
        {name: v for name, v in one.items() if v is not None} for one in asked
    ] or None
    return {name: value for name, value in kept.items() if value is not None}


def _became(step: dict) -> tuple[str, str | None]:
    """What became of a sentence, and why; None where that says all of it."""
    if not in_the_score(step):
        cut_off = step.get("cut_off_at_s") is not None
        return "not_counted", "the next one was said instead" if cut_off else "it was not needed"
    if step["said_at_s"] is None:
        return "missed", "; ".join(filter(None, [step["lost"], "it was not said any more"]))
    if step["done_at_s"] is not None:
        return ("missed", "it was done after its time") if step["late"] else ("done", None)
    # Something broke, and then, with nobody at it, the task may have been lost as well.
    seen = [step.get("failed"), step["lost"], "the player gave it up" if step["skipped"] else None]
    if step["not_handed_over"] and not step.get("failed"):
        seen.append("its time was up before the agent took it")
    elif step.get("ended") == "time_limit":
        seen.append("its time was up")
    elif step.get("ended") == "agent_finished":
        seen.append("the agent had finished")
    reached = any(one["reached_at_s"] is not None for one in step["goals"])
    return "partly" if reached else "missed", "; ".join(filter(None, seen)) or None


class Conversation:
    """What the user says and what came of it, for whoever has a clock and a way to the agent::

        conversation.begin()
        while not conversation.over:
            ...                  # hand over what conversation.said has more by now
            conversation.look()  # as often as it can: tide does it four times a second
        conversation.judge()

    ``begin`` says the first sentence and ``look`` each later one, when it is time: its clock starts then.
    Whoever hands it over notes in its Step when, as ``handed_over_at_s``. An agent that gets it late has
    that much less time, as the user who sits there waits for it.

    With ``aloud`` a sentence takes time to be said, and its clock starts when ``spoken`` tells that it
    is over. The screen is looked at meanwhile.

    With ``gives_up`` the limits stop nobody, as people are timed to set them: a sentence is over when
    it is done or when that says so of it. One done after its limit is ``late`` and not counted as
    done. One with goals ends at its limit all the same: it is played for that time.

    A last sentence that is ``judged`` once is over when ``finished`` is told or its time is up. ``judge``
    then looks, for up to JUDGE_S: call it when nobody acts any more and the machine still runs. At one with
    another behind it ``look`` does that itself, before the user goes on; the agent waits meanwhile.

    ``record`` takes the events, a line of JSON each: what happened and when, with a ``kind``. What came
    of it is in the evaluation alone. ``user`` answers what the agent has them confirm (user.py); without
    one it cannot ask."""

    def __init__(
        self,
        lines: Sequence[Line],
        grade: Grade,
        *,
        now: Callable[[], float],
        aloud: bool = False,
        gives_up: Callable[[Line], bool] | None = None,
        user: User | None = None,
        off_clock_s: float = 0,
        record: IO[str] | None = None,
    ):
        self.lines = [line.model_copy(update={"text": grade.words(line)}) for line in lines]
        self._grade, self._now = grade, now
        self.aloud, self._gives_up, self._user = aloud, gives_up, user
        self._off_clock_left, self._record = off_clock_s, record
        self.steps = [
            Step(
                line.id,
                line.text,
                goals=[Goal(goal) for goal in line.goals],
                judged_once=line.judged == "once",
            )
            for line in self.lines
        ]
        self.said: list[tuple[Line, Step]] = []
        self.over = False
        self.notes: list[str] = []
        self._last_state: str | None = None  # as it was written down
        self.evaluation: dict | None = None  # once it is judged
        # After a sentence that is judged once: why the rest cannot be done.
        self._why_lost: str | None = None
        self._longest_gap = 0.0
        self._clock: float | None = (
            None  # when that of the sentence started; None while it is being said
        )
        self._finished = False  # the agent, with a sentence that is judged once
        self._judging = False  # such a sentence, and making ready for the next one
        self._ending = False  # something else ended it (end)
        self._last_one = False  # nothing more is said, whatever becomes of this sentence
        self._beginning = False
        self._claimed: Said | None = None  # how, in its own words
        self._received = 0  # how many of ``said`` the grade knows the agent has
        self._at = -1  # the sentence whose turn it is

    def begin(self) -> None:
        self._begin = self._now()
        self._beginning = True
        self._next()
        self._beginning = False
        self._looked = self._now()  # what the task did before its first sentence is no gap

    def look(self) -> bool:
        """Read the state once and decide what it means. True when it is a new sentence's turn, for
        which the next look is due at once: what it asks may be there already."""
        self._tell_what_was_received()
        if self._awaits_the_end():
            return self._leave_alone(self.lines[self._at], self.steps[self._at])
        state, now = self._grade.look(), self._now()
        gap, self._looked = now - self._looked, now
        self._longest_gap = max(self._longest_gap, gap)
        self._note_state(state)
        if gap > LONGEST_GAP_S:
            raise EpisodeBroken(f"Nothing was seen of the screen for {gap:.1f} s")
        server = self._grade.server
        if server is not None and not server.reachable():
            raise EpisodeBroken("The way to the task's server broke")
        if reason := self._grade.broken(state):
            raise EpisodeBroken(reason)
        if self._user is not None:
            self._confirm(self._user, now)
        line, step = self.lines[self._at], self.steps[self._at]
        if step.said_at_s is None:
            return self._wait(line, step, state, now)
        return self._watch(line, step, state, now)

    def finished(
        self,
        said: Said | None = None,
        *,
        in_its_words: bool = True,
        sentence: str | None = None,
        at_s: float | None = None,
    ) -> None:
        """The agent has finished with a sentence that is judged once, and ``said`` how. Of any other
        the state tells whether it is done, whatever the agent says; but one that the user would have cut in
        on is over with it, and what they would have said is never said. An agent that has not got the
        sentence yet has finished with an earlier one, which ends nothing. ``in_its_words``: whether it said
        so itself; what is only supposed is no event. Whoever knows it says with which ``sentence``, by its id, or
        when it said so, ``at_s``: by the time it is told here the next one may have been said."""
        if not (self._awaits_the_end() or self._may_be_cut_off()):
            return
        line, step = self.lines[self._at], self.steps[self._at]
        if self._judging or sentence not in (None, line.id):
            return
        if at_s is not None and at_s < (step.handed_over_at_s or 0):
            return
        when = self._now() if at_s is None else self._begin + at_s
        if self._time_is_up(line, step, when):  # and the next look sees that
            return
        # A person has it as soon as it is said: it stands beside the button.
        if step.handed_over_at_s is not None or self._gives_up is not None:
            self._grade.agent_said, self._finished = said, True
            self._claimed = said if in_its_words else None

    @property
    def finishing(self) -> bool:
        """A sentence that is judged once is over, and what comes of that is not there yet: the end, or the next
        sentence. The agent waits meanwhile, as what it did now would count for the one or the other."""
        return not self.over and (self._judging or self._finished and self._awaits_the_end())

    def spoken(self, began: float | None = None, ended: float | None = None) -> None:
        """With ``aloud``: the sentence has been said, between these times of the clock, and its own
        starts, once the task is ready for it. Without them it was lost: nobody listened."""
        line, step = self.lines[self._at], self.steps[self._at]
        if ended is None:
            ended = self._now()
        else:
            step.said_at_s, step.said_until_s = self.seconds(began), self.seconds(ended)
            step.handed_over_at_s = step.said_until_s
            self.happened("said", began, id=line.id, text=line.text, until_s=step.said_until_s)
        # What the task makes ready now is not the agent's time, and no gap between two looks.
        before = self._now()
        self._grade.heard(line)
        took_s = self._now() - before
        self._looked += took_s
        self._clock = self._last = ended + took_s

    def failed(self, step: Step, why: str) -> None:
        """The agent broke down on this sentence, or never got it: ``why``. When its time was up before
        that, it was missed all the same: so it is of a run.sh that is stopped because it was up."""
        now = not self.over and self.steps[self._at] is step
        if now and not self._time_is_up(self.lines[self._at], step, self._now()):
            step.failed = why
        self.notes.append(f"{self.seconds():g} s: {why}")
        self.happened("problem", id=step.id, text=why)

    def happened(self, kind: str, at: float | None = None, **what) -> None:
        """Write an event down, of now or of ``at`` by the clock."""
        # Made also without a record, so that a rehearsal shows a state that cannot be.
        event = {"at_s": self.seconds(at), "kind": kind, **what}
        line = json.dumps(event, ensure_ascii=False, default=asdict)
        if self._record is not None:
            self._record.write(line + "\n")
            self._record.flush()

    def says_no_more(self) -> None:
        """From any thread: something else ends the episode, and a look that is under way must not say the next
        sentence, which nobody is there to hear."""
        self._last_one = True

    def end(self) -> bool:
        """Something else ends it before it is over, as a limit on the actions does: the state is looked at once more,
        as it is now, and nothing more is said. True while what is right by then has still to show that it stays:
        then call this again after a while. What is judged once ``judge`` looks at."""
        if self._at < 0 or (self.over and not self._ending):
            return False
        line, step = self.lines[self._at], self.steps[self._at]
        if line.judged == "once":
            return False
        self.over = self._ending = True
        if step.said_at_s is None or step.ended_at_s is not None:
            return False
        self.look()
        return self._since is not None and step.ended_at_s is None

    def judge(self) -> dict:
        """The task's evaluation, in the form of tide's other tasks (tasks/contract.py): solved,
        progress and checkpoints, with the steps beside them."""
        self._tell_what_was_received()
        if self._awaits_judgement():
            self._judge_once(self.lines[self._at], self.steps[self._at])
        faults, results, score = self._grade.faults(), self._grade.results(), self._grade.score()
        if score is not None and not 0 <= score <= 1:
            raise EpisodeBroken(f"score() of the task's grade must be from 0 to 1, not {score}")
        self.evaluation = self._evaluation(faults, results, score)
        return self.evaluation

    @property
    def began(self) -> float:
        """When, by the clock: when its first sentence was said, or its turn came."""
        return self._begin

    def seconds(self, at: float | None = None) -> float:
        """The seconds from when it began to ``at``, or to now."""
        return round((self._now() if at is None else at) - self._begin, 2)

    # ---- inside ------------------------------------------------------------------------------
    def _next(self, *, cuts_in: bool = False) -> bool:
        """The turn of the next sentence, if there is one, which may cut in on the one before."""
        self._at += 1
        if self._at == len(self.lines) or self._last_one:
            self.over = True
            return True
        line = self.lines[self._at]
        self._began = self._last = self._now()  # its turn; the last look that counted
        self._off = 0.0  # of the wait, the time that did not count
        self._since = self._cuts_since = None  # since when what is waited for holds
        # What the agent said of an earlier one is no answer to this.
        self._finished, self._claimed, self._grade.agent_said = False, None, None
        if line.cuts_in and not cuts_in:
            return self._next()
        if cuts_in or (line.when is None and line.unless is None):
            self._say(line, self.steps[self._at])
        return True

    def _say(self, line: Line, step: Step) -> bool:
        self._since = self._clock = None
        if not self.aloud:
            # First: a task may make ready for it, and until then nobody can have heard it.
            self._grade.heard(line)
            self._clock = self._last = self._looked = self._now()
            if self._beginning:  # what it made ready before it began is no part of it
                self._begin = self._clock
            self.happened("said", self._clock, id=line.id, text=line.text)
        step.said_at_s = self.seconds(self._clock)
        self.said.append((line, step))
        return True

    def _wait(self, line: Line, step: Step, state: Any, now: float) -> bool:
        """Whether it is time for the line, or it need not be said."""
        if line.unless and self._holds(line.unless, state):
            step.unneeded = True
            return self._next()
        if self._last_one:  # nobody is there to hear it
            self.over = True
            return True
        if reason := self._grade.lost(state):  # and what the user would have said next is of no use
            step.lost, self.over = reason, True
            return True
        if line.when is None or self._holds(line.when, state):
            self._since = now if self._since is None else self._since
            if now - self._since >= line.for_s:
                return self._say(line, step)
        else:
            self._since = None
        self._off += self._off_clock(state, now)
        if now - self._began - self._off >= line.for_s + line.patience_s:
            return self._say(line, step)
        return False

    def _watch(self, line: Line, step: Step, state: Any, now: float) -> bool:
        """Whether the line is over."""
        step.off_clock_s = round(step.off_clock_s, 2)
        if not (self._count(line, step, state) if line.goals else self._holds(line.id, state)):
            self._since = None
        elif self._since is None:
            self._since = now, step.off_clock_s
        if self._clock is None:  # it is still being said
            return False
        if self._since is not None and now - self._since[0] >= line.hold_s:
            began, off = self._since
            step.took_s = round(max(0.0, began - self._clock - off), 2)
            step.late = self._limitless(line) and step.took_s > line.limit_s
            step.done_at_s = self.seconds(began)
            return self._end(step, "time_limit" if step.late else None)
        if not self.over and self._is_cut_off(state, now):
            step.cut_off_at_s = self.seconds()
            return self._next(cuts_in=True)
        # What is right already may still show that it stays.
        if self._finished and self._since is None:
            self._note_finished(line)
            self.over = True
            return self._end(step, "agent_finished")
        step.off_clock_s += self._off_clock(state, now)
        if self._since is None and (reason := self._grade.lost(state)):
            step.lost = reason
            self.over = True
            return self._end(step, "task_over")
        if self._gives_up is not None and self._gives_up(line):
            step.skipped = True
            return self._end(step, "given_up")
        # What began in time may still show that it stays.
        if self._since is not None or not self._time_is_up(line, step, now):
            return False
        step.not_handed_over = step.handed_over_at_s is None
        return self._end(step, "time_limit")

    def _is_cut_off(self, state: Any, now: float) -> bool:
        """Whether the user says the next sentence without waiting for this one to be done."""
        if not (self._may_be_cut_off() and self._holds(self.lines[self._at + 1].when, state)):
            self._cuts_since = None
            return False
        self._cuts_since = now if self._cuts_since is None else self._cuts_since
        return now - self._cuts_since >= self.lines[self._at + 1].for_s

    def _may_be_cut_off(self) -> bool:
        return 0 <= self._at < len(self.lines) - 1 and self.lines[self._at + 1].cuts_in

    def _tell_what_was_received(self) -> None:
        """Here, and not where it is handed over, as that is on other threads."""
        for line, step in self.said[self._received :]:
            if step.handed_over_at_s is None:
                break
            self._grade.received(line)
            self._received += 1

    def _awaits_the_end(self) -> bool:
        """Whether a sentence was said that is judged once."""
        if self.over or self._at < 0:
            return False
        return self.steps[self._at].judged_once and self.steps[self._at].said_at_s is not None

    def _awaits_judgement(self) -> bool:
        """At the end: whether the sentence it ended with is judged once, and was not yet."""
        return (
            0 <= self._at < len(self.lines)
            and self.lines[self._at].judged == "once"
            and self._why_lost is None
        )

    def _leave_alone(self, line: Line, step: Step) -> bool:
        """In place of a look at a line that is judged once: whether it is over."""
        now = self._looked = self._now()
        server = self._grade.server
        if server is not None and not server.reachable():
            raise EpisodeBroken("The way to the task's server broke")
        if self._user is not None:
            self._confirm(self._user, now)
        if self._clock is None:  # it is still being said
            return False
        if self._gives_up is not None and self._gives_up(line):
            step.skipped, ended = True, "given_up"
        elif self._finished:
            self._note_finished(line)
            ended = "agent_finished"
        elif not self._time_is_up(line, step, now):
            return False
        else:
            step.not_handed_over, ended = step.handed_over_at_s is None, "time_limit"
        if self._at == len(self.lines) - 1:
            return self._close(step, now, ended)
        # Another sentence comes behind it: it is judged here, where the grade also makes ready for that one.
        self._judging = True
        step.took_s = self._took(step, now)
        step.ended_at_s, step.ended = self.seconds(), "error" if step.failed else ended
        self._judge_once(line, step)
        self._finished = False
        if self._why_lost is not None and step.done_at_s is not None:
            self.steps[self._at + 1].lost = self._why_lost
        if self._why_lost is not None or step.skipped:  # what comes next builds on it
            self.over = True
            return True
        self._looked = self._now()  # the judging was no gap
        went_on = self._next()
        self._judging = False
        return went_on

    def _took(self, step: Step, now: float) -> float:
        """How long the agent has been at it, without what passed off the clock."""
        if self._clock is None:
            return 0.0
        return round(max(0.0, now - self._clock - step.off_clock_s), 2)

    def _close(self, step: Step, now: float, ended: Ended | None = None) -> bool:
        """The end of a line that is judged once. What ended it counts unless the look at it finds it right."""
        step.took_s = self._took(step, now)
        self.over = True
        return self._end(step, ended)

    def _judge_once(self, line: Line, step: Step) -> None:
        if step.said_at_s is None or step.skipped:
            return
        self._tell_what_was_received()  # what came while it was found out that the sentence is over
        if step.ended_at_s is None:
            # Something else ended the episode, as a limit on the actions does.
            self._close(step, self._now())
        state = self._grade.look()
        self._note_state(state)
        if reason := self._grade.broken(state):
            raise EpisodeBroken(reason)
        self._why_lost = self._grade.lost(state)
        if self._holds(line.id, state):
            step.done_at_s = step.ended_at_s
            step.late = self._limitless(line) and step.took_s > line.limit_s
            step.ended = "time_limit" if step.late else None
        else:
            step.took_s = None  # as of every sentence that was not done
            step.lost = self._why_lost

    def _end(self, step: Step, ended: Ended | None = None) -> bool:
        """The sentence is over: done, or not, and then by what ``ended`` it. That the agent broke down on it
        goes before the rest, which only followed from that."""
        step.ended_at_s = self.seconds()
        step.ended = "error" if ended and step.failed else ended
        return self.over or self._next()

    def _confirm(self, user: User, now: float) -> None:
        """Have the user answer what the agent asked. It goes with the sentence that was said last."""
        if user.way is not None and user.way.poll() is not None:
            raise EpisodeBroken("The way to the simulated user broke")
        if self.said:
            said = tuple(line.text for line, _ in self.said)
            try:
                looked = user.look(self.seconds(now), said)
            except Exception as error:  # a model's service has its own for whatever goes wrong
                raise EpisodeBroken(f"The simulated user could not answer: {error}") from error
            self.said[-1][1].confirmations += looked.asked
            if self.steps[self._at].said_at_s is None:  # it goes from the wait for that sentence
                self._off += looked.late_s
            else:
                self.steps[self._at].off_clock_s += looked.late_s
            for one in looked.asked:
                self.happened("asked", now, text=one.question)
            for one in looked.answered:
                self.happened("answered", now, text=one.question, answer=one.answer)

    def _limitless(self, line: Line) -> bool:
        return self._gives_up is not None and not line.goals

    def _time_is_up(self, line: Line, step: Step, now: float) -> bool:
        if self._clock is None or self._limitless(line):  # it is still being said
            return False
        return now - self._clock - step.off_clock_s >= line.limit_s

    def _count(self, line: Line, step: Step, state: Any) -> bool:
        """Take note of the goals the state reaches; whether the highest was."""
        number = getattr(self._grade, line.id)(state)
        step.best = number if step.best is None else max(step.best, number)
        for one in step.goals:
            if one.reached_at_s is None and number >= one.goal:
                one.reached_at_s = self.seconds()
        return step.goals[-1].reached_at_s is not None

    def _off_clock(self, state: Any, now: float) -> float:
        """The part of the time since the last look that does not count; there is only so much."""
        seconds, self._last = now - self._last, now
        if not self._grade.off_clock(state):
            return 0.0
        self._off_clock_left -= seconds
        if self._off_clock_left < 0:
            raise EpisodeBroken("More time passed off the clock than the task allows")
        return seconds

    def _holds(self, condition: str, state: Any) -> bool:
        return bool(getattr(self._grade, condition)(state))

    def _note_finished(self, line: Line) -> None:
        said = {} if self._claimed is None else {"said": self._claimed}
        self.happened("finished", id=line.id, **said)

    def _note_state(self, state: Any) -> None:
        """Write the state down when it is another than the last: most looks see the same."""
        now = json.dumps(state, ensure_ascii=False, default=asdict)
        if now != self._last_state:
            self._last_state = now
            self.happened("state", state=state)

    def _evaluation(self, faults: list[str], results: dict[str, Any], score: float | None) -> dict:
        asked = [step for step in self.steps if step.counts]
        done = [step for step in asked if step.done_at_s is not None]
        reached = [step for step in done if not step.late]
        if not asked:
            raise EpisodeBroken("No sentence had to be said, so nothing was asked of the agent")
        checkpoints = [point for step in asked for point in step.checkpoints()]
        share = sum(point["reached_at_s"] is not None for point in checkpoints) / len(checkpoints)
        # How often the user confirmed something. Without a user it is not known whether it asked.
        answers = [one.answer for step in self.steps for one in step.confirmations]
        confirmed = {} if self._user is None else {"confirmed": sum(map(bool, answers))}
        return {
            "solved": len(reached) == len(asked) and not faults,
            "progress": share if score is None else score,
            **({} if score is None else {"scored_by_task": True}),
            "checkpoints": checkpoints,
            # What the agent needed in all, without the user's own pauses.
            "took_s": round(sum(step.took_s for step in done), 2),
            "first_missed": next(
                (s.text for s in asked if s not in reached and not s.not_handed_over), None
            ),
            "steps": [asdict(step) for step in self.steps],
            **confirmed,
            "faults": faults,
            "results": results,
            "notes": self.notes,
            "longest_gap_s": round(self._longest_gap, 2),
        }


def rehearse(
    lines: Sequence[Line],
    grade: Grade,
    agent: Callable[[str | None, float], Said | None],
    *,
    off_clock_s: float = 0,
) -> dict:
    """The evaluation of a conversation without a machine, for a task's own tests. Time passes at
    once: before every look, ``agent(sentence, seconds)`` is told the last sentence and how long ago
    it was said, and changes what the grade's look() returns. With a sentence that is judged once it
    returns "done" or "fail" when it has finished."""
    clock, told, times, since = 0.0, None, 0, 0.0
    talk = Conversation(lines, grade, now=lambda: clock, off_clock_s=off_clock_s)
    talk.begin()
    while not talk.over:
        for line, step in talk.said:
            step.handed_over_at_s = step.said_at_s
        if len(talk.said) != times:  # and not by its words, which two may have in common
            told, times, since = line.text, len(talk.said), clock
        if said := agent(told, clock - since):
            talk.finished(said)
        if not talk.look():
            clock += LOOK_EVERY_S
    return talk.judge()
