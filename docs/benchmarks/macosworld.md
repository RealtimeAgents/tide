# macOSWorld

[macOSWorld](https://arxiv.org/abs/2506.04135) asks an agent to do ordinary things on a Mac: change a setting, write a
note, add a contact, find a place in Maps. A task is one sentence. Nothing on the screen changes by itself, so it does
not test reactions.

```bash
uv run adapters/convert.py macosworld --output temp/macosworld
uv run tide run --env mac:my-mac --agent AGENT --bench macosworld
```

`AGENT` is a [finished product](../direct.md) or [an agent that you connect](../evaluation.md#on-a-mac). Both need a Mac. The first line downloads the original
(32 MB) at a fixed commit.

## Which tasks

82 of its 202. Its 29 safety tasks are not looked at.

| Left out | Why |
| --- | --- |
| 55 | Keynote, Numbers, Pages, Xcode or iMovie, which tide's machine has not got |
| 37 | Files, a reminder, a contact or a contact group that exist only in the authors' disk image |
| 3 | Widgets: Notification Center is switched off on tide's machines |
| 16 | They do not go with macOS 26 or a virtual machine: Launchpad is gone, the Dock and the names of two settings are others, the screen's resolution is not told; logging in would end the session; Chrome is in the Dock beside Safari; and seven were done rightly there and the check, which knows the older windows and files, said no |
| 9 | The original's check is wrong: a right result gets no full marks |

`LEFT_OUT` in [adapter.py](../../adapters/macosworld/adapter.py) names each of the last ones with its fault. Two of them,
`05eb3ac3` and `0a1b981d`, were [reported by others](https://github.com/showlab/macosworld/issues/3).

## What is the same, and what is not

- **The check is the original's**: its shell and AppleScript lines, judged by its `evaluator.py`, once, when the agent
  says that it is done, after the same delay. It gives some tasks partial marks, in tide the trial's `progress`; the
  paper counts full marks alone, in tide Pass@1.
- **No answer is no mark.** Some checks of the original print "True" when an application does not answer. Here an
  AppleScript that fails or takes over 30 seconds counts as "not done".
- **The system is macOS 26 in English at 1920x1080**, the original's macOS 15 at 1024x768. The sentences are there in the
  original's five languages, but for the five `advanced-` tasks, which are in English alone. English is the default;
  for another, such as `--language zh`, name the tasks with `--task`, as a run stops at one that lacks it. The system
  stays English. A setting that macOS 26 stores under another name fails a right answer. That can be true of any task
  that has not been [tried](#tried).
- **The Dock** is macOS's own; the original's is only in its disk image.
- **Time instead of steps.** The original stops after 15 steps. Here a task has 300 seconds, 20 for each step; that number
  is a guess.

So do not compare results with the paper's. Compare products with each other on the same tasks.

## Tried

In tide's virtual machine, by scripts and not by an agent:

- the two tasks in [checked.txt](../../adapters/macosworld/checked.txt): nothing done and a wrong result are not counted, the right one is. In
  `sys-and-interface-23c1acf7` that was done by real clicks in System Settings;
- 57 others: with nothing done they are not counted.

By an agent, Codex with GPT-6.3 Astra over MCP, once each: of 82 tasks 81 passed. Eight
whose check refuses a right result on macOS 26 were found on the way, and are left out. The converter and the grade are also tested with
made-up answers (`adapters/test_mac.py`).

## Citation

Pei Yang, Hai Ci, Mike Zheng Shou: *macOSWorld: A Multilingual Interactive Benchmark for GUI Agents*, NeurIPS 2025,
arXiv 2506.04135. Its repository states CC BY-NC 4.0.
