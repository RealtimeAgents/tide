# OS-Omni, the web track

[OS-Omni](https://github.com/OS-Copilot/OS-Omni) (NeurIPS 2026, [paper](https://arxiv.org/abs/2611.34232)) tests
long everyday work: pay bills in a bank, tidy a mailbox, build a spreadsheet. The web track has 48 tasks in 18
applications that its authors wrote for it. **It is not a real-time benchmark:** nothing on the screen moves by
itself, and what counts is the state at the end. tide adds how long the agent took.

```bash
uv run adapters/convert.py os_omni --list
uv run adapters/convert.py os_omni --task openbank-ace-mira-dana-paperless-alerts-1787715900920-100250 \
  --output temp/os_omni
uv run tide run --bench os_omni --agent examples/turn_agent.yaml
```

## The first time takes a while

The applications are in no repository, but only in the image of the Linux machine that the authors publish. The
adapter downloads it from them (14 GB), takes the applications out and removes the rest. It needs `curl`, `tar`
and `zstd`, 45 GB of free disk for that time, and about ten minutes beside the download. About 1 GB stays in
`~/.cache/tide/adapters`. No virtual machine is started, and no root is needed. The disk is read by
[dissect](https://github.com/fox-it/dissect), which uv fetches for that step alone.

If you have the image, name it, as the archive or as the folder it unpacks to; it is not changed:

```bash
export OS_OMNI_IMAGE=~/Downloads/os-omni-linux-ubuntu-x86-vm-20260831-v3.tar.zst
```

Each task's folder holds its application, 14 MB to 460 MB; all of them take about 4 GB.

## Which tasks

45 of the 48. Three are left out, as their check reads the log that the authors' own runner writes of the agent's
steps: `opennavigation_route_review_2_1`, `openslide_qa70_review_199367` and
`opentwitter_community_handoff_snap1`.

The Linux track, in ordinary desktop programs, is [an adapter of its own](os_omni_linux.md): it needs the
authors' whole machine. Of Windows [one task](os_omni_windows.md) is taken. The others are not: macOS (48 tasks), Android, iOS and the ones
across two devices.

The tasks of OpenDriver, OpenNavigation, OpenPhotoEdit and OpenShop start a server at a fixed port (4320, 4321,
8765, 4310). Play only one of each application at a time.

## What is the same, and what is not

The words of the tasks, the set-up and the check are the authors' own code, run as it is. The check runs once,
after the agent has said that it is done, and closes the browser first, as theirs does.

| | OS-Omni | here |
| --- | --- | --- |
| Machine | Ubuntu in VMware or QEMU | tide's Linux sandbox, with another desktop and a newer Chrome |
| At the start | the desktop, or the application's window | always the application's page, in a Chrome that fills the screen |
| Limit | 300 steps | 30 minutes: 25 seconds for each of the 67 steps that people took on average |
| Date of the machine | today: the service that is to set it to May 1, 2026 fails | today. The applications have a fixed "today" of their own where a task depends on it, but OpenFinance, whose check takes any month |
| Screen | 1920x1080, some tasks 1360x768 | 1920x1080 |

So a score can be set beside the paper's with care: the tasks and their scoring are equal, the desktop and the
limit are not.

The state at the start is the one in the published image. The authors tell of snapshots that it no longer has;
their set-ups check that what a task needs is there.

## Good to know

- **OpenNavigation** takes the pictures of its map from openstreetmap.org. Its places and routes are its own.
- **OpenBank** shows `Â·` in many lines. That is so in the authors' file.
- **OpenNote** has a task that begins with two notes saved (`opennote-bakery-resume-route-photo2`). The authors save
  them in a second Chrome before they open the page; here their script does it in the open page.
- **OpenDriver** opens in Chrome here; the authors open it in a window of its own, from the same server.

## What was tried

`openbank-ace-mira-dana…` was played to its end with real clicks: it passes when all is done, and fails when one
transfer is missing or nothing was done. OpenNavigation, OpenShop, OpenDriver and OpenNote were opened on the
desktop and left alone, and fail then. For all 45 tasks the authors' set-up and check were run without a
desktop: none passes when nothing is done. An agent, Codex with GPT-6.3
Astra over MCP, played all 45 once: 44 passed.

The code and the tasks are under the Apache License 2.0; for the applications in the image, see its page.
