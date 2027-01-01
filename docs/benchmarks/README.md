# Tasks of other benchmarks

An adapter turns the tasks of a known benchmark into [task folders](../write_a_task.md) of tide's. An agent
over MCP or HTTP, a finished product and a person can then play them, with tide's clock, film and records, and
with the benchmark's own scoring.

```bash
uv run adapters/convert.py dynacu_bench --output temp/dynacu_bench
uv run tide human --task temp/dynacu_bench/f-m4-flash-sale      # try one yourself
```

`--list` prints the names of a benchmark's tasks, and `--task NAME` converts one. `--all` and `--sound` add
those that are left out by default: its own page says which and why. The page also says what differs from the
original, and so whether scores can be compared.

Nothing of a benchmark is in this repository. `convert.py` downloads it from its authors, at a fixed version, to
`~/.cache/tide/adapters`.

Our own benchmark, [Realtime-Bench](../our_benchmarks/realtime_bench.md), needs none of this.

**An agent plays as it likes.** Tide gives it the screen, the mouse and the keyboard, and does not say how to
use them: it may send one action at a time or [a whole list](../evaluation.md#several-actions-in-one-turn), and
the next picture is there [a tenth of a second](../evaluation.md#pace-of-task-folders) after it. A product that
brings its own eyes and hands [runs on the machine itself](../direct.md).

## Which there are

| Benchmark | Tasks | What it tests | Try one |
| --- | --- | --- | --- |
| [Gym-Anything-RT](gym_anything_rt.md) | 198 | Small games that go on while the player thinks | `gym_anything_rt`, `ballast-lantern-d1` |
| [DynaCU-Bench](dynacu_bench.md) | 44 | Pages that change by themselves | `dynacu_bench`, `f-m4-flash-sale` |
| [GameDojo](gamedojo.md) | 216 | Boss fights with keyboard and mouse | `gamedojo`, `terraria-king-slime-easy` |
| [GameWorld](gameworld.md) | 129 | Browser games, judged by the game's own state | `gameworld`, `flappy-bird-1` |
| [QuickGameBench](quickgamebench.md) | 20 | Games of under a minute that people play well | `quickgamebench`, `clear-two` |
| [Skydive-Arena](skydive_arena.md) | 6 | Ladders of five levels, such as following a cup | `skydive_arena`, `skydive-cups` |
| [WebGames](webgames.md) | 24 | Challenges that need the right moment | `webgames`, `patience-easy` |
| [DuplexCUA-Bench](duplexcua_bench.md) | 367 | A user who speaks up while the agent works | See its page: it needs an account and Docker |
| [MiniWoB++](miniwob.md) | 127 | Small forms and buttons, against a countdown | `miniwob`, `button-delay` |
| [SkyBench](skybench.md) | 1 | Read a CV and save a job application | `skybench`, `job-application` |
| [OS-Omni](os_omni.md), web track | 45 | Long everyday work; nothing moves by itself | `os_omni`, see its page |
| [OS-Omni](os_omni_linux.md), Linux track | 45 | The same, in GIMP, Blender, LibreOffice, Thunderbird and others | In a virtual machine: see its page |
| [OS-Omni](os_omni_windows.md), Windows | 1 | One of its 48: a file in Notepad and three beside it | On tide's Windows: see its page |
| [OSWorld](osworld.md) | 310 | Everyday work on an Ubuntu desktop; nothing moves by itself | In a virtual machine: see its page |
| [OSWorld 2.1](osworld2.md) | 76 | Hours of work on the same desktop, in some tasks with changes while the agent works | In a virtual machine, behind a sign-in: see its page |
| [macOSWorld](macosworld.md) | 82 | Everyday work on a Mac: settings, notes, files | On a Mac: see its page |
| [MacArena](macarena.md) | 19 | The same, also in Automator and Contacts | On a Mac: see its page |
| [MacAgentBench](macagentbench.md) | 62 | The same, much of it within reach of a command line | On a Mac: see its page |

The number is of the tasks that are written by default. The last column has the two names for the lines above.
**Not every task was played here.** A `checked.txt` in an adapter's folder names those that scripts played, right and wrong.

## Played by a model

Codex with GPT-6.3 Astra over MCP, on 29 December 2026, each task once (QuickGameBench: three times). Where not all
were played, most were drawn by lot, and on a Mac they are the ones that its machine can play, which are the easier
ones. So these numbers show that the tasks work here, and are no leaderboard.

| Benchmark | Played | Result |
| --- | --- | --- |
| QuickGameBench | 20 of 20 | mean 0.116; its leaderboard has 0.105 for the same model on these games |
| DynaCU-Bench | 44 of 44 | 43 passed; with `--sound` 36 of 36 |
| GameDojo | 12 of 108 fights, drawn by lot, each easy and normal | easy: 8 won, 81 % of the boss's health taken; normal: none won, 26 % |
| Gym-Anything-RT | 21 of 99 games, each at difficulty 1 and 5 | 12 and 2 passed; the paper has 8 to 9 % for GPT-6 Astra at 5 |
| GameWorld | 22 of 129 | 18 passed |
| Skydive-Arena | 6 of 6 | mean 560 of 1000; with `--sound` 472 on 7 |
| WebGames | 24 of 24 | 23 passed |
| MiniWoB++ | 127 of 127 | 115 passed |
| DuplexCUA-Bench | 12 of 367 | 12 passed |
| OS-Omni, web and Linux | 90 of 90 | 88 passed |
| OSWorld | 85 of 310 | 75 passed, mean 0.894 |
| macOSWorld | 82 of 82 | 81 passed |
| MacArena | 19 of 19 | 17 passed |
| MacAgentBench | 59 of 62 | 58 passed |

## Add one

Make a folder in [`adapters/`](../../adapters) with an `adapter.py` that has `SOURCES`, where the original comes from, and `tasks()`, which
yields a `TaskFolder` for each task. [`kit.py`](../../adapters/kit.py) has both, and
[`dynacu_bench/adapter.py`](../../adapters/dynacu_bench/adapter.py) is a short example. `convert.py` fetches, writes, and has tide
load every folder.

- **Use the original's own scoring,** its code and its words. Do not write either anew from memory.
- **Let the world wait** until the user has spoken, and never after that. [`held_page.py`](../../adapters/held_page.py) does it for
  a page that begins by itself.
- **Check some tasks** with [scripted plays](../write_a_task.md#scripted-plays): nothing done must fail, the right
  play must pass, a likely wrong one must fail.
- **Write a page** here, named like the folder: what is tested, what is left out, what differs, how to run it, whom to cite.
