"""A conversation with whoever plays on the Mac, on this computer's clock: each sentence is handed over or
said aloud, and the screen is looked at four times a second."""

from __future__ import annotations

import time
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor, wait

from tide.direct.product import ProductFailed
from tide.tasks.conversation import LOOK_EVERY_S, Conversation, Line, Step

# For an agent whose time is up to let go of the screen, before what it did is judged once.
LET_GO_S = 5


def hold(
    conversation: Conversation,
    tell: Callable[[Line], tuple[float, float] | None],
    *,
    midway: bool = False,
    by_button: bool = False,
    now: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> dict:
    """Hold it to its end, and return its evaluation.

    ``tell`` hands the agent a sentence and returns when the agent has finished with it. An agent
    that takes a sentence while it works (``midway``) gets each at once. Another gets it when it has
    finished the last, and the wait counts, as it does for the user who sits there. A sentence that is
    judged once is over when the agent has finished with it; a person says so by a button.

    In a conversation held ``aloud`` it says the sentence instead and returns when that began and
    ended, by the clock ``now``. Nobody waits for the agent then."""
    agent = ThreadPoolExecutor(
        max_workers=len(conversation.lines) if midway else 1, thread_name_prefix="agent"
    )
    told, at_work, speech = 0, {}, None  # at_work: what was handed over, and which sentence that is

    def hand_over(line: Line, step: Step) -> float:
        """When the agent had finished with it."""
        if step.handed_over_at_s is None:
            step.handed_over_at_s = conversation.seconds()
        tell(line)
        return conversation.seconds()

    def failed(work: Future, step: Step) -> bool:
        """Whether the agent failed, which is noted; whatever else went wrong ends the episode."""
        if error := work.exception():
            if not isinstance(error, ProductFailed):
                raise error
            conversation.failed(step, str(error))
        return error is not None

    def hear() -> None:
        """Take note of how the agent ended with what it was told."""
        for work in [work for work in at_work if work.done()]:
            failure = failed(work, at_work.pop(work))
            if not (at_work or by_button):
                # Its script returned: how it thinks that it did, it did not say.
                said, at_s = (None, None) if failure else ("done", work.result())
                conversation.finished(said, in_its_words=False, at_s=at_s)

    try:
        conversation.begin()
        while not conversation.over:
            for line, step in conversation.said[told:]:
                told += 1
                if conversation.aloud:
                    speech, spoken_of = agent.submit(tell, line), step
                    continue
                if midway:  # a worker is free
                    step.handed_over_at_s = step.said_at_s
                at_work[agent.submit(hand_over, line, step)] = step
            if speech is not None and speech.done():
                conversation.spoken(*(() if failed(speech, spoken_of) else speech.result()))
                speech = None
            hear()  # what ended in time, before the look that finds the time up
            if conversation.finishing:
                sleep(LOOK_EVERY_S)  # for the screen to show what it did last
            at_once = conversation.look()
            due = now() + LOOK_EVERY_S
            hear()
            if not at_once:
                sleep(max(0.0, due - now()))
        if conversation.steps[-1].judged_once and not by_button:
            wait(at_work, LET_GO_S)
        evaluation = conversation.judge()
        hear()
    finally:
        # What the agent still does no longer matters; its machine is about to be deleted.
        agent.shutdown(wait=False, cancel_futures=True)
    return evaluation
