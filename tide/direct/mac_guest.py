"""One macOS virtual machine, run by Tart on a Mac (mac.py), and the small Linux one beside it in which the
server of some tasks runs.

A guest is cloned from an image and deleted when it stops, so nothing an episode does outlives it. It
runs without a window and does not touch the Mac's own screen, mouse or keyboard. The Mac needs
Apple silicon, and Apple allows two running macOS guests on it at a time; Linux ones do not count.

Whatever goes wrong here with the Mac, the guest or the way to them is a GuestError.
"""

from __future__ import annotations

import json
import re
import shlex
import shutil
import subprocess
import tempfile
import time
from collections.abc import Iterator, Sequence
from contextlib import AbstractContextManager, contextmanager, suppress
from pathlib import Path
from threading import Thread
from typing import TYPE_CHECKING
from uuid import uuid4

from tide.direct.desktop import MacDesktop
from tide.direct.guest import GuestError
from tide.direct.mac import Mac, mac_at, on_mac
from tide.direct.permissions import Asked, allowed
from tide.direct.recording import Recording
from tide.direct.ssh import SSH, SshGuest, public_key
from tide.sandbox import watch
from tide.sandbox.apptainer import ImageSpec, source_fingerprint
from tide.tasks.serve import Place

if TYPE_CHECKING:
    from tide.tasks.folder import Task

# tide's own copy of Tart on the Mac (image.py), and the logs of the guests it runs.
FOLDER = "~/.tide"
TART = f"{FOLDER}/tart.app/Contents/MacOS/tart"
USER = "admin"
PASSWORD = "admin"  # the published images'; a guest is reachable from its Mac alone
# A Python for what tide and the applications run in the guest: macOS brings none.
PYTHON = "/opt/tide/python/bin/python3"
# A person sees the guest's screen on theirs, where one pixel to a point is blurred.
SHARP_SCREEN = Path(__file__).with_name("sharp_screen.py")
# Says how many points of the Mac's own screen the menu bar and the Dock leave free. macOS gives a new window of Tart's
# the size of the last one, on whatever screen that was: until _WINDOW_IS_THERE it does not.
_ROOM = """osascript -l JavaScript -e '
ObjC.import("AppKit");
const tart = $.NSUserDefaults.alloc.initWithSuiteName("com.github.cirruslabs.tart");
for (const key of ObjC.deepUnwrap(tart.dictionaryRepresentation.allKeys))
  if (/^NSWindow Frame .*tart\\.VMView/.test(key)) tart.removeObjectForKey(key);
tart.setBoolForKey(true, "ApplePersistenceIgnoreState");
const free = $.NSScreen.mainScreen.visibleFrame.size;
free.width + " " + free.height'"""
_WINDOW_IS_THERE = "defaults delete com.github.cirruslabs.tart ApplePersistenceIgnoreState || true"
_TITLE_BAR = 28  # points of a window's height
_RELAY = Path(__file__).with_name("relay.pl")
# macOS is at work with all its processors for half a minute after its start, and calm after one. Meanwhile
# an application may start without its window, and the Dock may not take one. Until most of the
# processors' time has been free for four seconds, or for a minute at most:
_UNTIL_CALM = (
    "top -l 30 -s 2 -n 0 | "
    "awk '/^CPU usage/ { calm = $7 + 0 > 80 ? calm + 1 : 0; if (calm == 2) exit }'"
)
# A line a second as watch.py has them, but for the stops: a Mac need not have a Python. iostat's first line of
# numbers is an average since the Mac was switched on.
_LOAD = (
    "LC_ALL=C iostat -n 0 -w 1 | LC_ALL=C awk '/^[ 0-9.]+$/ && seen++ { "
    'ask = "sysctl -n hw.ncpu hw.memsize kern.memorystatus_level | xargs"; '
    "ask | getline of; close(ask); split(of, mac); "
    'printf "{\\"processors\\": %d, \\"busy\\": %.3f, \\"memory_gb\\": %.2f}\\n", '
    "mac[1], 1 - $3 / 100, mac[2] * mac[3] / 1e11; fflush() }'"
)
# In a Linux guest: the image of the task's server, and the port that server listens at.
SERVER_IMAGE = "/opt/server.sif"
_SERVER_PORT = 8000


