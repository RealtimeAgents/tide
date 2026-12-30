"""The user's voice, for ``tide run --speech``. Each sentence is a sound before the first is said, and is
played into the guest's microphone at its time; every product hears the same one.

A task can bring its sounds, made once by a better voice than macOS has:

    mails/speech/zh/
      made.json        {"voice": NAME, "said": {ID: WORDS}}; the words are the sentence's ``spoken``, or
                       else its text, so that a sound is not played for a sentence that has changed
      ID.flac          one for each sentence
Without them macOS's own ``say`` makes the sounds in the guest. The same words give the same sound, bit
for bit.

The guest has two sound devices (image.py): a microphone that hears what is played to it and nothing
else, and a speaker that goes nowhere. So a product does not hear the video it has started.
"""

from __future__ import annotations

import hashlib
import json
import re
import shlex
import time
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from tide.direct.guest import GuestError
from tide.direct.product import ProductFailed
from tide.tasks.conversation import EpisodeBroken, Line

if TYPE_CHECKING:
    from tide.direct.mac_guest import MacGuest
    from tide.tasks.folder import Task

MICROPHONE = "BlackHole 2ch"
_DEVICE = "BlackHole2ch_UID"  # as CoreAudio knows it
_FOLDER = "/private/var/tide/speech"
# macOS stays awake while a program uses a sound device, and lists there what for.
_WAIT_FOR_A_LISTENER = (
    "for i in $(seq 100); do pmset -g assertions | grep -q audio-in && exit 0; sleep 0.1; done; "
    "exit 1"
)
# What ``say`` has on every macOS, by the language. The Chinese one also reads the English names in a
# Chinese sentence.
VOICES = {"zh": "Tingting", "en": "Samantha"}


@dataclass(frozen=True)
class Voice:
    """Who says the sentences of a task."""

    name: str
    folder: Path | None = None  # with a sound for each sentence; None: ``say`` makes them
    sounds: str | None = None  # a hash of them, as one can be made anew by the same voice

    def recorded(self) -> dict:
        """As the result has it; a comparison goes by it (evaluation/harbor/products.py)."""
        return {"name": self.name, "sounds": self.sounds}


def voice_of(task: Task) -> Voice:
    """The voice of ``task`` in the language it was loaded in. ValueError when its sounds are not those
    of its sentences, or when it has none and ``say`` does not speak the language."""
    has = task.folder / "speech"
    if task.language is None:
        if has.is_dir():
            raise ValueError(f"{task.name} has sounds in speech/ and does not say its language")
        chinese = any(_is_chinese(line) for line in task.card.say)
        return Voice("say " + VOICES["zh" if chinese else "en"])
    if (has / task.language).is_dir():
        return _ready_made(task, has / task.language)
    if task.language not in VOICES:
        raise ValueError(
            f"{task.name} has no sounds in speech/{task.language}, and macOS has a voice for "
            f"{' and '.join(VOICES)} alone"
        )
    return Voice("say " + VOICES[task.language])


def check_voices(tasks: Iterable[Task]) -> None:
    """ValueError with a line for each of ``tasks`` that cannot be said."""
    wrong = []
    for task in tasks:
        try:
            voice_of(task)
        except ValueError as error:
            wrong.append(str(error))
    if wrong:
        raise ValueError("\n".join(wrong))


def _ready_made(task: Task, folder: Path) -> Voice:
    where, file = f"{task.name}/speech/{task.language}", folder / "made.json"
    try:
        made = json.loads(file.read_text("utf-8"))
        name_of_voice, said = made["voice"], made["said"]
    except FileNotFoundError:
        raise ValueError(f"{where} has no made.json, which says what each sound says") from None
    except KeyError as lacks:
        raise ValueError(f"{where}/made.json has no {lacks.args[0]}") from None
    except ValueError as error:
        raise ValueError(f"{where}/made.json is not JSON: {error}") from None
    now = {line.id: list(_parts(line)) for line in task.card.say}
    there = {file.stem for file in folder.glob("*.flac")}
    wrong = [f"{name} is not said any more" for name in sorted((there | set(said)) - set(now))]
    for name, words in now.items():
        if name not in there or name not in said:
            wrong.append(f"{name} has no sound")
        elif said[name] != words:
            wrong.append(f"{name} says {said[name]}, and the sentence is now {words}")
    if wrong:
        raise ValueError(
            f"{where}: {'; '.join(wrong)}. Make those sounds anew (docs/write_a_task.md, A voice of its own)"
        )
    sounds = hashlib.sha256()
    for name in sorted(now):
        sounds.update(hashlib.sha256((folder / f"{name}.flac").read_bytes()).digest())
    return Voice(name_of_voice, folder, sounds.hexdigest()[:16])


class Speech:
    def __init__(self, guest: MacGuest, task: Task):
        """Bring the sounds of the sentences of ``task`` into the guest, or make them there."""
        self._guest, self._language = guest, task.language
        self.voice = voice_of(task)
        _check_devices(guest)
        guest.put(Path(__file__).with_name("speech.js"), f"{_FOLDER}/play.js")
        self._ending = "wav" if self.voice.folder is None else "flac"
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(self._make, task.card.say))

    def _make(self, line: Line) -> None:
        if self.voice.folder:
            name = f"{line.id}.flac"
            self._guest.put(self.voice.folder / name, f"{_FOLDER}/{name}")
            return
        voice = VOICES[self._language or ("zh" if _is_chinese(line) else "en")]
        self._guest.run(
            f"say -v {voice} -o {_FOLDER}/{line.id}.wav --data-format=LEI16@48000 "
            + shlex.quote(_words(line)),
            timeout=120,
        )

    def say(self, line: Line) -> tuple[float, float]:
        """Say it once a program has the microphone open, and return when that began and ended, by
        time.monotonic(). ProductFailed when none opens it: the product does not listen."""
        if self._guest.run(_WAIT_FOR_A_LISTENER, check=False).returncode:
            raise ProductFailed("no program has the microphone open")
        sound = f"{_FOLDER}/{line.id}.{self._ending}"
        command = f"osascript -l JavaScript {_FOLDER}/play.js {sound} {_DEVICE}"
        try:
            done = self._guest.run(command, timeout=30 + line.longest_speech_s)
        except GuestError as error:
            raise EpisodeBroken(f"{line.id} could not be said: {error}") from None
        ago, length = map(float, done.stdout.split())
        began = time.monotonic() - ago
        return began, began + length


def _parts(line: Line) -> tuple[str | float, ...]:
    """What is said, and between it the seconds of silence."""
    return line.spoken or (line.text,)


def _words(line: Line) -> str:
    """What ``say`` is given: a silence is a command to it, in milliseconds."""
    return " ".join(p if isinstance(p, str) else f"[[slnc {p * 1000:.0f}]]" for p in _parts(line))


def _is_chinese(line: Line) -> bool:
    """By its characters, for a task that does not say its language."""
    return re.search("[\u4e00-\u9fff]", _words(line)) is not None


def _check_devices(guest: MacGuest) -> None:
    found = json.loads(guest.run("system_profiler -json SPAudioDataType").stdout)
    devices = [device for kind in found["SPAudioDataType"] for device in kind.get("_items", ())]
    used = {
        way: next(
            (d["_name"] for d in devices if f"coreaudio_default_audio_{way}_device" in d), None
        )
        for way in ("input", "output")
    }
    if used["input"] != MICROPHONE or used["output"] in (None, MICROPHONE):
        raise GuestError(
            f"The guest listens to {used['input']} and plays to {used['output']}; "
            f"it must listen to {MICROPHONE} and play to another device"
        )
