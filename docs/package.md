# Hand in an agent's results

`tide pack` puts the episodes of an agent into one package: the score, and all it takes to look at it again and to
play it again. `tide verify` adds the episodes up once more. It is the same for a finished [product](direct.md)
and for [an agent of your own](connect_an_agent.md), on every [task in a folder](write_a_task.md) and on the tasks of an
installed bench (`--bench realtime-bench`). `tide upload` hands the package in.

```bash
uv run tide run --env mac:my-mac --agent benson --task examples/tasks/tea -k 3   # each task three times
uv run tide pack jobs/2026-12-29__10-00-00
uv run tide verify packages/benson-1.2.4-20261229-143052-a41c09e7.tar.gz --tasks examples/tasks
```

An episode stands by itself: it says which agent played it, of which version, with which model and on what. So one
episode is a package, too (`tide pack jobs/JOB/TRIAL`), and one that was taken out of another package can be told.

A package has as many runs as were played: `-k 3` in one job, or three jobs (`tide pack JOB JOB JOB`), make
three. All of its episodes are of one agent, version and setup; `tide pack` refuses others. Tasks that were each
played in a language of their own go together; those of a job with `--language zh` and of one with `--language en` do
not. It does not compare the version of Tide, how many episodes ran at once and whether they shared a network: `setup` says these.

Its name says when the first episode was played, by this computer's clock, and ends in the package's `id`. That is
made of the ids of its episodes: others make another package, and the same ones packed again make the same.

```
benson-1.2.4-20261229-143052-a41c09e7/
  README.md            the score, for a person
  summary.json         what the episodes say together: what was tested, on what, and the score
  adapter/             what tide plays it with: a product's folder, or your agent's agent.yaml
  runs/1/TASK/         an episode: the first run of the task TASK
    episode.json       who played, on what, and what came of it
    events.jsonl       what happened
    usage.jsonl        its model's calls, when they are known
    recording.mp4      the screen
    trajectory.json    its steps in the form of Harbor's trajectories, with the images/ they show
    agent_output/      what the agent left itself, as it is
```

**What is not known is left out.** It is never `null` or 0: a package without `usage` is of an agent whose
tokens nobody counted, not of one that used none.

**Your code is not in it.** Of an agent of your own there is its `agent.yaml` alone, with the command that starts it.
Name in its `source` where the code is, such as `https://github.com/me/my-agent@4f2c1e0`, for whoever wants to play it
again. `agent_output/` has what it printed, `agent.log`; the files it wrote for itself stay on your computer.

## Before you hand it in

Look through the folder. It holds the screen of every episode and whatever the agent wrote down.

- A file with what looks like a key or a sign-in stops `tide pack`, which names the file and not the key. The
  keys of [the accounts file](direct.md) are taken out of everything while an episode runs.
- Your home folder's path stands there as `~`.
- How to reach you is no part of a package.

## Hand it in

```bash
uv run tide upload packages/PACKAGE.tar.gz
```

Nothing leaves your computer before you type this. `tide upload` takes the archive, not the job, so that what we get is
what you looked through. It first checks what we would have to refuse, and names all of it at once:

- **Every task of the bench was played three times**, by the same agent, version and model, with the tasks as they were
  published. It says which tasks lack how many runs. Play those, and pack all the jobs together: `tide pack JOB JOB`.
  Which bench it was the episodes say, for `--bench realtime-bench` as for `--bench path/to/Realtime-Bench/tasks`.
- **The agent names its model** and its version.
- **The package fits together**, as `tide verify` says.

An episode that broke is named and counts as not passed; `tide resume JOB` plays it again. Hand in all that you played:
a weak run is no reason for another one.

When the archive is there, a page opens on which you say who you are: your name, your email, your X or LinkedIn, so that
we can name you, and a note; your organization, if you like. Only then is it handed in. We look at the films, and write to
you. An upload that was cut off goes on where it stopped when you type the command again.