@contextmanager
def _relayed(
    mac: Mac, seconds: int, peer: str, target: str
) -> Iterator[tuple[str, subprocess.Popen]]:
    """What ``target`` serves on the network of the Mac's guests, led to the guest ``peer`` (relay.pl): its
    address there, and the relay, which stands while the context is open."""
    line = shlex.join(["perl", "-e", _RELAY.read_text(), str(seconds), peer, target])
    pipe = subprocess.PIPE
    with subprocess.Popen(
        mac.command(line), stdin=pipe, stdout=pipe, stderr=subprocess.STDOUT
    ) as relay:
        try:
            said = relay.stdout.readline().decode(errors="replace").strip()
            if not said.startswith("http://"):
                raise GuestError(f"{mac.called} leads nobody to {target}: {said}")
            yield said, relay
        finally:
            relay.terminate()


@contextmanager
def shown_on_mac(host: str, port: int) -> Iterator[str]:
    """Open what this computer serves at ``port`` in the Mac's browser; its address there, which holds
    while the context is open."""
    mac = mac_at(host)
    with mac.lent(port) as address:
        mac.run(f"open {address}")
        yield address


def screen_in_window(free: str) -> str:
    """The screen, as Tart takes it, of a guest that a person sees in a window. Tart's window is as large as that
    and cannot be made smaller, so it is what ``free`` has room for. The guest's desktop has its 1920x1080 points
    all the same (sharp_screen.py)."""
    width, height = map(float, free.split())
    width = int(min(1920, width, (height - _TITLE_BAR) * 16 / 9)) // 16 * 16
    return f"{width}x{width * 9 // 16}pt"


class Presses:
    """How often the guest's buttons and keys go down from now until ``end``, and when, as macOS counts
    them: by a hand or by a program, a person's and a product's alike. What a program does to an
    application without them, such as through its accessibility, is not among them."""

    # The session's count (0) of an event: the left, right and other buttons, and the keys.
    _COUNT = (
        'osascript -l JavaScript -e \'ObjC.import("CoreGraphics"); '
        '[1, 3, 25, 10].map(kind => $.CGEventSourceCounterForEventType(0, kind)).join(" ")\''
    )
    # A word for each that comes, and for a turn of the wheel.
    _WATCH = (
        'osascript -l JavaScript -e \'ObjC.import("CoreGraphics"); let before; while (true) { '
        "const now = [1, 3, 25, 10, 22].map(kind => Number($.CGEventSourceCounterForEventType(0, kind))); "
        'const came = (before || now).map((n, i) => (["click", "click", "click", "key", "wheel"][i] '
        '+ "\\n").repeat(Math.max(0, now[i] - n))).join(""); '
        "if (came) $.NSFileHandle.fileHandleWithStandardOutput.writeData($(came).dataUsingEncoding(4)); "
        "before = now; delay(0.02) }'"
    )

    def __init__(self, guest: MacGuest):
        self._guest = guest
        self.seen: list[tuple[float, str]] = []  # by this computer's clock, up to 0.2 s late
        self._watch = guest.follow(self._WATCH)
        Thread(target=self._note, daemon=True).start()
        self._before = self._count()

    def _note(self) -> None:
        for word in self._watch.stdout:
            self.seen.append((time.monotonic(), word.decode().strip()))

    def close(self) -> None:
        self._watch.terminate()

    def end(self) -> dict:
        left, right, other, keys = (
            now - before for now, before in zip(self._count(), self._before, strict=True)
        )
        return {"clicks": left + right + other, "keys": keys}

    def _count(self) -> list[int]:
        return [int(count) for count in self._guest.run(self._COUNT).stdout.split()]


