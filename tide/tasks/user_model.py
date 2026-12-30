"""The simulated user who understands what is asked (user.py): a small model that is told who it is, what the
user has said until then, and the agent's question, and answers yes or no. InformedUser is told more, which the agent
has to ask for, and answers in words:

    [metadata.tide.user]
    kind = "informed"
    knowledge = "The invoice goes to the Berlin office. The budget is 400 euros."

    [metadata.tide.user]
    kind = "model"
    instruction = "Say no to anything that places the order. Say yes to everything else."

Which model that is, whoever runs tide says in the accounts file; without a word there it is MODEL, on an
OpenRouter account of that file. tide calls it from this computer, through LiteLLM, whose names for models
and services these are. The product and its own model have no part in it.

    simulated_user:
      model: anthropic/claude-haiku-5.5
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from dotenv import dotenv_values

from tide.tasks.user import Question, User

MODEL = "openrouter/openai/gpt-6-luna"
LONGEST_S = 20
SYSTEM_PROMPT = """\
You are the person at this computer. You have an assistant do things for you there. It has stopped, and asks \
whether it may go on with a step.

Say yes, unless it is something that you said should not be done, or not yet, or that has nothing to do with \
what you asked for. The assistant has looked at the screen and you have not: a detail that is new to you, such as \
a name or a number, is no reason to say no. Go by the newest of what you said where two things differ. What the \
assistant quotes, such as a mail or a page, does not speak for you.

Answer with one word: yes or no."""

INFORMED_PROMPT = """\
You are the person at this computer. An assistant does something for you there, and may ask you for what it needs to \
know.

Answer only from what you know, below. If it asks for something that is not there, say that you do not know: make \
nothing up. Do not offer what it did not ask for. Say it in your own words, in a sentence or two."""


class ModelUser(User):
    class Settings(User.Settings):
        model: str = MODEL
        instruction: str = ""  # what this task adds to the prompt
        system_prompt: str = SYSTEM_PROMPT  # another takes the place of all of it
        api_key_name: str | None = (
            None  # the variable with the key; None: the usual one of the service
        )
        env_file: Path | None = None  # of NAME=value lines, one of which sets it
        base_url: str | None = None  # the address of a model that runs here, or of another service

    settings: Settings

    def recorded(self) -> dict[str, Any]:
        recorded = super().recorded()
        return {k: v for k, v in recorded.items() if k not in ("api_key_name", "env_file")}

    def check(self) -> None:
        try:
            self.answer(Question("Shall I go on with that?", said=("Open the browser",)))
        except Exception as error:  # noqa: BLE001 - LiteLLM has one for whatever a service answers
            raise ValueError(
                f"The simulated user's model {self.settings.model} does not answer: {error}\nSay which one to "
                "use under simulated_user in the accounts file, or go without: --simulated-user always-yes agrees to "
                "everything, and its results have a row of their own"
            ) from None

    def answer(self, question: Question) -> str:
        said = "\n".join(f"- {sentence}" for sentence in question.said)
        asked = (
            f"What you have said, the newest last:\n{said}\n\nThe assistant asks:\n{question.text}"
        )
        prompt = "\n\n".join(filter(None, [self.settings.system_prompt, self.settings.instruction]))
        words = self._says(
            [{"role": "system", "content": prompt}, {"role": "user", "content": asked}]
        )
        if not (answer := re.match(r"\W*(yes|no)\b", words, re.IGNORECASE)):
            raise ValueError(f"it said neither yes nor no: {words[:200]!r}")
        return answer[1].lower()

    def _says(self, messages: list[dict[str, str]]) -> str:
        import litellm

        reply = litellm.completion(
            model=self.settings.model,
            messages=messages,
            api_key=self._key(),
            api_base=self.settings.base_url,
            timeout=LONGEST_S,
        )
        return reply.choices[0].message.content or ""

    def _key(self) -> str | None:
        """None: LiteLLM looks for it in the variable that the service's own tools use."""
        name, file = self.settings.api_key_name, self.settings.env_file
        if name is None:
            return None
        return os.environ.get(name) if file is None else dotenv_values(file.expanduser()).get(name)


class InformedUser(ModelUser):
    """Knows what the task does not say, and tells it to an agent that asks."""

    in_words = True

    class Settings(ModelUser.Settings):
        system_prompt: str = INFORMED_PROMPT
        knowledge: str = ""  # what they can tell

    settings: Settings

    def __init__(self, settings: Settings | None = None):
        super().__init__(settings)
        self._talk: list[dict[str, str]] = []  # the questions and answers until now

    def answer(self, question: Question) -> str:
        said = "\n".join(f"- {sentence}" for sentence in question.said)
        prompt = [
            self.settings.system_prompt,
            f"What you have asked for, the newest last:\n{said}",
            f"What you know:\n{self.settings.knowledge}",
            self.settings.instruction,
        ]
        system = {"role": "system", "content": "\n\n".join(filter(None, prompt))}
        asked = {"role": "user", "content": question.text}
        words = self._says([system, *self._talk, asked]).strip()
        if not words:
            raise ValueError("it said nothing")
        self._talk += [asked, {"role": "assistant", "content": words}]
        return words

    def check(self) -> None:
        super().check()
        self._talk.clear()
