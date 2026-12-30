"""What runs on the sandbox's desktop beside a task: Chrome, the screen recording and the loop that
keeps the screen on. ``sandbox`` is the lane's sandbox, which has started."""

from __future__ import annotations
import time as time
import subprocess as subprocess
import logging as logging
import re as re
import shlex
from pathlib import Path as Path

from tide.evaluation.records.run_records import read_json, write_json
from tide.sandbox.apptainer import CHROME_LOCAL_ONLY
from tide.sandbox.apptainer import Container
from tide.sandbox.apptainer import chrome_graphics_flags
from tide.sandbox.apptainer import recording_codec_flags
from tide.sandbox.apptainer import recording_encoder
from tide.sandbox.browser.cdp import CDP_HOST
from tide.sandbox.sound import DesktopSound

logger = logging.getLogger(__name__)


def _run_retry(cmd, *, timeout, retries=2, **kw):
    """Run a host or container command, retrying transient timeouts during startup."""
    last = None
    for attempt in range(retries + 1):
        try:
            return subprocess.run(cmd, timeout=timeout, **kw)
        except subprocess.TimeoutExpired as e:
            last = e
            logger.warning(
                "apptainer exec timed out (attempt %d/%d): %s",
                attempt + 1,
                retries + 1,
                " ".join(map(str, cmd[:6])),
            )
    raise last


def open_page(sandbox: Container, url: str, debug_port: int):
    """Open a task URL in ordinary Chrome with a CDP inspection port."""
    _launch_chrome(sandbox, url, debug_port)
    time.sleep(8)
    logger.info(f"Opened local URL in Chrome (CDP {debug_port}): {url}")


CHROME_PROFILE = "/home/user/.config/google-chrome-agent"
# In Default/Preferences of a new profile: the switch that turns translating off no longer keeps its bubble away,
# which covers a corner of the page.
CHROME_PREFERENCES = '{"translate": {"enabled": false}}'


def _launch_chrome(sandbox: Container, url: str, debug_port: int):
    def dx(cmd, detached=False, timeout=30):
        full = sandbox.command(["bash", "-c", cmd], detached=detached)
        return _run_retry(full, capture_output=True, text=True, timeout=timeout)

    dx(
        "pkill -9 xfce4-screensaver 2>/dev/null; "
        "xset s off s noblank 2>/dev/null; "
        "xfconf-query -c xfce4-screensaver -p /saver/enabled -s false -n -t bool 2>/dev/null; "
        "xfconf-query -c xfce4-screensaver -p /lock/enabled -s false -n -t bool 2>/dev/null; true"
    )
    dx(
        f"pkill -f '[u]ser-data-dir={CHROME_PROFILE}' 2>/dev/null; "
        f"pkill -f '[r]emote-debugging-port={debug_port}' 2>/dev/null; true"
    )
    dx(
        f"rm -rf {CHROME_PROFILE}; mkdir -p {CHROME_PROFILE}/Default; "
        f"echo {shlex.quote(CHROME_PREFERENCES)} > {CHROME_PROFILE}/Default/Preferences"
    )
    dx(
        f"google-chrome-stable --no-sandbox --no-first-run "
        f"--no-default-browser-check --disable-features=Translate --start-maximized "
        f"{chrome_graphics_flags(explicit_cpu=False)} {shlex.quote(CHROME_LOCAL_ONLY)} "
        f"--user-data-dir={CHROME_PROFILE} "
        f"--remote-debugging-port={debug_port} --remote-allow-origins=* '{url}'",
        detached=True,
    )
    ready = dx(
        f"for i in $(seq 1 50); do curl -sf http://{CDP_HOST}:{debug_port}/json "
        f">/dev/null 2>&1 && exit 0; sleep .2; done; exit 1",
        timeout=15,
    )
    if ready.returncode != 0:
        raise RuntimeError(
            f"Chrome's debugging port {CDP_HOST}:{debug_port} did not answer within 10 s"
        )


def keep_awake(sandbox: Container):
    """Keep the X display awake for the whole run.

    Xvfb has no DPMS and xfce's xfsettingsd re-applies a 300s screen-blank timer,
    so during idle stretches (e.g. when the model is rate-limited) the desktop
    blanks to BLACK — which the agent then captures and 'sees', getting stuck. A
    detached loop disables that timer every 60s, long before it can run out, so the
    screen never blanks. It does not use `xset s reset`, which also starts the X
    server's idle time anew: an agent that stops for its user takes that for the
    user's hand. Dies with the container (next run starts fresh)."""
    try:
        subprocess.run(
            sandbox.command(
                [
                    "bash",
                    "-c",
                    "while true; do xset s off s noblank s 0 0 2>/dev/null; sleep 60; done",
                ],
                detached=True,
            ),
            check=True,
            timeout=10,
        )
        logger.info("Screensaver keepalive started (prevents idle screen-blank)")
    except Exception as e:
        logger.warning(f"could not start screensaver keepalive: {e}")


