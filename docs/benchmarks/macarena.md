# MacArena

[MacArena](https://arxiv.org/abs/2606.06560) asks an agent to do ordinary things on a Mac, in one or more sentences: edit
a contact, move notes into a folder, build a workflow in Automator. Nothing on the screen changes by itself, so it does
not test reactions. 372 of its 421 tasks come from OSWorld and macOSWorld; this adapter takes from the 49 of its own.

```bash
uv run adapters/convert.py macarena --output temp/macarena
uv run tide run --env mac:my-mac --agent AGENT --bench macarena
```

`AGENT` is a [finished product](../direct.md) or [an agent that you connect](../evaluation.md#on-a-mac). Both need a Mac. The first line downloads the original
(135 MB) at a fixed commit. Two tasks fetch a picture from the internet when they start.

## Which tasks

19 of the 49.

| Left out | Why |
| --- | --- |
| 16 | An application that tide's machine has not got, such as Xcode, Obsidian or Numbers |
| 10 | Scored wrongly, [as others found](https://github.com/MacPaw/MacArena/issues/3): nothing done passes, or a right result fails |
| 2 | The check needs the Python package PIL, or pdftotext, on the machine |
| 1 | The check looks for file names that the task does not tell |
| 1 | It asks for the wallpaper Ventura, which macOS 26 has not got |

`LEFT_OUT` in [adapter.py](../../adapters/macarena/adapter.py) names each of the last four rows with its fault.

One that is kept can fail a right answer: `system-and-interface-2c38b942` compares the number of lines in a list with
the number of files in a folder and its subfolder, and the Finder may have put a hidden file there.

## What is the same, and what is not

- **The check is the original's**: its lines, judged by the method of its `desktop_env.py`, once, when the agent says that
  it is done, after the same delay. A task is done or not; there are no partial marks.
- **An AppleScript that fails** or takes over 30 seconds counts as "not done".
- **The machine** is tide's macOS 26 with its own applications, not the authors' disk image.
- **Time instead of steps.** The original stops after 15 steps. Here a task has 300 seconds, 20 for each step; that number
  is a guess.

With 19 of 49 tasks on another machine the results cannot be compared with the paper's.

## Tried

In tide's virtual machine, by scripts and not by an agent, the two tasks in [checked.txt](../../adapters/macarena/checked.txt): nothing done and
half of it are not counted, the right result is. By an agent, Codex with GPT-6.3 Astra over MCP, once each: of 19 tasks
17 passed. The converter and the
grade are also tested with made-up answers (`adapters/test_mac.py`).

## Citation

Victor Muryn, Maksym Shamrai, Sofiia Mazepa, Yehor Khodysko: *MacArena: Benchmarking Computer Use Agents on an Online macOS
Environment*, 2026, arXiv 2606.06560. Its repository states several licences, one for each part.
