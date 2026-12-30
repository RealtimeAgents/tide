# OSWorld

[OSWorld](https://arxiv.org/abs/2404.07972) is the best known test of computer use: ordinary jobs on an Ubuntu desktop,
in Chrome, LibreOffice, GIMP, VLC, VS Code, Thunderbird and across them. A task is one sentence, and what counts is the
result: a file, a setting, a page that is open. Nothing on the screen changes by itself, so it does not test reactions.

This is the first OSWorld, at the newest state of its repository. Its authors have made a second one with other tasks,
[OSWorld 2.1](osworld2.md).

## Start

You need Linux with `/dev/kvm`, [uv and Apptainer](../get_started.md#what-you-need), 40 GB of disk, and 4 GB of memory
for each task that runs at a time. In tide's folder:

```bash
uv run adapters/osworld/image.py                          # once: the computer the tasks are played on
uv run adapters/convert.py osworld --output temp/osworld --task vs-code-9d425400
uv run tide human --task temp/osworld/vs-code-9d425400    # play it yourself
uv run tide run --bench osworld --agent AGENT
```

The first line downloads the authors' own Ubuntu (12 GB) and starts it once, to give tide a way in: an SSH server and
`xdotool`. What is added lies in a second disk on top; the authors' stays as it is. Both are in `.cache/machines`,
`osworld-original.qcow2` (24 GB) and `osworld.qcow2`.

Without `--task` the second line converts all the tasks. That downloads 1 GB, the documents they begin with, and writes
1.8 GB.

## Which tasks

310 of the 368 in the original's `test_all.json`. Left out are

- **49 that visit real sites**, such as an airline's, which turn many computers away. The original goes there through a
  paid proxy. A task then fails for reasons that are not the agent's, and stops working when a site changes.
  `convert.py --all` writes them too, with `live_site = true` in `task.toml`: report their scores apart.
- **8 that need a Google account.**
- **`02ce9a50`**, whose check reads text in a picture with a package that brings PyTorch.

Among the 310 some still open a real site, one that lets everybody in. And 26 **cannot be done**, such as "switch on the
Bluetooth" where there is none: the agent must say so, by the action `fail`. `can_be_done = false` marks them.

## What is the same, and what is not

- **The desktop, the sentences and the check are the original's.** Its own code makes the desktop and judges it
  ([judge.py](../../adapters/osworld/judge.py) runs it, in an environment that uv makes for it), at one fixed commit. A check that breaks off
  gives no score, there as here, and the trial counts for nobody.
- **It is judged once**, 20 seconds after the agent has said `done` or `fail`, or its time is up. In 142 tasks the
  original first presses the keys that save or export the document, so an agent need not save there. A partial mark, from
  0 to 1, is the trial's reward.
- **Time instead of steps.** The original stops an agent after 15 steps, or as many as one chooses. Here a task has 900
  seconds, as in Harbor's version of these tasks. People needed 112 seconds for the median task and passed 72 % of them.
- **The clock runs while the model thinks.** The original waits for it. That matters little here, as nothing changes.
- **The agent** sees the same desktop of 1920x1080 pixels, scaled to 1280x720 over MCP, but for the mouse pointer,
  which the original's pictures show, and acts by tide's actions, not by Python code that it writes. The sentence tells it the password, as the original's prompts do.
  The original switches the repeating of held keys off; here a key repeats that is held for half a second.

So results are close to those on OSWorld's own leaderboard, but not the same measure: say that they are of 310 tasks,
with 900 seconds each. The paper's numbers are of an older version of the tasks.

## Tried

An agent, Codex with GPT-6.3 Astra over MCP, played 85 tasks once on the machine: 75 got full marks, and the mean score,
by which the original counts, was 0.894. Four of the ten others cannot be done, and the agent did something instead of
saying so. `os-5812b315` failed, as the user it made could not sign in, which the check does; done by a script as the
sentence asks, it passes on the same machine. The other tasks have not been played.

**On a busy computer** the machine takes a minute or two to start, and a picture of its screen now and then 20 to 40
seconds.

All were converted: every task loads, and all its steps and checks are there in the original's code. The grade is tested
with made-up results of five tasks, against a stand-in for the computer: nothing done, done right, done wrong, given
up.

```bash
uv run --with pytest pytest adapters/osworld
```

## Citation

Tianbao Xie et al.: *OSWorld: Benchmarking Multimodal Agents for Open-Ended Tasks in Real Computer Environments*, NeurIPS
2024, arXiv 2404.07972. Its code is under the Apache License 2.0.
