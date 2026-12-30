# Set up your computer

## What you need

| | Mac | Linux | Windows |
| --- | --- | --- | --- |
| Computer | A Mac with Apple silicon | A Linux computer | A Linux computer with an x86-64 processor and KVM (`/dev/kvm`) |
| Software | [uv](https://docs.astral.sh/uv/) | uv, [Apptainer](https://apptainer.org/) with fakeroot | uv, Apptainer with fakeroot |
| Agents run in | A macOS virtual machine | An Apptainer sandbox | A Windows 11 virtual machine |
| Download | 24 GB | 0.7 GB | 7 GB |
| Disk space | 60 GB | 1 GB | 30 GB |
| Option | `--env mac` | `--env linux` | `--env windows` |

The download happens once. Tasks made for one system run only there.

## Install

```bash
git clone https://github.com/RealtimeAgents/tide.git
cd tide
uv run tide setup                     # lists what this computer can install
uv run tide setup --env mac           # or linux, or windows
```

To install an agent in the same step, name it: `uv run tide setup --env mac --agent freefall`.

## Check the installation

Run the example task with an agent that only moves the pointer. It needs no model and no key:

```bash
uv run tide run --task examples/tasks/tea --agent examples/turn_agent.yaml
uv run tide view jobs                 # prints the address of the replay
```

A reward of 0 without an error means that Tide works: moving the pointer does not solve the task.

## Connect a model

Agents use the accounts in `accounts.yaml`. The file holds no keys, and Git ignores it:

```bash
cp accounts.example.yaml accounts.yaml
```

| Account | What it uses |
| --- | --- |
| `codex` | A ChatGPT plan, through the Codex CLI you are signed in to |
| `openrouter` | An [OpenRouter](https://openrouter.ai/) key, in `OPENROUTER_API_KEY` |
| `openai` | [A model on your own server](direct.md#a-model-on-your-own-server), such as vLLM or Ollama |

To test a model by itself, name it, and [Lighten](https://github.com/RealtimeAgents/lighten) runs with it:

```bash
uv run tide run --model openai/gpt-6.1-terra --task examples/tasks/tea
```

## Use a Mac from Linux

`--env mac:HOST` runs agents on a Mac that this computer reaches over SSH without a password. See [Test finished products](direct.md#run-a-task).

## The tasks of Realtime-Bench

Realtime-Bench installs the version of Tide it needs. On Linux it takes an x86-64 processor and 2 GB of disk space:

```bash
git clone https://github.com/RealtimeAgents/Realtime-Bench.git
cd Realtime-Bench
uv sync
uv run tide setup --env linux         # or mac
uv run tide list                      # the tasks, and who can play them
uv run tide run --bench realtime-bench --task nibbles_level1_eat3 \
  --agent examples/waiting_agent
```

### Use a checkout of Tide

To run these tasks on your own copy of Tide, put both folders side by side and run this in Realtime-Bench:

```bash
uv pip install -e ../tide
export UV_NO_SYNC=1                   # in every shell, or uv restores the pinned version
```

Run `uv pip install` again after each `uv sync`.

## Folders

| `tide/` | |
| --- | --- |
| `protocol/` | Messages between an agent and Tide |
| `interface/` | The HTTP and MCP server for agents, and the page for human play |
| `evaluation/` | Runs episodes, keeps time, and writes the results |
| `evaluation/harbor/` | The `tide` command, jobs, and the viewer, built on Harbor |
| `sandbox/` | The Linux desktop: image, screenshots, mouse, keyboard, and clock |
| `tasks/` | Loads tasks from a folder or an installed package |
| `desktops/` | The desktops a task can start with |
| `plays/` | Checks a task with scripted plays |
| `direct/` | Tests finished products on macOS, Windows, and Linux |
| `entity/` | Shared types and settings |