`TIDE_UPLOAD_URL` names another server than the one in
[the file on GitHub](https://raw.githubusercontent.com/RealtimeAgents/tide/main/config.json), and `TIDE_UPLOAD_TOKEN` a
token for it, where it wants one.

## `episode.json`

| Field | What it says |
| --- | --- |
| `schema_version` | The form of this folder's files, `0.1.0`. What is new, a field or a `kind` of event, changes only the last number: skip what you do not know. A form with other first two numbers is another, and `tide verify` refuses it |
| `id` | The episode's own, made when it began. No two episodes have the same |
| `agent` | Who played: its `name`, `version` and `source`, the `models` it was set to, each with its `effort`, and its `settings` |
| `setup` | The version of `tide`, and what makes two scores hard to compare when it differs: `sentences` (how they came: `text` or `speech`), `language` (when `--language` asked for one), `bench` (which one was played, with its release, such as `realtime-bench@1.5`, or `realtime-bench-desktop@1.5` for the same tasks on a whole desktop, as a finished product plays them; not there for tasks that [say none](write_a_task.md#a-folder-of-tasks-as-a-bench)), `bench_tasks` (all the tasks it has), `system`, `computer`, `user` (what you set of [who confirms](direct.md#when-a-product-asks-first), beside what the tasks say), `connection`, `rules`, `episodes_at_once` and `shared_network` |
| `task` | Its `id`; the `language` its user spoke; the `seed` it was made from, when it has one; and a `fingerprint` of all it is made of, by which two results are of the same task |
| `started_at`, `duration_s` | From the first sentence to the end |
| `actions`, `time_per_step_s` | How many actions the agent took, by the [leaderboard's rule](evaluation.md#the-scores), and the mean time from one to the next. Not there when none was seen: a product that works Chrome from within presses nothing that the system could count |
| `passed` | Whether every sentence was done, without a fault |
| `progress` | The share of the sentences and goals that were done, from 0 to 1 |
| `scored_by_task` | There, and `true`, when the task counts `progress` in a way of its own instead |
| `steps` | What the user said, and what became of it (below) |
| `faults` | What the agent did that it must not, such as closing a window |
| `details` | What else the task tells of it, in words of its own |
| `problems` | What went wrong on the way, such as a script of the product that failed |
| `computer_load` | How the computer fared meanwhile: its `processors`; `full_s`, for how many seconds all of them were taken; `least_memory_gb`, the least memory that was free; and `longest_stop_s`, the longest time it stood still. A busy computer makes an agent slower, and some tasks too |
| `machine_load` | The same of the virtual machine, where the episode ran in one. The Mac beneath it does not tell its `longest_stop_s` |
| `error` | Why the episode broke, which was not the agent's doing. It did not pass then, and has no steps: look whether it should be played again |
| `agent_failed` | What the agent itself failed by, such as `agent_exited`. It did not pass then, and its progress is 0, as in `tide report`; `tide resume` does not play it again |

`connection` is how the agent plays: `none` for a product, which lives in the machine and looks and clicks by itself,
and `http` or `mcp` for an agent that connects to tide. That one also has `rules`, the
[options](reference.md) it was played with, such as the `interaction_mode`, and the `observation` of its card. The
time limit is among them where whoever ran it could choose one, as with `--bench realtime-bench`.

A task of an installed bench is one step, `task`, with what the agent was asked to do. Its grade does not say when it was
done; what else it says is in `details`.

A step has its `id` and `text`, and:

| Field | What it says |
| --- | --- |
| `result` | `done`; `partly`, for some of its goals; `missed`, when it was not done in its time, for whatever reason; `not_counted`, for one that is in no score: the user said the next one without waiting for it, or it was not needed. The same words for a product and for a person who plays |
| `ended` | What ended one that was said and not done: `time_limit`, its time was up; `task_over`, it could no longer be done; `agent_finished`, the product's script had returned, where the task waits for that; `error`, the product or its script broke down on it; and, of a person who plays, `given_up`. Not there when an older tide played the episode, which did not note it |
| `why` | The same in words, or what else was seen, such as `its time was up`, `The water boiled`, `run.sh ended with 1`, `its time was up before the agent took it`, `the agent had finished` or `it was not said any more`. It says what happened and not whose fault it was, as an adapter can fail as well as its product. Not there for a sentence that was done |
| `said_at_s`, `said_until_s` | When it was said, in seconds of the episode; the second when it was said aloud |
| `handed_over_at_s` | When the agent got it |
| `first_action_s` | How long after the sentence the first click, key or turn of the wheel came. A product that acts without them, such as through an application's accessibility, has none |
| `done_at_s`, `took_s` | When it was done, and how long that took. A person may do it after its time, and has them with `missed`, too |
| `ended_at_s` | When it was over, done or not. One that has to stay done for a while is over after that |
| `cut_off_at_s` | When the next one took its place |
| `off_clock_s` | How much of the time did not count, such as an advertisement's |
| `best`, `goals` | For a sentence with goals: the highest number, and when each goal was reached |
| `confirmations` | What the product had [the user confirm](direct.md#when-a-product-asks-first) before the next sentence: the `question`, the `answer`, and when it `asked_at_s` and was `answered_at_s` |

## `events.jsonl`

What happened, a line each in the order of time. What came of it is in `episode.json` alone. Every line has `at_s`,
the seconds since the episode began, and a `kind`:

| `kind` | What it is | More fields |
| --- | --- | --- |
| `said` | A sentence of the user's | `id`, `text`; `until_s` when it was said aloud |
| `input` | A mouse button or a key went down, or the wheel turned; not the talk key that tide holds for the user of a product that listens. Of an agent that connects each of its actions is one, such as a double click or a text it types | `type`: `click`, `key` or `wheel` |
| `state` | What the task read of the screen's programs, when it was another than before | `state`, in the task's own words |
| `finished` | The agent ended its work, or the person pressed the button for it, where the task waits for that | `id` of the sentence; `said`, how, when it said so itself: `done` or `fail`. Of a product only that its script returned is known |
| `asked` | tide heard that the product had stopped for the user to confirm something. When that was, `confirmations` says | `text`, in the product's own words |
| `answered` | The user answered that | `text`, and `answer`: `yes` or `no` |
| `problem` | The product, or its script, broke down | `id` of the sentence, `text` |

Skip a `kind` that you do not know: a later tide may write more.

## `usage.jsonl`

A line for each call of a model:

```json
{"at_s": 2.31, "model": "openai/gpt-6.1-terra", "effort": "none", "input_tokens": 7908, "cached_input_tokens": 0, "output_tokens": 42, "cost_usd": 0.0031}
```

`at_s` is when the call began, by the same clock as in `events.jsonl`: below 0 when that was before the first
sentence, and not there when nobody noted it. `model` is the one that was asked for; when the one that answered
gives itself another name, that is `model_answered`. `input_tokens` holds the cached ones, and `output_tokens` the reasoning. `cost_usd` is what the provider says, as
OpenRouter does; a ChatGPT plan has none, and nor has a model on a server of your own. `status` is the HTTP status with which the model's service refused the call,
such as 401 for a key it does not take or 429 for one that is used up; it is there only for calls that tide passed on. A line with `cost_usd` alone is what all the calls cost together, of a
product that knows no more.

Without the file no call is known: it may be that none was made, or that nobody saw it. [Count a product's
tokens](direct.md#count-its-tokens) says where the lines come from. An agent that connects tells of them in
[its usage file](reference.md#the-agents-usage-file), in the same words; its lines also have the `action_id` of the
action a call came to, and `at_s` when it said when.

## `summary.json`

| Field | What it says |
| --- | --- |
| `id` | The package's, the end of its name |
| `agent`, `setup` | As every episode has them. Of the `setup`, `tide` names each version there was, `episodes_at_once` is the most, and `shared_network` is there when one of them had it |
| `score` | How many `episodes` there are, how many `passed` and how many ended in `errors`, and their mean `progress` |
| `leaderboard` | What the leaderboard shows of an agent, by its rules: `pass@1`, `pass^3`, `time_per_task_s`, `time_per_step_s`, `tokens_per_task` and `cost_per_task_usd`. They are the figures of the table after `tide run`, worked out by the same code, here over all the episodes of the package. `tokens_known_of` and `cost_known_of` say of how many episodes the tokens and the cost are known |
| `time` | `took_s`, the mean time that a sentence took which was done |
| `usage` | The sum of the calls, and the `models` that they asked, each with its `effort`: a product that is set to a plan's own choice, such as `sd-fast`, asks a model of another name. `counted_by` says whether `tide` counted or the `agent`; `uncounted_calls` did not say, such as the one that was under way when an episode ended, and `uncounted_episodes` are those of which no call is known: with either the sums are the least it can have been. What an episode that broke had used is in them, too. `cost_usd` is there when every call that was counted has one |
| `episodes` | A line for each: its `run`, `task` and `id`, and the most important of the above |

## What `tide verify` can tell

It adds the score, the leaderboard's figures, the times and the usage up from the episodes and compares them with `summary.json`, looks for
an episode that another agent, version or model played or that was played on something else, for one that
contradicts itself or is there twice, and with `--tasks` whether these are the same tasks and every run has all of
them that are made for the package's system. It cannot tell an episode that was made up as a whole: only to play some of them again, with the package's
`adapter/`, does.

Where episodes are registered, it also asks whether these are the ones that were played: what was changed since is a
fault, and an episode that was never registered is named without being one.

## What is registered when an episode ends

When an episode of Realtime-Bench that can go into a package ends, however it ends, tide sends a record of it to whoever
keeps its leaderboard, so that a package can be held against it later. Of other tasks, yours among them, nothing is sent.
The record has hashes in place of what they are of, and says
nothing of the agent, its model, what was on the screen or whose computer it was:

```json
{"id": "44328b28-275b-41f7-a65d-95d92ee1a38f", "result_hash": "sha256:…", "task_fingerprint": "sha256:…", "adapter_hash": "sha256:…", "tide_version": "0.1.0", "machine_id": "6c0f…", "finished_at": "2026-12-30T00:35:58Z"}
```

`result_hash` is of `episode.json`, `events.jsonl`, `usage.jsonl` and `recording.mp4`; `machine_id` is a random number that
tide made up on this computer. An episode that broke has no `task_fingerprint`.

- **Where to, and of which benches,** stands in
  [a file on GitHub](https://raw.githubusercontent.com/RealtimeAgents/tide/main/config.json). Tide reads it when a job of
  some bench starts, and not for a task that is of none. As long as no address stands there, nothing is sent. A job that sends says so in its
  first lines.
- **Switch it off** with `TIDE_REGISTER=0`: then tide does not even read that file. A package can be handed in all the
  same. `TIDE_REGISTER=URL` names an address of your own, which gets the episodes of every bench.
- **Without a connection** the episode goes on as ever. The record waits in `~/.cache/tide/register` and goes with the next.

At the address stands a server that takes a record by `POST` and gives it back by `GET` at the address with `/ID` behind
it, with 404 for one it does not have. It keeps the first record of an `id`, answers the same one again with 200 and
another with 409.
