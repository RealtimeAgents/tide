# MacAgentBench

[MacAgentBench](https://arxiv.org/abs/2606.22557) asks an agent to work with the applications of a Mac, some tasks with
two of them: look a date up in Calendar, then write a note about it. Nothing on the screen changes by itself, so it does
not test reactions. Its 676 files are 169 tasks in four wordings each, with other names and numbers.

```bash
uv run adapters/convert.py macagentbench --output temp/macagentbench           # --all for all four wordings
uv run tide run --env mac:my-mac --agent AGENT --bench macagentbench
```

`AGENT` is a [finished product](../direct.md) or [an agent that you connect](../evaluation.md#on-a-mac). Both need a Mac. The first line downloads the original
(10 MB) at a fixed commit, and the programs its checks use (a few MB).

## Which tasks

62 of the 169 tasks, one wording of each. With `--all` it is all 245 files of theirs.

| Left out, files | Why |
| --- | --- |
| 210 | A program of the command line that tide's machine has not got, such as tmux, ffmpeg or conda |
| 124 | Keynote, Numbers, Pages, Obsidian or Visual Studio Code |
| 32 | The Clock: [others found](https://arxiv.org/abs/2608.02352) that right answers to 12 of them get 0; the rest use the same checks |
| 33 | They need files or data that exist only in the authors' disk image, or ask for its versions |
| 16 | The weather: compared with the forecast of one service, which the task does not name |
| 16 | A check that a new Safari cannot pass or half passes from the start, that looks for something the task does not say, or that takes any picture |

[adapter.py](../../adapters/macagentbench/adapter.py) has the rules and the reason for each.

**Most need no screen.** A note, a reminder, an appointment or a file can also be made by one line of AppleScript or of the
shell, so a product that uses commands can do them without looking.

## What is the same, and what is not

- **The check is the original's code**, copied into each task: `evaluate_task` with its checkpoints, once, when the agent
  says that it is done. The weighted sum of the checkpoints is the trial's `progress`, and each is in its `results`; full
  marks are Pass@1, as in the paper.
- **A command that sets the task up and fails** breaks the episode, which then counts for nobody. The original goes on, and
  a list to be deleted that was never made would be done from the start.
- **An application that does not answer** is no mark. Some checks of the original take that for "it is gone".
- **memo, macnotesapp and remindctl**, with which the original reads Notes and Reminders, come with the task. The agent is
  not told of them; the original's agent could use them. Their versions are our choice
  ([tools.py](../../adapters/macagentbench/tools.py)): which ones the authors had is not written down.
- **"Next week"** cannot be passed in the last week of a year, as the original adds 1 to the number of the week. The 12
  files that ask for it are then not judged.
- **Time instead of steps.** The original stops after 50 steps. Here a task has 600 seconds; that number is a guess.

The paper's agents worked on another machine and had all 676 files, so do not compare with its results.

## Tried

In tide's virtual machine, by scripts and not by an agent, the task in [checked.txt](../../adapters/macagentbench/checked.txt): nothing done gives 0, two
of three events 0.75, all of them 1.

By an agent, Codex with GPT-6.3 Astra over MCP, once each: of 59 tasks 58 passed. The three others, on
Reminders (`reminders-1-1`, `reminders-multi-2-1`, `reminders-multi-3-1`) cannot be judged in the last week of a year,
as the original's check then finds no next week. The converter and the grade are also tested with made-up answers (`adapters/test_mac.py`).

## Citation

Yikun Fu, Bowen Fu, Zhenyu Wu and others: *MacAgentBench: Benchmarking AI Agents on Real-World macOS Desktop*, EMNLP 2026,
arXiv 2606.22557. Its repository states the MIT licence.
