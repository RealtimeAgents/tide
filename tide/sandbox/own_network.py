"""A network of its own for a sandbox on this computer (Container.start with ``own_network``): it reaches
the internet, but neither this computer nor the private networks that this computer is in. It needs no root.

Apptainer starts the sandbox with an empty network. A process beside it (_main) gives that network a way
out, slirp4netns, which rootless containers use for this, and refuses the addresses that are not the
internet's. It also leads single ports of 127.0.0.1 through, each to the same port on the other side:
those tide itself needs in the sandbox, and those tide lends it, such as the server of its task's page.
The process ends with the sandbox, also when tide is gone.
"""

from __future__ import annotations

import asyncio
import hashlib
import os
import platform
import re
import socket
import struct
import subprocess
import sys
import tempfile
from collections.abc import Iterable, Sequence
from contextlib import suppress
from ipaddress import IPv4Network
from pathlib import Path

import requests

from tide.sandbox.apptainer import image_folder

SLIRP = "https://github.com/rootless-containers/slirp4netns/releases/download/v1.3.8/slirp4netns-"
SLIRP_SHA256 = {
    "x86_64": "ceb1be636223078d3f7bac59ac65dc316b4d8b04291ba2781553c52b8199309a",
    "aarch64": "10e7e8e39dd0a88b6d867b3167a98b5fb84209ba5262ad4e33ba49a389ae8d05",
}
# Private, shared by a provider's customers (Tailscale's too) and link-local, where clouds tell a machine
# its secrets. slirp4netns has its own few addresses in the first, and those stay.
NOT_THE_INTERNET = (
    "10.0.0.0/8",
    "172.16.0.0/12",
    "192.168.0.0/16",
    "100.64.0.0/10",
    "169.254.0.0/16",
    "224.0.0.0/4",  # to all that listen, by which devices at home are found
)


def slirp4netns() -> Path:
    """The program, fetched the first time. RuntimeError when that fails."""
    machine = platform.machine()
    if machine not in SLIRP_SHA256:
        raise RuntimeError(f"There is no slirp4netns for {machine}")
    program = image_folder() / f"slirp4netns-{SLIRP_SHA256[machine][:12]}"
    if program.is_file():
        return program
    try:
        fetched = requests.get(SLIRP + machine, timeout=60)
        fetched.raise_for_status()
    except requests.RequestException as error:
        raise RuntimeError(f"slirp4netns could not be fetched: {error}") from None
    if hashlib.sha256(fetched.content).hexdigest() != SLIRP_SHA256[machine]:
        raise RuntimeError(f"{SLIRP}{machine} is not the file it was")
    program.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=program.parent, delete=False) as file:
        file.write(fetched.content)
    os.chmod(file.name, 0o755)
    os.replace(file.name, program)
    return program


