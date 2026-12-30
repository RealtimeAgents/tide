"""The images macOS guests are cloned from. Each is made once per Mac and stays switched off.

The first, IMAGE, is a published macOS of a fixed version with the tasks' applications on it and
System Integrity Protection off, without which no script can give an application the permission to
see the screen and use the mouse. Every product to be tested gets an image of its own made from it,
with the product installed and its permissions given. What an image has on it stands in a file beside
its disk (identity).
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterable
from pathlib import Path

from tide.direct.mac import mac_at, on_mac
from tide.direct.mac_guest import (
    FOLDER,
    PASSWORD,
    SERVER_IMAGE,
    TART,
    USER,
    GuestError,
    LinuxGuest,
    MacGuest,
    built_on_mac,
    linux_image,
)
from tide.direct.product import Product
from tide.direct.recording import FFMPEG
from tide.direct.software import Software, own_apps
from tide.sandbox.apptainer import ImageSpec
from tide.sandbox.machine import Equipment
from tide.tasks.folder import Task, problems

TART_URL = "https://github.com/openai/tart/releases/download/2.43.0/tart.tar.gz"
TART_SHA256 = "5816bc7d7c292bea1255a0f6a394d3765b07fe776ed899cf8e8de4459a2c1411"
# macOS alone, signed in by itself and never asleep, with SSH; 24 GB to download.
MACOS = "ghcr.io/cirruslabs/macos-tahoe-vanilla:26.6.2"
PYTHON_URL = (
    "https://github.com/astral-sh/python-build-standalone/releases/download/20261215/"
    "cpython-3.12.16%2B20261215-aarch64-apple-darwin-install_only_stripped.tar.gz"
)
PYTHON_SHA256 = "608715a9847420a9928bdf8d2fb8138b85fdd688880a5f957c25513160597255"
# The Codex CLI, for products that work on a ChatGPT plan; signed in only while an episode runs.
CODEX_URL = (
    "https://github.com/openai/codex/releases/download/rust-v0.180.0/"
    "codex-package-aarch64-apple-darwin.tar.gz"  # the whole package: codex runs programs beside it
)
CODEX_SHA256 = "5f97f7d00c22de7823bfd2da5561a0f76c444749b7b0917fd6ffaa33831934b1"
# The recorder of tide's Linux desktop, for macOS.
FFMPEG_URL = (
    "https://github.com/eugeneware/ffmpeg-static/releases/download/b6.1.1/ffmpeg-darwin-arm64.gz"
)
FFMPEG_SHA256 = "8923876afa8db5585022d7860ec7e589af192f441c56793971276d450ed3bbfa"
# The guest's microphone: a sound device that hears what is played to it, which is where speech.py
# plays the user's sentences. What applications play goes to the speaker Tart gives a guest without
# sound (--no-audio), which leads nowhere: the microphone does not hear it, nor does the Mac.
SOUND_URL = "https://existential.audio/downloads/BlackHole2ch-0.7.1.pkg"
SOUND_SHA256 = "57b540f27a3e29c37e310e01bee0fdfab76733087e47f997ef9dccf851400dcf"
VNC = ["uvx", "-q", "--from", "vncdotool==2.0.0"]
VNCDO = [*VNC, "vncdo"]
IMAGE = "tide-macos"

# One pixel to a point, so that a screenshot and the accessibility tree give the same positions.
DISPLAY = "1920x1080px"

PROVISION = f"""set -e
cd "$(mktemp -d)"
curl -fsSL -o python.tgz '{PYTHON_URL}'
echo '{PYTHON_SHA256}  python.tgz' | shasum -a 256 -c - >/dev/null
sudo mkdir -p /opt/tide && sudo tar -C /opt/tide -xzf python.tgz
# Harbor's folders at the root, which macOS makes at the next start (man synthetic.conf).
sudo mkdir -p /private/var/tide/logs /private/var/tide/tests && sudo chown -R {USER} /private/var/tide
printf 'logs\\tprivate/var/tide/logs\\ntests\\tprivate/var/tide/tests\\n' | sudo tee /etc/synthetic.conf >/dev/null
# Nothing that comes by itself: no updates, no windows of an earlier session, no news on the desktop.
sudo softwareupdate --schedule off >/dev/null
for key in AutomaticCheckEnabled AutomaticDownload AutomaticallyInstallMacOSUpdates CriticalUpdateInstall ConfigDataInstall; do
  sudo defaults write /Library/Preferences/com.apple.SoftwareUpdate $key -bool false
