# OSWorld 2.1

[OSWorld 2.0](https://arxiv.org/abs/2606.29537) is the successor of [OSWorld](osworld.md), with new tasks, a new machine and
new checks; 2.1 is the release its authors recommend. A task is a long piece of work on an Ubuntu desktop, such as
purchase orders by the rules that a manager posted in a chat, with a median of 1.6 hours for a person. In some of them
things happen while the agent works: comments come in for forty minutes, or somebody changes the requirements.

## Start

You need Linux with `/dev/kvm`, [uv and Apptainer](../get_started.md#what-you-need), 40 GB of disk, and 4 GB of memory for
each task that runs at a time. The 40 tasks with websites also need Docker.

**The tasks are behind a sign-in**, so that no agent finds their answers. Agree to the terms of
[the tasks](https://huggingface.co/datasets/xlangai/osworld_v2_tasks) and of
[their files](https://huggingface.co/datasets/xlangai/osworld_v2_assets_gated) at Hugging Face, where access is given at
once, and sign in on this computer with a token that can read. Put neither the tasks nor what they are converted to into a
public place.

```bash
uvx --from huggingface_hub hf auth login
uv run adapters/osworld2/image.py                          # once: the computer the tasks are played on
uv run adapters/osworld2/websites.py                       # once: the websites, until --stop
uv run adapters/convert.py osworld2 --output temp/osworld2 --task task-018
uv run tide run --task temp/osworld2/task-018 --agent AGENT
```

- **The computer** is the authors' own Ubuntu (15 GB), with a way in for tide in a second disk on top, as
  [the first one's](osworld.md#start). Its disk is 100 GB large, which is what the largest task asks for, and takes only
  what is written on it.
- **The websites** are 24 that stand for a mail service, a chat, a shop and so on. They run in Docker, answer at
  `http://mailhub.localhost:8480` and so on, and only on this computer; the tasks' machine reaches them at the same
  address. One set serves every episode. To build them takes a while; name those you need, such as `websites.py
  mailhub_web`. A task's `task.toml` has its own under `websites`.
- **A GitLab** for `026` and `041` starts with `websites.py --gitlab`, at `http://gitlab.localhost:8480`. It takes some
  minutes and 4 GB of memory.
- **The conversion** without `--task` downloads 5 GB, the files that the tasks begin with.

## Which tasks

All 108, of which 76 are written without `--all`. What `--all` adds is marked in `task.toml`; report it apart:

- **20 whose check asks a language model** (`judged_by_a_model`), which costs money. Choose it as the original does,
  with `OSWORLD_EVAL_MODEL_PROVIDER`, `OSWORLD_EVAL_MODEL_NAME` and `OSWORLD_EVAL_MODEL_API_KEY` in the environment; its
  default is OpenAI's `gpt-4o`.
- **8 that visit real sites** (`live_site`), which the original does through a paid proxy.
- **6 whose user is a model** (`kind = "informed"`), which costs a little: it knows something that the task leaves out,
  and [tells it when it is asked](../write_a_task.md#a-user-who-can-be-asked). Choose it in the
  [accounts file](../direct.md#when-a-product-asks-first). In a seventh, `023`, the user always says the same.
- **2 that need the GitLab** (`gitlab`).

Four of these are in two of the groups. `kinds` in `task.toml` has the original's own groups. Fourteen of the 108 are in `dynamic_environment` or
`streaming_interaction`: something moves by itself or is changed while the agent works.

## What is the same, and what is not

- **The desktop, the sentences and the check are the original's.** Its own code makes the desktop and judges it
  ([judge.py](../../adapters/osworld2/judge.py)), at the commit of the release. A check that breaks off gives no score.
- **It is judged once**, 20 seconds after the agent has said `done` or `fail`, or its time is up. The mark, from 0 to 1,
  is the trial's reward. What the check says beside it is under `results` in `evaluation.json`, and what it logs for its
  authors, such as the points of each part, under `notes` there.
- **`069` has four parts**, each judged before the user says the next. As in the original the marks add up, and one that
  is too low ends the task. There the agent forgets everything between two parts; here it is one conversation.
- **Four tasks make up an account** for every episode (`026`, `041`, `057`, `072`). The user names the new one: what
  stands in `task.toml` is only an example.
- **`057` compares pictures with a network.** Its packages, PyTorch among them, are downloaded at its first check.
- **The GitLab runs an agent's pipelines in one container**, an Alpine Linux, whatever image a job names. The original
  gives it all rights on Docker for that.
- **Time instead of steps.** The original stops an agent after 500 steps. Here a task, or a part of `069`, has two hours.
- **The clock runs while the model thinks.** The original's agents are not timed, but its changes come by the clock there,
  too.
- **The password** of the machine stands in the sentence, as in the original's prompts.

## Tried

One of the 108: GPT-6.3-Astra, connected with [`examples/codex.sh`](../../examples/codex.sh), did `040`, a spreadsheet, in
3.5 minutes and 48 actions, for 0.95. The check wants a date typed in where the agent wrote a formula with the same
result. A task that we made up, with two parts, a new name in every episode and a user who has to be asked, was played by
a script on the same machine. The tests do that without the machine:

```bash
uv run --with pytest pytest adapters/osworld2
```

**Not tried yet** are the websites as a whole, the GitLab, and the check of `057`.

## Citation

Mengqi Yuan et al.: *OSWorld 2.0: Benchmarking Computer Use Agents on Long-Horizon Real-World Tasks*, 2026, arXiv
2606.29537. Its code is under the Apache License 2.0.