class OwnNetwork:
    # What `apptainer instance start` is given for it. In a user namespace the network belongs to this user
    # also where Apptainer is installed with root's rights. 10.0.2.3 is slirp4netns, which asks for names
    # whom this computer asks.
    OPTIONS = ("--userns", "--net", "--network", "none", "--dns", "10.0.2.3")

    def __init__(self, pid: int, ports: Iterable[int]):
        """For the container whose first process is ``pid``. ``ports`` of 127.0.0.1 in it are reached at the
        same ports here. RuntimeError when it cannot be had."""
        # A file for what it complains of: nobody would read a pipe, and a full one would hold it up.
        self._complaints = tempfile.TemporaryFile("w+", errors="replace")  # noqa: SIM115
        self._process = subprocess.Popen(
            [sys.executable, "-m", __name__, slirp4netns(), str(pid), *map(str, ports)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self._complaints, text=True,
            start_new_session=True,  # a Ctrl-C is for tide, which still needs it to stop the sandbox
        )  # fmt: skip
        self._expect("ready")

    def lend(self, port: int) -> None:
        """Have ``port`` of 127.0.0.1 in the sandbox lead to the same port here."""
        with suppress(BrokenPipeError):
            print(port, file=self._process.stdin, flush=True)
        self._expect(f"lent {port}")

    def poll(self) -> int | None:
        """None as long as it stands, as of a process."""
        return self._process.poll()

    def wait(self) -> None:
        """Until it has ended, as it does by itself once its container has."""
        try:
            self._process.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            self._process.kill()
            self._process.communicate()

    def _expect(self, answer: str) -> None:
        said = self._process.stdout.readline()
        if said.strip() != answer:
            self._process.kill()
            said += self._process.communicate()[0]
            self._complaints.seek(0)
            said += self._complaints.read()
            raise RuntimeError(f"The sandbox has no network of its own: {said.strip()[-2000:]}")


# ---- the process beside the sandbox --------------------------------------------------------------------
# It is two, as one that has entered a network cannot leave it: one half here and one in the sandbox's
# network. A socket stays in the network it was made in, whichever process has it. So the half on the side
# somebody calls from makes the listening socket, and the other takes the calls and leads them on.


def _main(slirp: str, pid: str, *ports: str) -> None:
    for_the_inside = [_listen(int(port)) for port in ports]
    refused = [IPv4Network(one) for one in (*NOT_THE_INTERNET, *_own_addresses())]
    here, there = socket.socketpair(type=socket.SOCK_SEQPACKET)
    if os.fork() == 0:
        here.close()
        for kind in ("user", "net"):
            os.setns(os.open(f"/proc/{pid}/ns/{kind}", os.O_RDONLY))
        _refuse(refused)
        there.send(b"refused")
        asyncio.run(_inside(there, for_the_inside))
        return
    there.close()
    for listening in for_the_inside:
        listening.close()
    if here.recv(64) != b"refused":
        sys.exit(1)  # the other half has said why
    until, held = os.pipe()  # slirp4netns ends when nobody holds this any more
    way_out = _lead_out(slirp, pid, until)
    print("ready", flush=True)
    asyncio.run(_outside(here, way_out, pid))
    os.close(held)


def _lead_out(slirp: str, pid: str, until: int) -> subprocess.Popen:
    ready, says_ready = os.pipe()
    way_out = subprocess.Popen(
        [slirp, "--configure", "--mtu=65520", "--disable-host-loopback", f"--ready-fd={says_ready}",
         f"--exit-fd={until}", f"--userns-path=/proc/{pid}/ns/user", pid, "tap0"],
        stdin=subprocess.DEVNULL, stdout=sys.stderr, stderr=sys.stderr,
        pass_fds=(says_ready, until),
    )  # fmt: skip
    os.close(says_ready)
    if not os.read(ready, 1):
        way_out.wait()  # it has said why
        sys.exit(1)
    return way_out


async def _inside(outside: socket.socket, listening: Sequence[socket.socket]) -> None:
    outside.setblocking(False)
    for one in listening:
        await _lead(one)
    # Nothing comes when the other half is gone.
    while asked := await asyncio.get_running_loop().sock_recv(outside, 64):
        try:
            with _listen(int(asked)) as lent:
                socket.send_fds(outside, [b"lent"], [lent.fileno()])
        except OSError as error:
            outside.send(str(error).encode())


async def _outside(inside: socket.socket, way_out: subprocess.Popen, pid: str) -> None:
    asked = asyncio.StreamReader()
    await asyncio.get_running_loop().connect_read_pipe(
        lambda: asyncio.StreamReaderProtocol(asked), sys.stdin
    )
    lending = asyncio.create_task(_lend(asked, inside))
    while Path(f"/proc/{pid}").exists() and way_out.poll() is None:
        await asyncio.sleep(0.1)
    lending.cancel()


async def _lend(asked: asyncio.StreamReader, inside: socket.socket) -> None:
    while port := (await asked.readline()).strip():
        inside.send(port)
        said, lent, *_ = socket.recv_fds(inside, 4096, 1)
        if lent:
            await _lead(socket.socket(fileno=lent[0]))
        print(f"{said.decode()} {port.decode()}", flush=True)


def _listen(port: int) -> socket.socket:
    return socket.create_server(("127.0.0.1", port))


async def _lead(listening: socket.socket) -> None:
    """Lead whoever calls at ``listening``, a socket of the other side, to its port on this one."""
    port = listening.getsockname()[1]
    # Those under way: asyncio itself holds on to none whose caller has nothing more to say.
    calls: set[asyncio.Task] = set()

    async def call(its_words: asyncio.StreamReader, caller: asyncio.StreamWriter) -> None:
        calls.add(this := asyncio.current_task())
        this.add_done_callback(calls.discard)
        try:
            answers, called = await asyncio.open_connection("127.0.0.1", port)
        except OSError:
            caller.close()
            return
        await asyncio.gather(_pass_on(its_words, called), _pass_on(answers, caller))
        caller.close()
        called.close()

    await asyncio.start_server(call, sock=listening)


async def _pass_on(words: asyncio.StreamReader, to: asyncio.StreamWriter) -> None:
    with suppress(OSError):
        while some := await words.read(1 << 16):
            to.write(some)
            await to.drain()
    with suppress(OSError):
        to.write_eof()


def _own_addresses() -> list[str]:
    """This computer's, one of which may be public."""
    known = Path("/proc/net/fib_trie").read_text()
    return re.findall(r"\|-- ([0-9.]+)\n +/32 host LOCAL", known)


def _refuse(networks: Iterable[IPv4Network]) -> None:
    """Make ``networks`` unreachable in the network this process is in, as `ip route add unreachable` does:
    a program that was started here would not have the right to."""
    # linux/rtnetlink.h: an RTM_NEWROUTE that is created or replaced, and acknowledged
    new_route, how = 24, 0x1 | 0x4 | 0x100 | 0x400
    main_table, static, everywhere, unreachable, destination = 254, 4, 0, 7, 1
    with socket.socket(socket.AF_NETLINK, socket.SOCK_RAW, socket.NETLINK_ROUTE) as kernel:
        for network in networks:
            route = struct.pack(
                "=8BIHH4s", socket.AF_INET, network.prefixlen, 0, 0, main_table, static, everywhere,
                unreachable, 0, 8, destination, network.network_address.packed,
            )  # fmt: skip
            kernel.send(struct.pack("=IHHII", 16 + len(route), new_route, how, 0, 0) + route)
            if error := struct.unpack_from("=i", kernel.recv(4096), 16)[0]:
                raise OSError(-error, f"{network} is not refused: {os.strerror(-error)}")


if __name__ == "__main__":
    _main(*sys.argv[1:])