def start_recording(sandbox: Container, run_dir: Path) -> bool:
    """Start a real screen recording of the lane-local desktop inside the container.

    ffmpeg must run in the container because the host can't reach the container's
    X display. Detached; finalized later by stop_recording(). Captures the
    true session (cursor, animations, windows) — unlike the frame-composited video.
    """
    try:
        launched_at = time.time()
        subprocess.run(
            sandbox.command(
                [
                    "bash",
                    "-c",
                    "ffmpeg -y -f x11grab -draw_mouse 1 -video_size 1920x1080 -framerate 12 "
                    f"-i {sandbox.display} {recording_codec_flags()} "
                    "-pix_fmt yuv420p /tmp/recording.mp4 "
                    "> /tmp/ffmpeg.log 2>&1",
                ],
                detached=True,
            ),
            check=True,
            timeout=10,
        )
        # Wait until the X11 input has opened, before a time-sensitive task reset.
        # This is setup time and must never consume the task's scored horizon.
        ready = subprocess.run(
            sandbox.command(
                [
                    "bash",
                    "-c",
                    "for i in {1..50}; do grep -q 'Duration: N/A, start:' /tmp/ffmpeg.log && exit 0; "
                    "sleep 0.1; done; exit 1",
                ],
            ),
            capture_output=True,
            timeout=10,
        )
        if ready.returncode:
            logger.warning("Screen recorder did not report its first input timestamp")
        logger.info(
            "Screen recording started (ffmpeg x11grab %s, %s encoder -> /tmp/recording.mp4)",
            sandbox.display,
            recording_encoder(),
        )
        write_json(
            run_dir / "recording-timing.json",
            {
                "launch_unix_s": launched_at,
                "kind": "x11grab",
                "fps": 12,
            },
        )
        return True
    except Exception as e:
        logger.warning(f"Could not start screen recording (is ffmpeg in the image?): {e}")
        return False


def stop_recording(
    sandbox: Container,
    run_dir: Path,
    frames_dir: Path,
    fps: float,
    *,
    sound: DesktopSound | None = None,
):
    """Stop the recording (SIGINT so the MP4 is finalized) and copy it out as
    video.mp4, with the ``sound`` somebody listened to. Falls back to compositing the frames captured once per decision if the
    recording is missing or empty. ``fps`` is the model-input rate, a ceiling on the decision
    rate: the composite runs faster than the episode wherever decisions were further apart."""
    out = run_dir / "video.mp4"
    try:
        subprocess.run(
            sandbox.command(["pkill", "-INT", "-f", "ffmpeg.*x11grab"]),
            capture_output=True,
            timeout=10,
        )
        # Wait for ffmpeg to flush the moov atom and exit.
        for _ in range(20):
            r = subprocess.run(
                sandbox.command(["pgrep", "-f", "ffmpeg.*x11grab"]),
                capture_output=True,
                timeout=10,
            )
            if r.returncode != 0:
                break
            time.sleep(0.3)
        size = subprocess.run(
            sandbox.command(["bash", "-c", "stat -c %s /tmp/recording.mp4 2>/dev/null || echo 0"]),
            capture_output=True,
            text=True,
            timeout=10,
        ).stdout.strip()
        if size.isdigit() and int(size) > 1024:
            sandbox.copy_out("/tmp/recording.mp4", out)
            # X11's first input PTS is the recording origin; process-launch time is not.
            try:
                sandbox.copy_out("/tmp/ffmpeg.log", run_dir / "recording-ffmpeg.log")
                text = (run_dir / "recording-ffmpeg.log").read_text(errors="replace")
                match = re.search(r"Duration: N/A, start: ([0-9.]+)", text)
                metadata = read_json(run_dir / "recording-timing.json")
                if match and abs(float(match.group(1)) - metadata.get("launch_unix_s", 0)) < 30:
                    metadata["first_frame_unix_s"] = float(match.group(1))
                    metadata["saved_unix_s"] = time.time()
                    write_json(run_dir / "recording-timing.json", metadata)
                    if sound is not None:
                        _add_sound(sandbox, out, sound, metadata["first_frame_unix_s"])
            except Exception as exc:
                logger.warning("Could not retain recording clock: %s", exc)
            logger.info(f"Screen recording saved: {out} ({int(size) // 1024} KB)")
            return
        logger.warning("Screen recording empty/missing — falling back to frame-composited video")
    except Exception as e:
        logger.warning(f"Stop/copy recording failed ({e}) — falling back to frame-composited video")
    make_video(frames_dir, out, fps=fps)


def _add_sound(sandbox: Container, film: Path, sound: DesktopSound, begins_unix_s: float):
    """Put what was played since the first picture into the film, in the sandbox, which has ffmpeg."""
    wav = film.with_name("sound.wav")
    sound.save(wav, begins_unix_s)
    sandbox.put(wav, "/tmp/sound.wav")
    made = sandbox.run(
        [
            *("ffmpeg", "-y", "-i", "/tmp/recording.mp4", "-i", "/tmp/sound.wav"),
            *("-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "/tmp/with-sound.mp4"),
        ]
    )
    if made.returncode:
        raise RuntimeError(f"ffmpeg did not take the sound: {made.stderr[-300:]}")
    sandbox.copy_out("/tmp/with-sound.mp4", film)


def make_video(frames_dir: Path, output_path: Path, fps: float):
    """Assemble the continuously-captured frames into a REAL-TIME video:
    captured at `fps` across the session and played back at `fps`, so the
    video duration equals the run's wall-clock duration."""
    try:
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-framerate",
                str(fps),
                "-i",
                str(frames_dir / "frame_%05d.jpeg"),
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-vf",
                "scale=1920:1080",
                str(output_path),
            ],
            capture_output=True,
            timeout=300,
        )
        logger.info(f"Real-time video saved: {output_path}")
    except (FileNotFoundError, subprocess.TimeoutExpired):
        logger.warning("ffmpeg not available, skipping video")
