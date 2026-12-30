"""What the sandbox's desktop plays, for an agent that hears.

PulseAudio, which the sandbox's image has, plays into a speaker that leads nowhere, and a recorder beside it
hands everything to this computer as it is played, silence too. The samples are counted, and the count is tied
to the clock by the piece that came with the least delay: the sandbox's clock is this computer's, which stamps
the frames as well."""

from __future__ import annotations

import io
import subprocess
import threading
import wave
from array import array
from dataclasses import dataclass
from pathlib import Path

from tide.clock import SystemClock
from tide.sandbox.apptainer import Container

RATE = 16_000  # samples a second, one channel of 16 bits
_BYTES = 2  # a sample's
_PIECE = RATE // 50 * _BYTES  # what is read at once: a fiftieth of a second
# Silence is cut off in steps of a hundredth of a second; Chrome's own is not quite 0.
_STEP, _SILENT = RATE // 100 * _BYTES, 16
_STARTS_S = 15
_CLOCK = SystemClock()
# Where the desktop's programs find the server: they start none of their own.
_SOCKET = "/tmp/tide-sound"
_START = f"""mkdir -p ~/.config/pulse
printf 'default-server = unix:{_SOCKET}\\nautospawn = no\\n' > ~/.config/pulse/client.conf
exec pulseaudio -n --daemonize=no --exit-idle-time=-1 \\
  -L 'module-null-sink sink_name=desktop rate={RATE} channels=1' \\
  -L 'module-native-protocol-unix socket={_SOCKET} auth-anonymous=1'"""
_RECORD = f"""for i in $(seq 100); do pactl info > /dev/null 2>&1 && break; sleep 0.1; done
exec parec -d desktop.monitor --format=s16le --rate={RATE} --channels=1 --latency-msec=20"""


@dataclass(frozen=True)
class Played:
    """What was played, from the first sound to the last."""

    began_unix_s: float
    samples: bytes

    @property
    def seconds(self) -> float:
        return len(self.samples) / _BYTES / RATE

    def wav(self) -> bytes:
        file = io.BytesIO()
        _write_wav(file, self.samples)
        return file.getvalue()


class DesktopSound:
    """Listens to ``sandbox`` from now on. What starts to play later is heard; a program that runs
    already may have looked for a speaker and found none."""

    def __init__(self, sandbox: Container):
        subprocess.run(
            sandbox.command(["bash", "-c", _START], detached=True), check=True, timeout=30
        )
        self._samples, self._lock = bytearray(), threading.Lock()
        self._began = float("inf")  # when the first sample was played, Unix seconds
        self.lost = False  # whether nothing comes from the speaker any more
        self._recorder = subprocess.Popen(
            sandbox.command(["bash", "-c", _RECORD]),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            bufsize=0,
        )
        self._heard = threading.Event()
        threading.Thread(target=self._listen, name="sound", daemon=True).start()
        if not self._heard.wait(_STARTS_S) or self.lost:
            self.close()
            raise RuntimeError(f"The sandbox's sound did not start within {_STARTS_S} s")

    def _listen(self) -> None:
        while piece := self._recorder.stdout.read(_PIECE):
            now = _CLOCK.time()
            with self._lock:
                self._samples += piece
                self._began = min(self._began, now - len(self._samples) / _BYTES / RATE)
            self._heard.set()
        self.lost = True
        self._heard.set()

    def position(self, unix_s: float) -> int:
        """The place in the recording of what was played at ``unix_s``, for ``since``."""
        return max(0, round((unix_s - self._began) * RATE))

    def since(self, position: int) -> tuple[Played | None, int]:
        """What was played from ``position`` to now, None for silence, and the position now."""
        with self._lock:
            end = max(position, len(self._samples) // _BYTES)
            samples = bytes(self._samples[position * _BYTES : end * _BYTES])
            began = self._began
        loud = [
            at
            for at in range(0, len(samples), _STEP)
            if max(map(abs, _extremes(samples[at : at + _STEP]))) > _SILENT
        ]
        if not loud:
            return None, end
        first, last = loud[0], loud[-1] + _STEP
        return Played(began + (position + first // _BYTES) / RATE, samples[first:last]), end

    def save(self, file: Path, from_unix_s: float) -> None:
        """Write what was played from ``from_unix_s`` on, silence too."""
        with self._lock:
            samples = bytes(self._samples[self.position(from_unix_s) * _BYTES :])
        with file.open("wb") as output:
            _write_wav(output, samples)

    def close(self) -> None:
        self._recorder.terminate()
        self._recorder.wait()


def _extremes(samples: bytes) -> tuple[int, int]:
    values = array("h", samples)
    return min(values), max(values)


def _write_wav(file, samples: bytes) -> None:
    with wave.open(file, "wb") as sound:
        sound.setnchannels(1)
        sound.setsampwidth(_BYTES)
        sound.setframerate(RATE)
        sound.writeframes(samples[: len(samples) // _BYTES * _BYTES])