done
defaults write com.apple.loginwindow TALLogoutSavesState -bool false
defaults write com.apple.WindowManager StandardHideWidgets -bool true
defaults write com.apple.Terminal NSQuitAlwaysKeepsWindows -bool false
pkill -x Terminal || true
# The published image was switched off with a Terminal open, which every sign-in would open again.
defaults -currentHost delete com.apple.loginwindow TALAppsToRelaunchAtLogin 2>/dev/null || true
rm -rf ~/Library/Saved\\ Application\\ State/com.apple.Terminal.savedState ~/.zsh_history ~/.zsh_sessions
curl -fsSL -o codex.tgz '{CODEX_URL}'
echo '{CODEX_SHA256}  codex.tgz' | shasum -a 256 -c - >/dev/null
mkdir -p ~/.local/bin ~/.local/codex && tar -C ~/.local/codex -xzf codex.tgz
ln -s ~/.local/codex/bin/codex ~/.local/bin/codex && ~/.local/bin/codex --version >/dev/null
curl -fsSL -o ffmpeg.gz '{FFMPEG_URL}'
echo '{FFMPEG_SHA256}  ffmpeg.gz' | shasum -a 256 -c - >/dev/null
gunzip ffmpeg.gz && chmod +x ffmpeg && sudo mkdir -p {Path(FFMPEG).parent} && sudo mv ffmpeg {FFMPEG}
curl -fsSL -o sound.pkg '{SOUND_URL}'
echo '{SOUND_SHA256}  sound.pkg' | shasum -a 256 -c - >/dev/null
sudo installer -pkg sound.pkg -target / >/dev/null
# No banners: which ones come, and when, differs from one start to the next.
launchctl disable gui/$(id -u)/com.apple.notificationcenterui.agent
"""

# What tide itself does in the guest, over SSH: it films the screen, moves windows, writes the notes,
# mails, appointments and reminders a desktop begins with, and plays the user's sentences into the
# microphone, for which macOS asks as it does for listening to one; until somebody answered, none would
# be heard.
OWN_SERVICES = (
    "kTCCServiceAccessibility kTCCServicePostEvent kTCCServiceScreenCapture "
    "kTCCServiceAppleEvents kTCCServiceCalendar kTCCServiceReminders kTCCServiceAddressBook "
    "kTCCServiceMicrophone"
)
SSH_IN_GUEST = "/usr/libexec/sshd-keygen-wrapper"

# The versions an image has: of macOS, and of every application beside those that come with it.
VERSIONS = """sw_vers -productVersion
find /Applications ~/Applications -maxdepth 1 -name '*.app' 2>/dev/null | while read -r app; do
  version=$(plutil -extract CFBundleShortVersionString raw "$app/Contents/Info.plist")
  printf '%s\\t%s\\n' "$(basename "$app" .app)" "$version"
