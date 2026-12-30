"""The film of an episode's screen. ffmpeg takes it in the guest, as it does for tide's Linux desktop
(sandbox/desktop.py): 12 pictures a second, for about a tenth of a processor core. On a Mac it runs by
itself in the guest (Recording); elsewhere it is followed from here (FollowedFilm)."""

from __future__ import annotations

import re
import subprocess
import time
from pathlib import Path
from typing import TYPE_CHECKING

from tide.direct.guest import Guest, GuestError

if TYPE_CHECKING:
    from tide.direct.mac_guest import MacGuest

FFMPEG = "/opt/tide/bin/ffmpeg"  # in the guest
# The film that is kept, for ffmpeg, whichever machine it is of.
KEPT = (
    "-vf scale=1280:720 -r 12 -c:v libx264 -preset ultrafast -crf 26 -pix_fmt yuv420p "
    "-movflags +faststart"
)
_FILM, _LOG = "/private/var/tide/film.mp4", "/private/var/tide/film.log"


class Recording:
    def __init__(self, guest: MacGuest):
        self._guest = guest
        guest.run(
            f"nohup {FFMPEG} -nostdin -y -f avfoundation -capture_cursor 1 -framerate 12 "
            f"-pixel_format nv12 -i 'Capture screen 0:none' {KEPT} {_FILM} >{_LOG} 2>&1 </dev/null & "
            # ffmpeg names the input's start once the first picture is there.
            f"for i in $(seq 100); do grep -q 'start:' {_LOG} && exit 0; sleep 0.1; done; "
            f"tail -n 5 {_LOG} >&2; exit 1"
        )
        self.started_at = time.time()

    def save(self, target: Path) -> None:
        """End it and keep it as ``target``, an MP4 that browsers play."""
        self._guest.run(
            f"pkill -TERM -f {FFMPEG}; for i in $(seq 300); do pgrep -f {FFMPEG} >/dev/null || exit 0; "
            "sleep 0.1; done; exit 1"
        )
        self._guest.get(_FILM, target)
        if not target.stat().st_size:
            raise GuestError("The recording is empty")


class FollowedFilm:
    """ffmpeg filming in a guest, with its words coming here. It ends when it reads a q."""

    def __init__(self, guest: Guest, command: str, film: str, *, clock_ahead_s: float = 0):
        """``command`` films the screen into the file ``film`` of the guest, whose clock may be ahead of
        this computer's."""
        self._guest, self._film = guest, film
        pipe = subprocess.PIPE
        self._ffmpeg = subprocess.Popen(
            guest._command(command), stdin=pipe, stdout=subprocess.DEVNULL, stderr=pipe
        )
        said = b""
        for line in self._ffmpeg.stderr:
            said += line
            # It names the input's start, by the guest's clock, once the first picture is there.
            if found := re.search(rb"Duration: N/A, start: ([0-9.]+)", line):
                self.started_at = float(found[1]) - clock_ahead_s
                return
        raise GuestError(f"The screen is not filmed: {said.decode(errors='replace')[-2000:]}")

    def save(self, target: Path) -> None:
        said = self._ffmpeg.communicate(b"q", timeout=60)[1]
        if self._ffmpeg.returncode:
            raise GuestError(f"The film broke off: {said.decode(errors='replace')[-2000:]}")
        self._guest.get(self._film, target)
