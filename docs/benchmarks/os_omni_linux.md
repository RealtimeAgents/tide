# OS-Omni, the Linux track

[OS-Omni](https://github.com/OS-Copilot/OS-Omni) (NeurIPS 2026, [paper](https://arxiv.org/abs/2611.34232)) tests long
everyday work. Its Linux track has 48 tasks in ordinary desktop programs, 19 of them across two or three: count packets
in Wireshark and put the numbers on a slide, scale a photo in GIMP and place it in a report, enter two appointments in
Thunderbird. **It is not a real-time benchmark:** nothing on the screen moves by itself, and what counts is the state at
the end. tide adds how long the agent took. For the tasks in web applications see [the web track](os_omni.md).

```bash
uv run adapters/convert.py os_omni_linux --list
uv run adapters/convert.py os_omni_linux --output temp/os_omni_linux --task calc-freeze-header-range-hard
uv run adapters/os_omni_linux/image.py        # once: the computer that they are played on
uv run tide human --task temp/os_omni_linux/calc-freeze-header-range-hard
```

## The computer

The tasks need the authors' own Ubuntu, in a virtual machine: Linux with `/dev/kvm`, 4 GB of memory for each task that
runs, and [uv](https://docs.astral.sh/uv/). `image.py` makes it once:

1. It downloads the authors' machine (14 GB) and unpacks it (29 GB more). If you have it, as the archive or as the
   folder it unpacks to, name it in `OS_OMNI_IMAGE`; it is not changed. The web track takes the same one.
2. `qemu-img convert`, which the authors name for this, makes one disk for QEMU of the two VMware layers.
3. It starts that disk and adds an SSH server, tide's key and `xdotool`. This is [OSWorld's step](../../adapters/osworld/image.py),
   as the machine is OSWorld's Ubuntu with more applications.

The converted disk has 27 GB and stays in `.cache/machines`, with what is added. On the way it needs 75 GB, or 30 GB
when you have the unpacked folder. Beside the download and unpacking it took eight minutes. On a computer that has far
too much to do the machine may not find its disk in time, and then stands still until `image.py` gives up after a quarter
of an hour: run it again, it goes on from the converted disk.

## Which tasks

45 of the 48. The three in Delta Chat are left out: their set-up runs `deltachat_guest_seed.py`, which is neither in
the authors' repository nor in their image. Some names are older than the tasks: `notepadqq-…` and `vscode-…` are done
in Gedit, `spotube-…` in Rhythmbox.

## What is the same, and what is not

The machine, the words of the tasks, the set-up and the check are the authors' own. Their guest server runs on the
machine, and their controller asks it ([judge.py](../../adapters/os_omni_linux/judge.py)). The check runs once, after the agent has said that it is
done, or when its time is up. A check that breaks off gives no verdict, there as here.

| | OS-Omni | here |
| --- | --- | --- |
| Limit | 300 steps | 30 minutes: 25 seconds for each of the 67 steps that people took on average |
| The agent acts by | Python code that it writes | tide's mouse and keyboard |
| Documents that a set-up downloads (15 tasks) | the machine fetches them | they are in the task's folder |

The documents come along so that a task stays the same when a site changes. **The date** is today's. The machine has a
service that is to set its clock to May 1, 2026, and it fails at each start ("NTP not supported").

LibreOffice gets up to 90 tries to come up in the five tasks whose set-up asks for it, and not 6: the authors begin with
a machine on which it was used before, and here every machine has just started.

So a score can be set beside the paper's with care: say that it is of 45 tasks, with 30 minutes each.

## Good to know

- In five tasks (`calc-demographic…`, `calc-freeze…`, `impress-…`) the authors' set-up puts the expected document on the
  machine, where an agent can find it. Look at the film of one that is done very fast.
- Some tasks were written for snapshots that the published image no longer has. What their set-ups ask for, such as
  Thunderbird's folders, is on its disk.

## What was tried

An agent, Codex with GPT-6.3 Astra over MCP, played all 45 tasks once on the machine, and 44 passed. In
`calc-demographic-profile-pivots-hard` it added a column that the authors' table does not have.

With made-up answers in place of the machine, the authors' set-up and check were run for three more: nothing done fails,
half of the work fails (tried for one), and done right passes (tried for two).

```bash
uv run --with pytest pytest adapters/os_omni_linux
```

The code and the tasks are under the Apache License 2.0; for the image, see its page.