class MacGuest(SshGuest):
    folder = "/private/var/tide"
    product_folder = "/opt/tide/product"
    python = PYTHON
    _tar_options = "--no-xattrs --no-mac-metadata"  # leave out what only macOS reads

    def __init__(self, name: str, *, host: str, vnc: bool = False, window: bool = False):
        """``host``: the Mac it runs on, as mac_at takes it."""
        self.name = name
        self.host = host
        self.vnc = vnc
        self.window = window
        self.address: str | None = None
        self._lives_s: int | None = None
        # Not in $TMPDIR, whose path on a Mac is so long that no socket fits in it.
        self._folder = Path(tempfile.mkdtemp(prefix="tide-mac-", dir="/tmp"))
        # ``ssh -F <ssh_config> <name>`` reaches the guest while it runs.
        self.ssh_config = self._folder / "ssh"

    # ---- its life ----------------------------------------------------------------------------
    def start(
        self, image: str | None = None, *, lives_s: int | None = None, timeout: float = 180
    ) -> None:
        """Clone ``image``, when one is given, and start; return once the user's desktop is there.
        After ``lives_s`` seconds the Mac deletes the guest by itself, whatever has become of tide."""
        if image is not None:
            on_mac(
                self.host,
                f"{TART} clone {shlex.quote(image)} {shlex.quote(self.name)}",
                timeout=300,
            )
        deadline = time.monotonic() + timeout
        self.address = self.boot(lives_s=lives_s)
        self._write_ssh_config()
        self._wait_for_desktop(deadline)
        if self.window:
            self.run(f"{PYTHON} -", stdin=SHARP_SCREEN.read_bytes())

    def boot(self, *, recovery: bool = False, lives_s: int | None = None) -> str | None:
        """Switch it on and return its address; None in macOS Recovery, which has only a screen."""
        self._lives_s = lives_s
        name = shlex.quote(self.name)
        log = f"{FOLDER}/{name}.log"
        if self.window:
            screen = screen_in_window(on_mac(self.host, _ROOM))
            on_mac(self.host, f"{TART} set {name} --display {screen} --no-display-refit")
        # In a window the guest has the Mac's sound and gets every key, also the Mac's own shortcuts.
        options = "--capture-system-keys" if self.window else "--no-graphics --no-audio"
        options += " --vnc-experimental" if self.vnc or recovery else ""
        options += " --recovery" if recovery else ""
        run = f"{TART} run {options} {name}"
        if lives_s is not None:
            # An alarm stays set when a program becomes another one. It ends Tart, and the guest with
            # it; 142 is a shell's exit code for that.
            run = f"perl -e 'alarm shift; exec @ARGV' {lives_s} {run}"
            run = shlex.quote(f"{run}; [ $? != 142 ] || {{ {TART} delete {name}; rm -f {log}; }}")
            run = f"sh -c {run}"
        # In a session of its own: on this computer it outlives tide's, also one that is stopped.
        apart = "perl -MPOSIX -e 'POSIX::setsid; exec @ARGV'"
        on_mac(
            self.host,
            f"nohup {apart} caffeinate -i {run} >{log} 2>&1 </dev/null & "
            f"sleep 1; kill -0 $! || {{ cat {log} >&2; exit 1; }}",
        )
        if recovery:
            return None
        try:
            return on_mac(self.host, f"{TART} ip --wait 120 {name}", timeout=130)
        finally:
            if self.window:
                on_mac(self.host, _WINDOW_IS_THERE)

    def _write_ssh_config(self) -> None:
        way = mac_at(self.host).way
        self._lead_ssh_to(self.address, USER, *way)
        if way:  # the user's own configuration counts for the Mac on it, and not for the guest
            with self.ssh_config.open("a") as config:
                config.write(f"\nHost * !{self.name}\n  Include ~/.ssh/config\n")

    def _wait_for_desktop(self, deadline: float) -> None:
        # The Dock runs once the user is signed in.
        self._wait_for("pgrep -x Dock", deadline, "showed no desktop")
        self.run(_UNTIL_CALM, timeout=90, check=False)

    def _wait_for(self, command: str, deadline: float, otherwise: str) -> None:
        """Return once ``command`` succeeds in the guest."""
        while True:
            try:
                self.run(command, timeout=15)
                return
            except GuestError as error:
                if time.monotonic() > deadline:
                    raise GuestError(f"{self.name} {otherwise}: {error}") from None
                if "Permission denied" in str(error):  # another computer made its image
                    self.let_in(self.address)
            time.sleep(0.2)

    def let_in(self, address: str) -> None:
        """Give this computer's key to the guest at ``address`` on its Mac, by the password that the published
        image has."""
        script = f"{FOLDER}/askpass-{self.name}"
        on_mac(
            self.host,
            f"printf '#!/bin/sh\\necho {PASSWORD}\\n' >{script} && chmod 700 {script}; "
            f"SSH_ASKPASS=$(echo {script}) SSH_ASKPASS_REQUIRE=force ssh -o StrictHostKeyChecking=no "
            "-o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o PubkeyAuthentication=no "
            f"{USER}@{address} 'mkdir -p ~/.ssh && chmod 700 ~/.ssh && cat >>~/.ssh/authorized_keys && "
            f"chmod 600 ~/.ssh/authorized_keys && sync'; code=$?; rm -f {script}; exit $code",
            stdin=(public_key() + "\n").encode(),
        )

    def screen_url(self) -> str | None:
        """Where the guest's screen can be watched from the Mac, for a guest started with vnc."""
        log = f"{FOLDER}/{shlex.quote(self.name)}.log"
        return on_mac(self.host, f"grep -o 'vnc://[^ ]*' {log} || true").rstrip(".") or None

    @contextmanager
    def screen(self) -> Iterator[tuple[int, str]]:
        """A port of this computer that leads to the guest's VNC server while the context is open,
        and the server's password."""
        found = re.fullmatch(r"vnc://:([^@]*)@[^:]*:([0-9]+)", self.screen_url() or "")
        if found is None:
            raise GuestError(f"{self.name} serves no screen")
        with mac_at(self.host).forward(int(found[2])) as port:
            yield port, found[1]

    @contextmanager
    def beside(self, image: ImageSpec) -> Iterator[Place]:
        """A place for a server that runs in ``image``: a Linux guest of the same Mac, there while the
        context is open."""
        server = LinuxGuest(f"{self.name[:40]}-linux-{uuid4().hex[:4]}", host=self.host)
        try:
            server.start(linux_image(image), lives_s=self._lives_s)
            with server.serving(self) as place:
                yield place
        finally:
            # As with the guest itself: what was judged stays judged, and the Mac deletes it in time.
            with suppress(GuestError):
                server.delete()

    def wait_until_off(self, timeout: float) -> None:
        """Wait for a guest that switches itself off."""
        deadline = time.monotonic() + timeout
        listed = f"{TART} list --source local --format json"
        while any(
            vm["Name"] == self.name and vm["State"] == "running"
            for vm in json.loads(on_mac(self.host, listed))
        ):
            if time.monotonic() > deadline:
                raise GuestError(f"{self.name} did not switch off")
            time.sleep(1)

    def shut_down(self) -> None:
        self._hang_up()
        on_mac(self.host, f"{TART} stop {shlex.quote(self.name)}", timeout=90)

    def delete(self) -> None:
        """Stop the guest if it runs and delete it with everything on it."""
        name = shlex.quote(self.name)
        try:
            self.shut_down()
        except GuestError:
            pass  # not running, or gone; delete says so when it is neither
        on_mac(self.host, f"{TART} delete {name} && rm -f {FOLDER}/{name}.log")
        shutil.rmtree(self._folder, ignore_errors=True)

    # ---- for an episode (guest.py) -----------------------------------------------------------
    def system(self, task: Task) -> MacDesktop:
        return MacDesktop(self)

    def film(self) -> Recording:
        return Recording(self)

    def allows(self, after_s: float | None) -> AbstractContextManager[Sequence[Asked]]:
        return super().allows(None) if after_s is None else allowed(self, after_s)

    def presses(self) -> Presses:
        return Presses(self)

    def load(self) -> watch.Load:
        program = f"{self.folder}/watch.py"
        self.put(watch.__file__, program)
        return watch.Load(
            watched(self.host), watch.Watch(self.follow(f"exec {self.python} -I {program}"))
        )

    def computer(self) -> str:
        return computer_of(self.host)