done"""
# Those that do come with it, by name; the Finder lies in the last of these folders.
MACOS_APPLICATIONS = """cd /System
find Applications Applications/Utilities Library/CoreServices -maxdepth 1 -name '*.app' -exec basename {} .app ';'"""

# In macOS Recovery, whose start screen offers the disk and Options: open Options, then a terminal.
PROTECTION_OFF = """key right pause 1 key right pause 1 key enter pause 25 key alt-shift-t pause 6
type csrutil%disable key enter pause 4 type y key enter pause 4 type {user} key enter pause 2
type {password} key enter pause 15 type halt key enter"""

SERVICES = {
    "accessibility": "kTCCServiceAccessibility kTCCServicePostEvent",
    "screen": "kTCCServiceScreenCapture",
    "microphone": "kTCCServiceMicrophone",
    "speech-recognition": "kTCCServiceSpeechRecognition",
    "input": "kTCCServiceListenEvent",
    "automation": "kTCCServiceAppleEvents",
    "calendars": "kTCCServiceCalendar",
    "reminders": "kTCCServiceReminders",
    "folders": "kTCCServiceSystemPolicyDesktopFolder kTCCServiceSystemPolicyDocumentsFolder "
    "kTCCServiceSystemPolicyDownloadsFolder",
}


def images(host: str) -> list[str]:
    return on_mac(host, f"{TART} list --source local --quiet").splitlines()


def size(host: str, image: str) -> tuple[int, float]:
    """The processors and the GB of memory that a machine made from ``image`` takes on the Mac."""
    said = json.loads(on_mac(host, f"{TART} get {shlex.quote(image)} --format json"))
    return said["CPU"], said["Memory"] / 1024


def _identity_file(image: str) -> str:
    # In Tart's folder of the image: renamed and deleted with it, and not copied to its clones.
    return f'"${{TART_HOME:-$HOME/.tart}}"/vms/{shlex.quote(image)}/tide.json'


def identity(host: str, image: str) -> dict:
    """What ``image`` has on it: the versions of ``macos`` and of the ``applications``, the names of
    the ``macos_applications`` that come with macOS, the ``apps`` that were installed for tasks and the
    ``product``, each of these two with its name, version and digest. Empty for an image that does not
    say."""
    file = _identity_file(image)
    return json.loads(on_mac(host, f"test ! -f {file} || cat {file}") or "{}")


# What a LinuxGuest is made from: Debian 13 with SSH, 0.6 GB to download, and Apptainer, which builds a
# task's image there from the definition that Linux builds it from.
LINUX = (
    "ghcr.io/cirruslabs/debian"
    "@sha256:d10f2a04b3a9a02befe051719c72c7d4a6056487c1cc19ace8aa1b19eacf4f89"
)
APPTAINER_URL = (
    "https://github.com/apptainer/apptainer/releases/download/v1.6.1/"
    "apptainer_1.6.1-trixie%2B_arm64.deb"
)
APPTAINER_SHA256 = "7269d5c3648ba28e3712530bea9b7ce64eee6c026fbe939804d8c579ae5ae26d"
LINUX_PROVISION = f"""set -e
cd "$(mktemp -d)"
curl -fsSL -o apptainer.deb '{APPTAINER_URL}'
echo '{APPTAINER_SHA256}  apptainer.deb' | sha256sum -c - >/dev/null
# Nothing that comes by itself, such as updates.
sudo systemctl disable -q --now $(systemctl list-unit-files -q --type timer --state enabled | cut -d' ' -f1)
export DEBIAN_FRONTEND=noninteractive
sudo -E apt-get -q update >/dev/null
sudo -E apt-get install -qy --no-install-recommends ./apptainer.deb nftables >/dev/null
"""


def ensure_linux_images(
    host: str, tasks: Iterable[Task], *, say: Callable[[str], None] = print
) -> None:
    """Make on the Mac what the servers of ``tasks`` that name an image run in. One that is there stays
    while its definition and the files that copies are the same."""
    wanted = {task.desktop.image for task in tasks} - {None}
    for image in sorted(wanted, key=lambda image: image.name):
        name = linux_image(image)
        made_of = {"of": built_on_mac(image), "linux": LINUX, "apptainer": APPTAINER_SHA256}
        if name in images(host) and identity(host, name) == made_of:
            continue
        say(f"The Linux that serves {image.definition.name}, once: some minutes")
        on_mac(host, f"caffeinate -i {TART} pull {LINUX} >{FOLDER}/pull.log 2>&1", timeout=3600)

        def before(guest: MacGuest) -> None:
            on_mac(host, f"{TART} set {guest.name} --cpu 2 --memory 2048")
            _let_in(guest)

        def fill(guest: MacGuest, image: ImageSpec = image) -> None:
            guest.run(LINUX_PROVISION, timeout=900)
            files = [image.definition, *image.sources]
            top = Path(os.path.commonpath([image.context, *files]))
            for file in files:
                guest.put(file, f"/tmp/recipe/{file.relative_to(top)}")
            build = f"sudo apptainer build {SERVER_IMAGE} {image.definition.name}"
            place = f"/tmp/recipe/{image.context.relative_to(top)}"
            guest.run(f"cd {place} && {build}", log=sys.stdout.buffer, timeout=3600)
            guest.run("sudo rm -rf /tmp/recipe")

        _make(host, name, LINUX, fill, made_of, before, LinuxGuest)


def check_image(host: str, image: str, product: Product) -> None:
    """ValueError unless ``image`` is there and was made from ``product`` as it is now."""
    mac = mac_at(host)
    anew = f"make it with tide setup{mac.option} --agent {product.folder}"
    if image not in images(host):
        raise ValueError(f"{mac.called} has no image {image}; {anew}")
    made_from = identity(host, image).get("product")
    if made_from is None:
        raise ValueError(
            f"{image} on {mac.called} does not say which product is on it; {anew} --rebuild"
        )
    check_made_from(f"{image} on {mac.called}", made_from, product, anew)


def check_made_from(image: str, made_from: dict, product: Product, anew: str) -> None:
    """ValueError unless ``image`` was ``made_from`` the ``product`` as it is now. ``anew`` says how to make
    it."""
    if made_from != (now := product.identity()):
        raise ValueError(
            f"{image} was made from another {made_from['name']} {made_from['version']} "
            f"than the {now['name']} {now['version']} in {product.folder}; {anew} --rebuild"
        )


def check_applications(host: str, image: str, tasks: Iterable[Task]) -> None:
    """ValueError unless ``image`` has every application on it that the desktops of ``tasks`` name. One
    that was made before images told which come with macOS is not judged: the desktop shows it then."""
    there = identity(host, image)
    if "macos_applications" not in there:
        return
    has = frozenset({*there["applications"], *there["macos_applications"]})
    guest = Equipment(image, "macos", has)
    if lacks := [problem for task in tasks for problem in problems(task, guest)]:
        adds = f" (tide setup{mac_at(host).option} --rebuild-base --app FOLDER adds an application)"
        raise ValueError("\n".join(problem + adds for problem in lacks))


def check_has(computer: str, image: str, there: dict, apps: Iterable[Software]) -> None:
    """ValueError unless ``image``, whose identity is ``there``, has these ``apps`` as they are now."""
    has = there.get("apps") or ()
    if lacking := [app.card.name for app in apps if app.identity() not in has]:
        raise ValueError(
            f"{computer} has {image} already, without this {', '.join(lacking)}; --rebuild-base "
            "makes it anew, with the applications that --app names then"
        )


def ensure_image(
    host: str, apps: list[Software], *, rebuild: bool = False, say: Callable[[str], None] = print
) -> None:
    """Make IMAGE, with the applications tide has and ``apps``, on the Mac ``host`` (mac.py). One that is
    there stays, unless ``rebuild``; ValueError when it lacks one of ``apps``."""
    say(f"Tart on {mac_at(host).called}")
    on_mac(
        host,
        f"mkdir -p {FOLDER} && cd {FOLDER} && {{ test -d tart.app || {{ "
        f"curl -fsSL -o tart.tgz {TART_URL} && echo '{TART_SHA256}  tart.tgz' | shasum -a 256 -c - "
        "&& tar -xzf tart.tgz tart.app && rm tart.tgz; }; }",
        timeout=600,
    )
    if IMAGE in images(host) and not rebuild:
        check_has(mac_at(host).called, IMAGE, identity(host, IMAGE), apps)
        return
    wanted = [*own_apps(), *apps]
    say(f"{MACOS} (24 GB, once)")
    on_mac(host, f"caffeinate -i {TART} pull {MACOS} >{FOLDER}/pull.log 2>&1", timeout=4 * 3600)

    def fill(guest: MacGuest) -> None:
        say("Setting macOS up")
        guest.run(PROVISION, timeout=900)
        _grant(guest, OWN_SERVICES, [SSH_IN_GUEST])
        for software in wanted:
            _install(guest, software, say)
            guest.run(f"rm -rf {software.place(guest)}")

    def before(guest: MacGuest) -> None:
        on_mac(host, f"{TART} set {guest.name} --display {DISPLAY} --no-display-refit")
        _let_in(guest)
        say("Switching System Integrity Protection off")
        _switch_protection_off(guest)

    _make(host, IMAGE, MACOS, fill, {"apps": [app.identity() for app in wanted]}, before)
    say(f"Image {IMAGE} is ready")


def make_product_image(
    host: str,
    image: str,
    product: Product,
    *,
    rebuild: bool = False,
    say: Callable[[str], None] = print,
) -> None:
    """Make ``image`` from IMAGE with the product on it; ValueError when it is there already, unless
    ``rebuild``."""
    if image in images(host) and not rebuild:
        raise ValueError(
            f"{mac_at(host).called} has an image {image} already; --rebuild makes it anew"
        )

    def fill(guest: MacGuest) -> None:
        _install(guest, product, say)

    made_of = {"apps": identity(host, IMAGE).get("apps"), "product": product.identity()}
    _make(host, image, IMAGE, fill, made_of)
    say(f"Image {image} is ready")


def _install(guest: MacGuest, software: Software, say: Callable[[str], None]) -> None:
    card, place = software.card, software.place(guest)
    say(f"Installing {card.name} {card.version}")
    guest.run(f"sudo mkdir -p {place} && sudo chown {USER} {place}")
    software.bring(guest)
    if software.run_script(guest, "install.sh", {}, log=sys.stdout.buffer, timeout=1800):
        raise GuestError(f"{software.folder / 'install.sh'} failed")
    if card.permissions:
        say(f"Giving it its permissions: {', '.join(card.permissions)}")
        _grant(guest, " ".join(SERVICES[name] for name in card.permissions), card.applications)


def _grant(guest: MacGuest, services: str, applications: Iterable[str]) -> None:
    script = Path(__file__).with_name("grant.sh").read_bytes()
    guest.run(f"bash -s -- {shlex.join([services, *applications])}", stdin=script)


def _delete_image(host: str, image: str) -> None:
    if image in images(host):
        MacGuest(image, host=host).delete()


def _make(
    host: str,
    image: str,
    source: str,
    fill: Callable[[MacGuest], None],
    made_of: dict,
    before: Callable[[MacGuest], None] | None = None,
    kind: type[MacGuest] = MacGuest,
) -> None:
    """Clone ``source``, start it for ``fill`` and switch it off. Only then does it get the name
    ``image`` and take the place of one that has it; nothing is left of it when anything fails."""
    unfinished = f"{image}.new"
    _delete_image(host, unfinished)  # of a setup that was killed
    guest = kind(unfinished, host=host)
    try:
        on_mac(host, f"{TART} clone {shlex.quote(source)} {unfinished}", timeout=300)
        if before is not None:
            before(guest)
        guest.start()
        fill(guest)
        found = made_of if kind is LinuxGuest else {**_on_macos(guest), **made_of}
        guest.run("sync")
        guest.shut_down()
        on_mac(host, f"cat >{_identity_file(unfinished)}", stdin=json.dumps(found).encode())
        _delete_image(host, image)
        on_mac(
            host,
            f"{TART} rename {unfinished} {shlex.quote(image)} && rm -f {FOLDER}/{unfinished}.log",
        )
    except BaseException:
        _delete_image(host, unfinished)
        raise


def _on_macos(guest: MacGuest) -> dict:
    versions = guest.run(VERSIONS).stdout.decode().splitlines()
    of_macos = guest.run(MACOS_APPLICATIONS).stdout.decode().splitlines()
    return {
        "macos": versions[0],
        "applications": dict(line.split("\t") for line in versions[1:]),
        "macos_applications": sorted(of_macos),
    }


def _let_in(guest: MacGuest) -> None:
    """Start the published image once and give it this computer's key."""
    address = guest.boot()
    listens = f"/usr/bin/nc -z -G 2 {address} 22 2>/dev/null"
    on_mac(guest.host, f"for i in $(seq 40); do {listens} && break; sleep 2; done", timeout=180)
    guest.let_in(address)
    guest.shut_down()


def _switch_protection_off(guest: MacGuest) -> None:
    """Type the commands in macOS Recovery, which has no other way in than its screen."""
    guest.boot(recovery=True)
    with guest.screen() as (port, password), tempfile.TemporaryDirectory() as folder:
        secret = ["-s", f"127.0.0.1::{port}", "-p", password]
        time.sleep(25)  # until the start screen is there
        words = PROTECTION_OFF.format(user=USER, password=PASSWORD).split()
        subprocess.run(
            [*VNCDO, *secret, *(word.replace("%", " ") for word in words)],
            check=True, timeout=180, cwd=folder,
        )  # fmt: skip
    guest.wait_until_off(60)