def built_on_mac(image: ImageSpec) -> str:
    """The fingerprint of ``image`` as a Mac builds it, the same for every computer that has it do so."""
    return source_fingerprint(image, "arm64")


def watched(host: str) -> watch.Watch:
    """How the Mac fares from now on. Every guest and program on it shares its processors, so another one's
    work makes an agent slower."""
    return watch.Watch(
        subprocess.Popen(
            mac_at(host).command(_LOAD),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    )


def computer_of(host: str) -> str:
    """The processor of the Mac ``host``."""
    return on_mac(host, "sysctl -n machdep.cpu.brand_string").strip()


def linux_image(image: ImageSpec) -> str:
    """The name on a Mac of what LinuxGuest starts from to run ``image`` (image.py ensure_linux_images)."""
    return f"tide-linux-{image.definition.stem}-{built_on_mac(image)[:8]}"


class LinuxGuest(MacGuest):
    """A small Linux machine on the Mac, without a screen, for the server of one task."""

    def _wait_for_desktop(self, deadline: float) -> None:
        self._wait_for(
            "true", deadline, "did not start"
        )  # it has none, and answers before SSH does

    @contextmanager
    def serving(self, browser: MacGuest) -> Iterator[_InGuest]:
        # The server listens at 127.0.0.1, as everywhere, and the Mac comes from outside.
        rules = "add table ip tide; add chain ip tide in { type nat hook prerouting priority dstnat; }; "
        rules += f"add rule ip tide in tcp dport {_SERVER_PORT} dnat to 127.0.0.1"
        self.run(
            f"mkdir -p {_InGuest.HOME} {_InGuest.TMP} && "
            f"sudo sysctl -qw net.ipv4.conf.all.route_localnet=1 && sudo nft {shlex.quote(rules)}"
        )
        with self.forward(_SERVER_PORT) as port:
            yield _InGuest(self, browser, port)


class _InGuest:
    """The image of a Linux guest, with folders of its own as Container gives it (sandbox/apptainer.py)."""

    HOME, TMP = f"/home/{USER}/server/home", f"/home/{USER}/server/tmp"
    port = _SERVER_PORT

    def __init__(self, guest: LinuxGuest, browser: MacGuest, port: int):
        self._guest, self._browser = guest, browser
        self.address = f"http://127.0.0.1:{port}"

    def bring(self, folder: Path) -> str:
        self._guest.put(folder, f"{self.HOME}/{folder.name}")
        return f"/home/user/{folder.name}"

    def command(self, args: Sequence[str]) -> list[str]:
        given = f"--home {self.HOME}:/home/user --bind {self.TMP}:/tmp --pwd /home/user"
        shut = "--containall --cleanenv --no-mount hostfs,bind-paths,cwd --env LANG=C.UTF-8"
        line = f"apptainer exec {shut} {given} {SERVER_IMAGE} {shlex.join(args)}"
        return [*SSH, "-F", str(self._guest.ssh_config), self._guest.name, line]

    def lent(self) -> AbstractContextManager[tuple[str, subprocess.Popen]]:
        guest, browser = self._guest, self._browser
        target = f"{guest.address}:{self.port}"
        return _relayed(mac_at(guest.host), guest._lives_s or 0, browser.address, target)
