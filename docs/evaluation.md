# Running evaluations

This page takes an agent from its launch command to its results. The [reference](reference.md) lists
every option and field. To write an agent, see [Connect an agent](connect_an_agent.md).

Run every command from the root of a repository of tasks, such as
[Realtime-Bench](https://github.com/RealtimeAgents/Realtime-Bench), with tide installed in its
environment ([how](get_started.md)). The files under `configs/` are that repository's, and tide
writes to its `temp/`. A command that names `../tide` wants a
[checkout of tide](get_started.md#use-a-checkout-of-tide) beside it.

`tide` runs an agent, named by its card and started by its launch command; the agent connects to
each episode's interface and plays it.

The examples here run **Codex** as the agent, by the file `../tide/examples/codex.yaml`: anybody who is signed in to it
can type them. `claude_code.yaml` beside it is Claude Code. For an agent of your own put its file in that place;
[Connect an agent](connect_an_agent.md) shows how one is made.

## Run an agent

```bash
# A model, played by Lighten, our open-source agent
export OPENROUTER_API_KEY=...      # better one with a limit
uv run tide run --model openai/gpt-6.1-terra --task ./tasks

# An agent of your own; this one is Codex
uv run tide run --bench realtime-bench --agent ../tide/examples/codex.yaml
```

`--agent` says who plays. An agent of your own is named by its folder, or by the file in it, `agent.yaml`: its
[card](#run-another-agent), and as `command` what starts it for each episode:

```yaml
name: my-agent
version: 1.0.0
models:
  - model: openai/gpt-6.1-terra
command: python {folder}/my_agent.py {address} {token} --model {model}
```

Whether it then speaks HTTP or MCP makes no difference to the command: an episode has one address, and both are open
there. tide fills in the command:

| Placeholder | Value |
| --- | --- |
| `{address}`, `{token}` | The address and token of the episode's interface |
| `{folder}` | The folder that `agent.yaml` lies in. The command itself runs in the folder you call tide in |
| `{model}` | The model that plays: the main one of `models`, or that of `--model` |
| `{effort}` | How much it is to think: its `reasoning_effort`, or that of `--effort`; empty when neither says |
| `{run_dir}` | The episode's directory |
| `{agent_dir}` | The episode's `agent/` directory, which the runner makes, for the agent's own records; its `usage.jsonl` is read after the episode ([check usage](#check-usage)) |
| `{card}` | The file of the card the run records |

The command is recorded with the results, so one that holds a key, such as
`env OPENAI_API_KEY=sk-... my-agent`, is refused. Set the variable in the environment, which the agent
inherits, or give it with `--ae OPENAI_API_KEY=sk-...`, whose value is taken out of the results.

`--model MODEL` has the agent play with another model, when its command takes `{model}`, and `--effort high` has it think
more, when that takes `{effort}`; the results name both. By
itself `--model` needs no agent of yours: [Lighten plays that model](direct.md#a-model-by-its-name).

An agent that comes with tide is named by its name, such as `--agent benson`; `tide list` shows them. They are
[finished products](direct.md), which live in the task's machine and look and act there by themselves.

Results go to `jobs`. tide has [Harbor](https://github.com/harbor-framework/harbor) run its
jobs, and turns off Harbor's usage telemetry; set `HARBOR_TELEMETRY=1` in the shell to send it.

Common variations:

```bash
# Your agent; this one is Codex, as you are signed in to it
AGENT=../tide/examples/codex.yaml

# Selected tasks of a bench: repeat --task; it takes glob patterns
uv run tide run --bench realtime-bench --task nibbles_level1_eat3 --task 'rt_*' \
  --agent $AGENT

# A task that is of no bench, by its folder
uv run tide run --task path/to/task --agent $AGENT

# Every task three times (see Repeats)
uv run tide run --bench realtime-bench --agent $AGENT -k 3

# Name the results directory
uv run tide run --bench realtime-bench --agent $AGENT --job-name first-run

# Show the resolved configuration without running
uv run tide run --bench realtime-bench --agent $AGENT --print-config
```

### Choose the tasks

`--bench` names a set of tasks, and `--task` some of it; without `--task` all of it is played. One of the two has to
be there. A bench is

- a package of tasks that is installed, by its name: `realtime-bench`, or `realtime-bench@1.5` for that version alone. A
  finished product gets its tasks on a whole desktop, which the results call `realtime-bench-desktop`: a score there and
  one on `realtime-bench` are not to be compared;
- a folder of tasks, by its path, such as `../Realtime-Bench/tasks`, or by its name when it is in `temp/`, where the
  [adapters of other benchmarks](benchmarks/README.md) write them: after
  `uv run adapters/convert.py osworld --output temp/osworld` it is `--bench osworld`.

A bench is played by any agent, and on this computer or on a Mac (`--env mac:HOST`), and by a finished product also
[on Windows](direct.md#on-windows) (`--env windows`). Each task says which systems it is
made for (`systems` in its `task.toml`). Of a bench for several, a job plays the tasks for the one it runs on, and first
says how many these are and which it leaves out. So a bench has a score for each system, over the tasks for that one;
play it once on each, and `tide report` sets the jobs side by side. A task that you name yourself with `--task` is not
left out: when it cannot be played there, nothing starts.

`tide run --help` lists the common options, and [run options](reference.md#run-options) explains them.
To compare agents, give each a job of its own: `tide report` takes one agent per job.

### Try two tasks first

```bash
uv run tide run --bench realtime-bench --task nibbles_level1_eat3 --task rt_campfinch_fernbar_cue_split_a \
  --agent $AGENT
```

Both trials should finish without setup, provider or verifier errors. A reward of 0 is a valid
unsuccessful run.

A trial has the real time its episode can take, at its clock, tempo and duration, and 10 minutes for
the set-up and the records, 25 for a task given by its folder. A machine that needs longer for those gets it with
`--agent-timeout-multiplier 2`.

### Cap the cost of a job

`--max-job-cost-usd` caps what a job spends: no more trials start once its trials have cost that many
US dollars together. Without it there is no cap:

```bash
# With an agent that reports what it spends, which Codex does not
uv run tide run --bench realtime-bench --agent my-agent --job-name first-run --max-job-cost-usd 20
```

The run prints the cap when it
starts and what the job has cost when it ends.

- **Trials that are running play to their end**, and what a trial costs counts when it ends. The job
  can therefore cost more than its cap, at most by the trials that ran when it was reached: one with
  the default `-n 1`. No failed trial is retried after that.
- **What counts** is the cost that agents write to their [usage files](#check-usage), over every
  trial of the job: solved or not, invalid, failed, retried, and from before a resume. A decision
  whose cost is unknown counts as nothing, and so does a trial killed before its files were copied.
- **An agent that reports no cost** is not stopped, as the cap cannot see what it spends. Its card
  does not tell, so tide warns after the first such trial. Choose fewer tasks for it with `--task`, or
  set `max_actions`.
- **Trials that were not started** are missing, not failed. `tide report` says that the cap left the
  job incomplete. Resume the job with a higher cap, or `unlimited`, to run just those; without the
  option it keeps the cap it had:

  ```bash
  uv run tide resume jobs/first-run --max-job-cost-usd 50
  ```

The cap guards your wallet and is no setting of the experiment: jobs with different caps can be
compared, and the leaderboard takes a complete job whatever its cap. `max_cost_usd` is another
limit: it ends [an episode](#limit-the-actions-or-the-cost), so it changes what the run measures.

### Run tasks by their folders

A task can be a folder with everything that belongs to it: what the user says, the desktop, the page's
server and the grade. No package registers it, and a Mac application is tested with the same one.
[Write a task](write_a_task.md) shows how to make one.
`--task` takes such a folder, or a folder of them, in `tide run`, `tide serve`, `tide human` and `tide check`:

```bash
uv run tide run --agent $AGENT --task ../tide/examples/tasks/tea
```

Two come with tide, and in a checkout of it their names are enough, as in `--task youtube`. `tide list` shows them:

- [`youtube`](../examples/tasks/youtube): find a song on the real YouTube, play it, and do what the user asks while it
  plays: volume, full screen, pause, a jump, another song. It needs the internet.
- [`tea`](../examples/tasks/tea): boil water to 80 degrees and fill the cups as they come. It needs nothing but Chrome.

**Play only tasks you trust.** The desktop is in a sandbox, but a task's `server.py` and `grade.py` run on this computer as you,
and so does an agent's command.

- **What the machine lacks** is told before anything starts, in a line for each task: an application its
  desktop names, or macOS, for a desktop made with AppleScript. The
  [image its server runs in](write_a_task.md#a-server-in-a-linux-image), if it has one, is built then, too.
- **The conversation.** The first sentence is the [task sheet's](connect_an_agent.md#the-task-sheet)
  goal, and each later one comes as a [message of the user's](#tasks-whose-user-speaks) when it is time:
  streaming at once, in turns with the next frame. The time until then is the agent's own.
- **Its options.** Each sentence has its limit, so `duration_minutes` is refused, and so are the token
  and the pause clock and a tempo, as the task runs in real time. `--language en` has the user speak
  English, in a task that [has its sentences in that](write_a_task.md#a-second-language), and only such a
  task takes it. The other [run options](reference.md#run-options) are as everywhere.
- **What can be used.** Where the task's page is all there is on the desktop, the page and nothing else,
  as in every web task. With other windows there, the whole desktop, and a frame is the picture alone.
- **The score** is that of [a product](direct.md#the-score): the reward is the share of the sentences
  done, one with goals counted goal by goal, and `pass` needs all of them and no fault. An episode that tide, the sandbox or the task broke is
  run once more and does not count.
- **The records** are those of every trial, and `agent/benchmark/events.jsonl`: what was said, and
  what tide read of the screen's programs whenever that changed.

`tide report A B` sets such jobs beside those of [products and people](direct.md#compare-products)
that did the same tasks. A job has folders or an installed bench's tasks, not both.

#### On a Mac

With `--env mac:HOST` the same command plays task folders in a macOS virtual machine, on a Mac with Apple
silicon that this computer reaches over SSH as `HOST`. `tide serve` has it, too. The agent stays on this
computer and connects as before, over HTTP or [MCP](#connect-an-agent-through-mcp):

```bash
uv run tide setup --env mac:my-mac      # makes the image tide-macos there, once
uv run tide run --env mac:my-mac --agent $AGENT --task ../tide/examples/tasks/tea
```

On that Mac itself both do without `--env` ([on the Mac itself](direct.md#on-the-mac-itself)); the agent then runs
beside the virtual machine.

Every episode has a fresh clone of the image. [Test finished products](direct.md#run-a-task) says what the
Mac needs and how to add applications to the image. What differs from Linux:

- **The agent has the whole desktop**, also where the task is a page and nothing else, and sees its picture
  alone: a card with another `observation` than `screenshot` is refused.
- **Keys.** `meta` is the Command key and `alt` the Option key. A Mac has no `insert`. Most of its shortcuts
  are with `meta`, such as `meta+c`.
- **Time.** A machine is ready after one to two minutes. A picture and a click take the way to the Mac and
  back, about 0.14 s each where that way takes 0.07 s, against 0.01 s in the sandbox.
- **The network** cannot be taken away: a task with `no-network` is refused.
- **At a time** Apple allows two such machines on a Mac (`-n 2`), which share its processors.

### A run in a file

What you type can stand in a file instead. It has the form of [Harbor's jobs](https://github.com/harbor-framework/harbor),
and what Harbor has no place for stands under `tide:`, as in a [task.toml](write_a_task.md) it stands under
`[metadata.tide]`:

```yaml
# configs/runs/smoke.yaml
datasets:
  - name: realtime-bench
    task_names: [nibbles_level1_eat3, rt_campfinch_fernbar_cue_split_a]
agents:
  - name: configs/agents/my-model.yaml
n_attempts: 3

tide:
  seed: 7
  duration_minutes: 5
```

```bash
uv run tide run -c configs/runs/smoke.yaml
uv run tide run -c configs/runs/smoke.yaml --seed 8   # what is typed goes before the file
```

| Typed | In the file |
| --- | --- |
| `--bench`, `--task` | `datasets`: the `name` of a bench, or the `path` of a folder of tasks, and `task_names`. One task's folder: `tasks: [{path: examples/tasks/tea}]` |
| `--agent`, `--model` | `agents`: `name`, as `--agent` takes it, and `model_name`. One agent to a file |
| `--env mac:my-mac` | `environment: {type: mac:my-mac}` |
| `-k`, `-n`, `--job-name`, `--jobs-dir` | `n_attempts`, `n_concurrent_trials`, `job_name`, `jobs_dir` |
| Every other option of tide's | Under `tide:`, by its name with `_` in place of `-`, such as `account`, `clock`, `simulated_user` or `max_job_cost_usd` |

Of Harbor's other fields `retry`, `agent_timeout_multiplier`, `quiet` and `debug` can stand there too; the rest is
refused, as it does nothing for tide's jobs. Paths are relative to the directory `tide` runs in, as they are when they are typed.
`--agent` takes the place of all that the file says of its agent.

**Play a job again.** Harbor keeps such a file with the results of every job, `config.json`, in which everything is
filled in:

```bash
uv run tide run -c jobs/first-run/config.json
```

It holds this computer's paths, so on another one write a file with names. Keys do not go into either: they stay in
the environment or in [the accounts file](direct.md).

### Run another agent

Any agent that plays through the episode's interface runs the same way, with its own card and
command. A card is a YAML file:

| Field | Value |
| --- | --- |
| `name`, `version` | Letters, digits, `.`, `_` and `-`; the version also `+` |
| `models` | Each `model`, with optional `revision`, `reasoning_effort` and `role` (`main` is the one shown) |
| `source` | Optional: where the agent's code is |
| `observation` | What each frame carries: `screenshot`, the picture alone; `som`, also the page's controls, for an agent that marks them in the picture (set-of-mark); `som_controls`, also their state, the focus and the accessibility tree |
| `hears` | Whether its model takes sound (default: false). Its frames then bring [what the desktop played](connect_an_agent.md#sound), in every task |
| `reports_output_tokens` | Whether each action reports the decision's output tokens (default: false) |
| `tools` | The tools the agent's model has beside the mouse and keyboard, such as a shell; `tide` refuses a card that lists any (default: none) |
| `settings` | Anything else that changes how the agent plays |

What the agent does with the address and the token is in [Connect an agent](connect_an_agent.md). To
start it by hand, `uv run tide serve --agent my-agent --task TASK_ID` prints each episode's address
and token.

### Connect an agent through MCP

An agent that speaks MCP, such as Claude Code or Codex, plays an episode with nothing of ours
installed. Every episode's address has an MCP server at `/mcp` (Streamable HTTP), with the episode's
token as its bearer token. The clock, the rules and the scoring are those of any other agent.

| Tool | What it does |
| --- | --- |
| `task` | The goal and the rules. Reading it starts nothing |
| `look` | The current frame, a numbered screenshot of 1280 by 720 pixels (a JPEG), and the time left. The first look starts the episode. In a streaming run it also brings the results of earlier actions, and with `newer_than` it waits until there is something new |
| `gui_action` | One mouse or keyboard action, based on a frame the agent names by its number. In a turn-based run it answers with the result and the next frame, in a streaming run as soon as the action is received |
| `cancel` | Streaming only: takes back actions that have not started |
| `finish` | Only in a task that is [judged once](write_a_task.md#a-sentence-that-is-judged-once): says that the agent has finished, with `done` or `fail`, and ends the episode, or this part of the work |
| `ask_user` | Only in a task whose [user can be asked](write_a_task.md#a-user-who-can-be-asked): a question in words. The answer comes with a later look or an action's result |

The card needs `observation: screenshot`:

```yaml
# claude-code/agent.yaml
name: claude-code
version: 2.1.354                 # claude --version
models:
  - model: anthropic/claude-sonnet-5-6
    role: main
observation: screenshot
```

**By hand.** Start the episode, then add the address it prints to the agent:

```bash
uv run tide serve --agent claude-code --task TASK_ID
# TASK_ID  Interface: http://127.0.0.1:7015 TOKEN

# Claude Code
claude mcp add --transport http tide http://127.0.0.1:7015/mcp --header "Authorization: Bearer TOKEN"

# Codex, which reads the token from its environment
codex mcp add tide --url http://127.0.0.1:7015/mcp --bearer-token-env-var TIDE_TOKEN
export TIDE_TOKEN=TOKEN
```

Then start the agent and ask it to play the episode with the tide tools. `claude mcp list` shows
whether it connects. Each episode has a token of its own, so remove the server afterwards
(`claude mcp remove tide`, `codex mcp remove tide`). The server stops when the episode is over.

**In a job.** The `command` of its file starts the agent for every episode, with the address and the token
filled in. tide's [`examples/`](../examples) has a file and a script for Claude Code
(`claude_code.yaml`) and for Codex (`codex.yaml`), which give the model the tide tools and take away the
shell, the files and the web. Write your version in the file, and name the model there or with `--model`:

```bash
uv run tide run --bench realtime-bench --task TASK_ID --agent ../tide/examples/codex.yaml --model MODEL
```

In a checkout of tide alone, write `--task examples/tasks/tea` in place of `--bench realtime-bench --task TASK_ID`, and `examples` in place
of `../tide/examples`.

For another agent, write such a script; for one of your own, start from
[`mcp_agent.py`](../examples/mcp_agent.py). An agent that exits before the end voids the episode, so
both scripts stay until tide ends them when the model stops early: the world then runs on without
it.

**What it cannot do.** Such an episode still connects, but every tool answers with the reason and
the clock does not start:

- the token clock, and a cost limit (`max_cost_usd`): the agent does not report its tokens or cost;
- the `som` and `som_controls` levels: frames come without marks;
- several frames per look (`frames_per_look`).

A run has no usage of its own either, so its tokens and cost are unknown. A model gets what the user
says, and in a streaming run its actions' results, only when it calls a tool: MCP pushes nothing to
it.

## Choose a clock

| Clock | Time advances by | Select with |
| --- | --- | --- |
| Wall (default) | Real time: observation, network, inference and action latency all count | `--clock wall` |
| Token | Provider-reported output tokens ÷ `tokens_per_frame` | `--clock token --tokens-per-frame 64` |
| Pause | One frame per action; the action applies at the observed tick | `--clock token --tokens-per-frame unlimited` |
| Wall, with a world tempo | Real time × `tempo`: 2 runs the world twice as fast, 0.5 at half speed | `--tempo 2` |

The wall clock is the benchmark setting. Token and pause are comparison settings. The token clock
charges the output tokens each action reports, so `tide` refuses it for a card with
`reports_output_tokens: false`.

Rankings use the wall clock, and the maintainers run them. A result on the token clock rests on the
token counts the agent reports itself, so it is not for a ranking.

Results under different clocks, tempos, time limits, frame rates, numbers of actions per turn or
frames per look are not comparable. The leaderboard takes the default settings
([submit](https://github.com/RealtimeAgents/Realtime-Bench/blob/main/docs/submit.md)).

The files in `configs/runs/` run them directly, with `claude-opus-5`:

```bash
uv run tide run -c configs/runs/token-clock.yaml   # paused-clock.yaml for the pause clock
```

### Change the world's speed

`tempo` is how many world seconds pass in each real second on the wall clock. The model thinks in
real time, so a faster world leaves it less time between two events of the task, and a slower one
more. Use it to compare one agent on the same tasks at 0.5×, 1× and 2×:

```bash
for tempo in 0.5 1 2; do
  uv run tide run --bench realtime-bench --tempo $tempo --agent $AGENT --job-name tempo-$tempo
done
```

`tide serve` takes `--tempo`, too. One report over the jobs gives the
[highest tempo the agent keeps up with](#several-tempos).

- **The 1× arm.** Give it `tempo=1`. With a tempo, tide freezes the world and moves it on itself, 1
  included; without one the world runs by itself, the native wall clock. The two are recorded apart
  and never reported together, so an arm without a tempo differs in more than speed.
- **Tasks.** The world has to pause and advance by frames, as every game's and web task's does. A
  desktop application's can when its task [says how far the application has
  got](#desktop-tasks-on-the-other-clocks); any other trial is refused before its sandbox starts. The
  token and pause clocks refuse a tempo: there the world follows the model's output, and
  `tokens_per_frame` sets its speed. Streaming runs take one.
- **World seconds.** The time limit, the frame rates, waits and key holds are in world seconds, so
  every tempo plays the same episode: 5 minutes last 2.5 real minutes at 2× and 10 at 0.5×. An agent
  that acts in turns therefore makes about twice the decisions at 0.5×, at about twice the cost, and
  about half at 2×. The recording plays in real time.
- **A world that cannot keep up.** A run whose world stays more than 0.25 world seconds behind for 2
  real seconds is invalid: `error` with the reason `tempo_not_sustained`, a failure of the
  environment and not of the agent. How fast a heavy game can go depends on the machine; try the
  tasks at the highest tempo first. A game that draws with WebGL needs a GPU for it: drawn on the
  CPU, it may not even keep 1×.
- **Long drags in a slow world.** One action takes at most 10 real seconds, so at 0.5× a drag of more
  than 5 world seconds ends early.
- **The agent.** The task sheet, which the agent reads when it connects, gives its code the tempo for
  its own timeouts and pacing. A provider's cap on frames is in real seconds: Gemini Live's of 1 fps leaves no
  room for 2× at the default `model_input_fps=1`, so run every arm at `--model-input-fps 0.5`.

The leaderboard takes no run with a tempo.

### Delay every action

`action_delay_s` makes every action take effect that many world seconds later than it would. Use it
to see how one agent's result falls as its latency grows, without a slower model, or to compare
agents with the same added latency:

```bash
for delay in 0.5 1 2; do
  uv run tide run --bench realtime-bench --action-delay-s $delay --agent $AGENT --job-name delay-$delay
done
```

`tide serve` takes `--action-delay-s`, too. The arm without
a delay leaves it out.

- **Clocks.** The wall clock only, turn-based and streaming. The token and pause clocks refuse it:
  there an action lands where the output tokens put it, or at the frame it was decided on.
- **Turn-based.** The time limit and the task's end are judged when the action lands, so one still
  on its way then is not applied. Waits are delayed too: a wait starts when it lands. A turn's
  [list of actions](#several-actions-in-one-turn) is delayed once, and its actions run in order from
  there. A decision that comes to no action is not delayed.
- **Streaming.** Each action has its own delay, so actions land in the order and at the distances
  they arrived in. One the agent cancels before it lands is withdrawn. An action refused for its
  frame is refused when it arrives.
- **The agent** is not told of the delay, nor is its model. A turn-based agent can notice it: the
  answer to its action comes later.
- **The records.** A turn-based action's record in `action_lifecycle.jsonl` says when it arrived
  (`action_arrived_unix_s`) and when it landed (`action_resolved_unix_s`). A streaming one's, the
  `ActionResolved` of `episode_trace.jsonl`, has `arrived_at` and `landed_at`, in seconds of the
  episode. `model_latency_s` leaves the delay out. `frame_age_at_action_s` of a turn-based action
  and `arrival_to_start_s` of a streaming run include it.

A delay before the screenshot is no option of its own. For a turn-based agent, holding a screenshot
back after it was taken is the same as this delay: the model sees the same frame, and its action
lands at the same time. Taking the screenshot later is not the same: a decision takes as long, but
the model sees a frame that is newer by the delay.

Results with different delays are not comparable, and the leaderboard takes no run with one.

### Several actions in one turn

By default a turn-based decision in an installed bench is one action; in a [task given by its
folder](#pace-of-task-folders) it may be up to 100. With `actions_per_turn` the agent may settle it with
a list of up to that many, planned from one screenshot, as in games where a model is slower than the
play:

```bash
uv run tide run --bench realtime-bench --actions-per-turn 5 --agent $AGENT
```

`tide serve` takes `--actions-per-turn`, too.

- **Order and time.** The actions run one right after another, each as it would alone, while the world
  goes on; there is no frame between them, and the next look shows what they did. The time limit and
  the task's end are checked before each one. A `wait` in the list lets time pass before the next
  action, and `hold_key` does not wait for its keys, so
  `hold_key right, wait 0.4, key space` presses space while right is down.
- **What stops a list.** An action that is refused stops it: what follows was planned on it. The rest
  does not run and is recorded as `skipped_rejection`, or as the reason the episode ended, such as
  `not_applied_time_limit`; the agent reads `not_run` with
  [the reason](connect_an_agent.md#what-came-of-an-action). A `done` or `fail` ends nothing: it runs as a
  wait in its place, and the list goes on. Only where the task sheet says `ended_by: agent` does it end the
  episode, and is refused in a list: send it on its own.
- **Clocks.** The turn's output tokens are charged once, before its first action; each later one lands
  where the one before it left the clock. As alone, a wait or a key tap in the list moves the world on
  the token and pause clocks, and a click does not.
- **Results.** `decisions` counts turns, and `actions_executed` and `actions_failed` every action. The
  [run summary](reference.md#run-summary) counts the lists' actions by status.
- **The agent.** The task sheet says how many actions a turn may have, and an agent
  [sends them as a list](connect_an_agent.md). A list with too many actions or with one that is not valid runs none, as
  an invalid action does. An agent connected through MCP has the tool `gui_actions` for it.

Streaming takes actions at any time and refuses the option. The leaderboard takes no run with it.

### Pace of task folders

An installed bench's runs have to be alike, so there a turn is one action, and the next frame comes with the next step
of `fps`, one a second. Tasks given by their folders are there for any agent to play as it does best. Turn by
turn they therefore run with `fps=10` and `actions_per_turn=100`, unless you give these options: the next
frame then comes at most a tenth of a second after an action. `--fps 1 --actions-per-turn 1` brings the
installed benches' pace back. In
streaming the frame rate stays 1 unless you give another, as every frame goes to the agent, which may pay for each.

`tide report` names both, and keeps runs apart that differ in them.

### Give several frames per look

A turn-based look gives one still frame, from which a model cannot tell how fast something moves.
With `frames_per_look=4` it gives the current frame and up to 3 before it: the latest environment
frames (`fps`) that passed since the previous look, oldest first, each with its time. There are fewer
when fewer passed, and none on the first look. It takes 2 to 10.

```bash
# Each decision moves the paused world by 400 ms, and the next look shows 4 frames of it
uv run tide run --bench realtime-bench --clock token --tokens-per-frame unlimited --fps 10 \
  --model-input-fps 2.5 --frames-per-look 4 --agent $AGENT
```

`tide serve` takes `--frames-per-look`, too.

- **Spacing.** The frames are 1/`fps` seconds apart. On the pause clock a decision moves the world by
  one model-input frame, so set `fps` above `model_input_fps`; at equal rates only a wait or key taps
  leave earlier frames. On the token clock they are the last frames before the look; taking them
  moves no clock.
- **Wall clock.** The screen is taken beside the episode while the model thinks and actions run.
  Nothing waits for it: a frame the sandbox is too busy to give in time is missing.
- **What an earlier frame is.** An image and its time. Marks, page structure and coordinates belong to
  the current frame.
- **The agent.** The frames are in the look's `earlier`. It shows them to its model before the current screenshot, for
  that decision alone. Tide's MCP server refuses the option.

Streaming runs refuse it, since they already send frame after frame. Runs with different values are
never reported together, and the leaderboard takes no run that sets it.

### Limit the actions or the cost

An episode ends at its time limit, or earlier when the task ends. Two more limits are off by
default:

```bash
uv run tide run --bench realtime-bench --max-actions 100 --agent $AGENT
uv run tide run --bench realtime-bench --max-cost-usd 0.5 --agent my-agent   # one that reports its cost
```

`tide serve` takes `--max-actions` and `--max-cost-usd`, too. They work on every clock, with a tempo or an action delay,
turn-based and streaming, and an episode may have both.

- **The end.** The action that reaches a limit still runs, and its key holds and wait last their
  time. The episode ends at the first frame after it, where the agent would have looked next, and
  its state is frozen and scored as at the time limit. If the task ends or the time runs out before
  that, that is the end.
- **The outcome.** `pass` when the task is solved then, else `fail`: the scored time did not run out. The
  run summary's `stop_reason` is `action_limit` or `cost_limit`.
- **What counts as an action.** Every action tide takes up: one that is applied, one the environment
  refuses, a wait, and the wait tide runs for a `done`, a `fail` or a reply that was no valid
  action. Each action of a [list](#several-actions-in-one-turn) counts, and the list stops at the
  one that uses up `max_actions`: the rest does not run and is recorded as
  `not_applied_action_limit`. In a streaming run an action counts as it arrives, so one that a newer
  action replaced or that was cancelled counts too, but not one cancelled before it arrived. A no
  action, a turn that timed out and an act that names an unknown frame do not count.
- **What counts as cost.** What the agent says it has spent: tide sees no bill. The limit protects
  your wallet from an accident; it does not hold an agent that reports too little. The agent reports
  its total with each action, so the episode can cost up to one decision more than the limit, and in
  a streaming run whatever the agent spends between two actions. A list that reaches the limit is
  paid for as a whole, so all of it runs.
- **An unknown price** is not taken for free. An action without a total makes a run with a cost
  limit invalid, `error` with the reason `missing_cost`, which stops it after its first decision.
  Some providers send the cost with each reply, as OpenRouter does; for a model at an API that sends none use
  `max_actions`. An agent connected through MCP reports no cost, and is refused such an episode.
- **The agent** reads both limits on its task sheet.

The leaderboard takes no run with a limit.

## Tasks whose user speaks

A task may have its user speak while the agent works, to correct, add to or stop what it was asked. A task
folder has its [sentences](write_a_task.md#what-the-user-says) for that. The class of a task of an installed
package declares what is said and when, at a second of world time or once something has happened:

```python
from tide.tasks.contract import UserMessage

def user_messages(self):
    return (
        UserMessage("Make it 12 seats, not 8.", at_s=20),
        UserMessage("Stop. Cancel the booking.", when=lambda: self.booking() == "submitted"),
    )
```

- **When it is said.** tide asks for the messages once, after the task has its seed and is provisioned,
  and says each once. `at_s` counts world seconds since the episode's start, on every clock; an action
  delay does not move it. `when` is asked after each state read that found the task not over: once a
  frame on the wall clock (`fps`, one a second by default), after every step and action on the token
  clock. It should answer from what the task has read already. A message that comes due after the end is
  not said.
- **What the agent gets.** The text, marked as the user's, with the time it was said. In turns it comes
  with the next frame: one said while the model thinks or its actions run, a list of them too, waits for
  the next decision, as each decision has one frame. Streaming, the agent gets it at once.
  The task sheet does not announce it, but for a [task folder](#run-tasks-by-their-folders)
  whose user goes on speaking (`user_speaks`).
- **Scoring.** The snapshot `evaluate_snapshot` gets has `user_messages`, one entry per message in the
  order declared: `text`, `said_at_s`, `received_at_s` and `decision`, null for what did not happen.
  A task that scores how the agent took a message has to know its state by then: it logs its
  changes with their time, or stores the state in `when`.
- **Results.** `run_summary.json` has the same list, and the viewer shows each message before the
  decision that got it.

The messages are part of the task, not a run option. They are text; the agent cannot answer the user.

## Desktop tasks

A task whose `category` is `desktop` is played in a real desktop application, not in Chrome. The
agent sees the screen as screenshots only and acts with the usual GUI actions. A task folder says what stands on
[its desktop](write_a_task.md#the-desktop) in a file. This is what a task of an installed package does:

- **Image.** The adapter's `sandbox_image()` names the container image that holds the application;
  `sandbox_image_for()` resolves it per task.
- **Application.** The task subclasses `tide.tasks.desktop_app.DesktopApp`: `app_command()` starts
  the application and `window`, a `WindowMatch`, names its main window by title, by program or by
  both. When a task opens no browser, the screen is captured by
  `tide.sandbox.observation.desktop_capture.DesktopSceneCapture`.
- **Machine.** The task reaches the computer it runs on through `self.machine`, a
  `tide.sandbox.machine.Machine`: `put()` copies a file in, `run()` runs a command, `read_file()`
  reads a file back. The runner sets it before `provision()`. The adapter's `machine()` chooses it:
  by default the Linux sandbox (`tide.sandbox.linux_machine.LinuxMachine`). Tide also has a virtual
  machine on Linux (`linux_vm.LinuxVm`) and one on a Mac (`tide.direct.mac_machine.MacMachine`). Another operating system is another class. It needs only the methods of `Machine`'s first
  group; without those for an agent or for an application it says so, and tide refuses such a task
  before the start.
- **Action rules.** `Task.action_policy(scene_capture)` returns a
  `tide.sandbox.action_policy.ActionPolicy`: `browser_policy()` for a browser task,
  `desktop_policy()` for a desktop one. Both refuse the shortcuts the machine lists in
  `escape_chords`, the first also Chrome's.
- **Clock.** The wall clock. A task can also take the token and pause clocks and a world tempo
  ([below](#desktop-tasks-on-the-other-clocks)).
- **GPU on WSL2.** `gpu_backend()` selects the GPU setup. On WSL2 the application container gets
  `/dev/dxg` and `/usr/lib/wsl` bound in, and `LinuxMachine` starts the application with
  `GALLIUM_DRIVER=d3d12` set (`gpu_app_environment()`).

### Desktop tasks on the other clocks

On the token clock, the pause clock and under a [world tempo](#change-the-worlds-speed), tide runs
the application on a clock of its own, which can stand, run at the tempo or go on by a step. Only
the application is on it: the screenshots, the agent's input, the recording and the desktop around
the application stay in real time. Input sent while the application stands reaches it, in order,
once it runs. On the native wall clock nothing changes: the application runs on the machine's time.

A task opts in by one method, `app_time_s()`: how far the application has got, in its own seconds,
read from its own state, such as the frames it has drawn over its frame rate. The method is also the
proof. tide compares it with the application's clock from the origin on, every few seconds and at
the end of a run at a tempo. The run is invalid (`error`, reason `tempo_not_sustained`) when the two
are more than 0.25 s plus 1% apart (at a tempo above 1, 0.25 s times the tempo), or when a process
of the application does not follow the clock. A task without it is refused on these clocks before its
sandbox starts.

What the task has to mind:

- `app_time_s()` goes on by itself from the origin to the episode's end, whatever the agent does. A
  player's position that the agent can pause would let the agent make its own run invalid. An
  application that writes it to a file should do so at least ten times a second.
- The application sees its own date. Compare times with `self.app_unix_s()`, not with the host's
  clock; `start_episode()` gives the `clock_origin` in it.
- Reading files needs nothing. A question to the application itself, over HTTP or a websocket, goes
  inside `with self.app_answers():`, because the application may stand: it then runs while its time
  stands. A program that answers from a timer of its own rather than on the connection does not
  answer there; have it write its state to a file.
- At the episode's end the application stands, at a time limit T at exactly T.
  `evaluation_snapshot()` puts what the application must still finish, such as closing a recording,
  inside `with self.app_running():`, and leaves out what happens after the end.
- A sound server or any other process the application keeps time by is started by `app_command()`,
  so that it is on the same clock: `["bash", "-c", "pulseaudio --start && exec player"]`.

Check a task without an agent, in about three minutes:

```bash
uv run tide check --clock --task TASK_ID
```

It plays the task at tempos 0.5, 1 and 2 and on the pause clock, prints how fast the application
went by its own count, and asks `episode_over()` and `evaluation_snapshot()` in a world that stands,
as a run does.

Limits:

- **Time in files and on screen.** File times on disk are real ones. Nothing outside the application
  is slowed down: a tooltip of the desktop, or a server on another machine, goes on in real time.
- **Speed.** An application that does as much work per second of its own has half the time for it at
  2×. It keeps its time and drops frames; a task that scores what was drawn checks its own frame
  counts. Try the task at the highest tempo first. OBS Studio needs a GPU at 2×: it lost 1.1 to 14%
  of its frames with software rendering, and at most 0.2% on a GPU.
- **Timers in real time.** The Linux sandbox does not move `alarm`, `setitimer`, `timer_settime` and
  the time limits on a socket. They come early by the time the application stood, which matters most
  on the pause clock. `real_timers` in the run's record and `tide check --clock` name the processes that
  set one; the run stays valid.
- **Input on the token clock.** Clicks and typed text sent while the application stands reach it
  at one instant of its time, and an application that ignores a second click within a tenth of a
  second ignores it there too; a tapped key takes 1/60 s. A held key repeats by the application's
  time, as tide sends the repeats. Keys the machine cannot hold (`Machine.holdable_keys`) can be
  tapped, not held.
- **Other operating systems.** The clock is the machine's part (`Machine.clock_problem()` and the
  four methods after it). The Linux sandbox has one; another machine class gives its own or refuses.

## Play a task yourself

To see how hard a task is for a person, play it in the run an agent gets: the same start, clock, judge
and result files.

```bash
uv run tide human --task nibbles_level1_eat3 --player Ada
```

It takes a free lane, starts the task there and prints one address, `Play: http://localhost:<port>`.
Open it in a browser on this machine, or forward the port. The page has the instruction, as the
agent's task sheet does, and a Start button, which starts the episode as an agent's first look does. Then
it shows the sandbox's screen, the time left and, when it is over, whether you passed and your score.
`Ctrl-C` in the terminal stops the run. A page you reload, or close and open again, goes on where the
episode is. The page speaks Chinese in a Chinese browser and English in any other; the task's own words
stay as they are.

`--player` puts a name on the run. `--bench`, `--seed`, `--duration-minutes` and `--tempo` are the
run's own options, as `tide serve` takes them. The clock is the wall clock. What only a model has is not
offered: other clocks, turns, frames, lists of actions, a delay, limits on actions and cost.

- **The rules** are an agent's. A press it would be refused does not reach the sandbox, and the page
  says so in a short sentence: Chrome's shortcuts and toolbar, the desktop around an application, keys
  the task does not take. The clipboard is not shared. A button let go outside the
  page goes up at its edge. In a task that takes clicks but no drags, a press is a click where it went
  down.
- **What you did** is in `human_input.jsonl`: each key, button and turn of the wheel with its place and
  its time, and the refused ones with the reason that an agent would read. The run summary's
  [`human_input`](reference.md#run-summary) counts them, to set beside a model's actions. Every key
  pressed counts, while an agent's `type` is one action whatever its text. Pointer movement is only in
  the recording.
- **The result** is a run directory like an agent's, `temp/<time>/human-1-<id>/<task>/`, with
  `"played_by": "human"` in its summary and report. No report or submission takes it with
  an agent's runs: `tide report` refuses it.

A task [given by its folder](#run-tasks-by-their-folders) says one sentence after another. The page shows
the one to do now, and the next once the screen shows it done; the clock of each starts when it appears.
No limit stops you: one done after its limit is shown as done too late and does not count as done in time, and Skip
gives one up. Only a sentence with goals ends at its limit. `--language en` says them in English, if the
task has them in that. `--duration-minutes` and `--tempo` are not for such a task. With
`--env mac:HOST` it is played [in a window on the Mac you sit at](direct.md#play-a-task-yourself).

What the page cannot hold a person to:

- The sandbox's own VNC ports (6011 and 6012, plus 1000 for each lane) stay open on this machine. Someone
  who opens them in place of the page has the whole desktop, past the rules and the record.
- A person sees the screen move; an agent gets frames of it.
- Play on this machine or close to it. Over a slow connection the picture and your input are late, and
  the run does not measure by how much.

## Test a finished product

A product that looks at the desktop and acts on it by itself, such as a Mac application, is tested
with `tide run`, too, in a virtual machine with macOS or Windows or in the Linux sandbox: see
[Test finished products](direct.md).

## Check a task with scripted plays

`tide check` checks without a model that a task can be solved, that wrong play fails, and that playing blind
fails. It takes a task's id or its folder. A task states its plays in `tests/plays.py`:
[scripted plays](write_a_task.md#scripted-plays).

## Run jobs in parallel

Each trial runs on a lane of its own, the first free one from 1 up. So `-n 2` runs two trials at a
time, and several jobs can run beside each other. Lanes have separate browsers, displays and ports,
but share provider quotas and host resources. Lanes isolate state, not untrusted code.

`--ek lane=3` runs the job on lane 3 and no other: a trial that finds it busy is `invalid`, so give it
to jobs that run one trial at a time. A lane is busy while something on this computer listens on one
of its ports: another episode, also one whose job was killed; the desktop that a killed episode left,
which `apptainer instance stop tide-sandbox-L3` ends; or any other program.

Lane N runs its services 1000 × N ports above their base ports. tide refuses, before the job starts, a
lane any of whose ports lies in the host's ephemeral port range
(`/proc/sys/net/ipv4/ip_local_port_range`), from which outgoing connections take their local ports:
one of them could hold the port when the lane's service starts. With Linux's default range,
32768–60999, lanes 0–23 are usable, and few above them; the error lists the usable lanes of the host.

### A computer that is too busy

A task goes on in real time whatever the computer does, so one that is too busy changes the score: the agent gets
slower, and a page that moves one step with every picture it draws gets slower too, which makes it easier.

- **Before a job** tide looks at the computer for three seconds. When it has less free than the job needs, the command
  ends there and says what is missing. An episode in tide's sandbox takes 2 processors and 3 GB, on a Mac what its
  virtual machine has, 4 processors and 8 GB unless you change that (`tart set IMAGE --cpu N --memory MB`), and on
  Windows 6 processors and 8 GB. With `-n` it is that many times as much.
- **During an episode** it goes on looking, once a second, and for stops a hundred times. An episode in which the
  machine stood still for more than 5 seconds says nothing about the agent: it is played once more, and is an `error`
  when that happens again. A computer that is only busy ends nothing.
- **Afterwards** `tide report` shows under `machine`, such as `11 s, 10.7 GB, 0.06 s`, for how many seconds every
  processor was taken, the least memory that was free and the longest time the machine stood still: of the computer and
  its virtual machine the worse, and over several trials the worst. Look at the first one first: so long somebody
  waited. Each by itself is in `verifier/evaluation.json`, `computer_load` and `machine_load`
  ([the fields](package.md#episodejson)).

## View results

### The scores

`tide run` ends with what the [leaderboard](https://realtimeagents.org/) shows of an agent, worked out on your
computer by the same rules:

```text
my-agent 1.0.0 · my-model (low): 15 tasks, 3 runs of each

           Passed  Pass@1  Pass^3  Time per Task  Time per Step  Tokens per Task  Cost per Task
Overall  18 of 45   40.0%   20.0%         113.2s          4.71s             367K          $0.60
Work      5 of 15   33.3%   20.0%         156.2s          5.02s             412K          $0.68
Life      6 of 15   40.0%   20.0%         110.7s          4.40s             352K          $0.57
Play      7 of 15   46.7%   20.0%          72.7s          4.55s             337K          $0.55
```

| Column | What it is |
| --- | --- |
| Pass@1 | The share of the episodes that passed |
| Pass^3 | The share of the tasks that passed in all three runs; it needs `-k 3`, and with another number it is that |
| Time per Task | The mean length of an episode |
| Time per Step | The mean time from one action to the next. To wait is no action. For a finished product keys less than half a second apart are one, and so is the wheel while it turns |
| Tokens per Task | The mean of input and output together. The [agent](reference.md#the-agents-usage-file) or [tide](direct.md#count-its-tokens) counts them |
| Cost per Task | The mean of what the provider said it cost |

The rows below the first are the tasks' categories, `category` in the table `[metadata]` of a `task.toml`, when there
are several. An episode that failed counts in all of them. A line below says when the tokens or the cost of some are not known.
Then come each run with its start, and each task with how it ended every time and its own means. While episodes are
missing there is no Pass@1: `tide resume JOB` plays them.

The job's folder keeps the same as `scores.json`, with every episode, and `tide report JOB` ends with them again. Three jobs of
one agent are its three runs: `tide report JOB1 JOB2 JOB3`.

### In the browser

```bash
uv run tide view jobs --port 18081
```

If the port is taken, pass a range such as `--port 18081-18089`. Open a job, then a trial:
**Trajectory** shows each look with the picture it gave, and each action with what came of it, and
**Recording** plays the scored interval with action overlays. The pictures are small copies (at most
1280 x 720), some 10 to 40 KB each; the frames as the agent got them, JPEG of up to about half a megabyte,
stay in the run directory's `frames/`: 3 GB for five minutes at 20 a second. In a streaming episode
only a look that an action was aimed at has its picture. An agent's name carries the run options that
are off unless a run sets them, as `tempo 2`, or `tokens_per_frame 64` on the token clock.

A trial's files are in `jobs/<job>/<trial>/`: the recording in `agent/recording.mp4`, the
[run summary](reference.md#run-summary) in `agent/benchmark/run_summary.json`, and tide's own output
in `agent/runner.log`. The first line of that log names the run's directory, `temp/<time>`. The
episode's directory in it, `<name>-<version>-<id>/<task>/`, has all the rest, above all `agent.log`,
what the agent printed, and `access_log.jsonl`, when each request of the agent came and what was answered.

| Outcome | Meaning | Score |
| --- | --- | --- |
| `pass` | The task was solved | 1 |
| `fail` | The task ended unsolved, or a [limit on the actions or the cost](#limit-the-actions-or-the-cost) ended the episode first | 0 |
| `timeout` | The scored time ran out, in a task of an installed bench | 0 |
| `error` | Provider or infrastructure failure, listed under **Errors** | 0 |

A [task folder's](#run-tasks-by-their-folders) score is the share of its sentences done, whatever the
outcome. To run out of time is a `fail` there; that it was the time, [`ended`](#how-a-trial-ended) says. The
success rate is passes over all tasks. Beside it stands how far the agent got on the tasks it did not solve
([progress](#progress)).

A trial without an outcome does not count, and its job is incomplete, without a success rate:

| State | What happened |
| --- | --- |
| `invalid` | The trial failed before the agent started, as when its lane was busy; the agent speaks [another version of the protocol](connect_an_agent.md#address-token-and-version), and the reason says what to update; tide, the sandbox or the task broke an episode of a task folder that an agent of your own played ([a finished product's](direct.md#what-counts-against-the-product) counts as 0); or another version of tide recorded it, and that one can read it |
| `interrupted` | It was stopped, as by Ctrl-C |
| `not finished` | It still runs, or it was killed |
| `missing` | The job has no trial for the task |

`tide report` counts each apart and names the trials with their reasons. `uv run tide resume jobs/first-run` runs those of the job that were
interrupted, killed or never started, and the episodes of task folders that broke; to run other invalid ones again
too, name their errors, such as `-f CancelledError -f RuntimeError`.

### How a trial ended

The score says how much was done, and `ended` beside it what ended the trial. `tide report` prints both, and before
them the task's version and who made it, when [its folder says so](write_a_task.md#who-made-it):

```text
task                  version  by        score  ended
doom-mancubus-normal                     23.5%  task over: The fight was lost
tea                   1.2      Ada, Bo   40.0%  1 time limit, 1 task over: The water boiled
tea-easy              1.0      Ada      100.0%  passed
```

| `ended` of a task folder | What ended it |
| --- | --- |
| `passed` | Everything was done |
| `time limit` | A sentence's time was up |
| `task over: ...` | It could no longer be done, in the task's own words |
| `agent finished` | The agent said that it had finished, or a product's `run.sh` returned, in a task that [waits for that](write_a_task.md#a-sentence-that-is-judged-once) |
| `given up` | The person skipped the sentence |
| `error: ...` | The product, or its script, broke down on the sentence |
| `not said` | What the user would have said next never came up |

- **Several sentences** that were not done are counted: `2 time limit, 1 agent finished`. When every one was done
  and the product did something it must not, that stands there, such as `Closed a window of Chrome`.
- **An error** has its reason there, and a run that a [limit on the actions or the
  cost](#limit-the-actions-or-the-cost) stopped has `action limit` or `cost limit`.
- **A task of an installed bench** has a score of 100% or 0%, and in `ended` how its run stopped: the
  `stop_reason` of the [run summary](reference.md#run-summary), such as `time limit`.
- **Nothing stands there** when it is not known, as of a task folder that an older tide played.

What ended each sentence, and why, is in the trial's [evaluation](direct.md#what-a-trial-keeps).

### Decisions and checkpoints

A task may also say when things happened, beside its score. The trial's result then shows a line for
each, in the job's **Trials** table and in the verifier's output:

```text
decisions: 5 correct, 1 wrong, 3 late, 2 missed
checkpoints: 3 of 5 reached
```

- **Decisions** are the moments the task demanded a reaction, each with the window in which acting
  was right: `correct` is the right action inside it, `late` the right action after it, `wrong`
  another action, `missed` no action. This tells an answer that was right but too late from a wrong
  one.
- **Checkpoints** are the task's steps, with the time each was reached.

They change neither the score nor the outcome. The [report](reference.md#decisions-and-checkpoints)
adds the grades up over the tasks that give them. The checkpoints of a
[task folder](#run-tasks-by-their-folders) are its sentences and goals; it grades no decisions. A task of an
installed package returns both from `evaluate_snapshot`, as two optional keys, times in world seconds:

```python
return {
    "resolved": False,
    "evaluation_version": 1,
    "decisions": [
        {"id": "send", "opens_at_s": 130, "closes_at_s": 240, "acted_at_s": 245.5, "grade": "late"},
    ],
    "checkpoints": [
        {"id": "sent", "reached_at_s": 245.5},
        {"id": "signed", "reached_at_s": None},
    ],
}
```

The task grades. tide checks the form, and that the grade agrees with the times: `acted_at_s` is
`None` for `missed` alone, inside the window for `correct` and not before its end for `late`. A
malformed entry makes the run invalid as an evaluator failure. When what the task records cannot
tell two grades apart, leave the moment out.

### Progress

A task's progress says how far an episode got, from 0, where it starts, to 1, the goal. It tells
apart agents that solve little. `tide report` prints it beside Pass@1, and `tide view` shows
it for a trial and a job. It never changes the score or the outcome. For a task folder it is the
share of the sentences done, one with goals counted goal by goal, and that is the [score](direct.md#the-score).

| The task | Its progress |
| --- | --- |
| Returns `progress` from `evaluate_snapshot` | That number, 0 to 1; or none, when it returns `None` |
| Returns `checkpoints` | The share of them reached; 1 when the task was solved |
| Is a browser game | (best score − first score) ÷ (target − first score) |
| Anything else | None |

- An average is over the tasks that have a progress and says how many they are: `41.3% (5 of 8)`.
  Where a task has none, the report's `progress` is `null` and `progress_missing` says why. An errored
  trial of `tide run` has none either, though Pass@1 counts it as unsolved.
- A lost life or a score that falls again takes nothing away: the best score counts.
- An unsolved task can reach 1: it took every step and broke a rule.

For a task of an installed package:

- Return `"progress": None` when the target is an outcome and no score to climb, such as winning a
  match, and return it when the task was solved too. Else only its solved trials would count.
- Make a checkpoint of what the agent has to do. "Nothing else was changed" is no step: an agent that
  does nothing would get it.

## Repeats

Real-time runs vary: the same agent can solve a task in one trial and miss it in the next. `-k N`
runs every task of the job N times, and `tide report` then reports each task over its N trials.

All N trials of a task use the same [task seed](reference.md#task-seed), the job's `--seed`, so
they start from the same task content. What differs between them is the agent's sampling and the
timing: the latency of the model and the network, and the load of the machine. Repeats measure how
reliably the agent solves these instances of the tasks. They do not measure how it does on other
instances; for that, run a job [per seed](#several-seeds).

The command prints a summary, and the report has:

| Over | Fields |
| --- | --- |
| A task | Its trials, each with its outcome and [how it ended](#how-a-trial-ended), `solved_trials`, `solve_rate`, `solved_every_trial` and `progress`, the mean over the trials that have one |
| A category, and the bench | `success_rate`, which is Pass@1; `solved_every_trial_rate`, which is Pass^N, the share of tasks solved in all N trials; and `success_rate_spread` |

`success_rate_spread` is the standard error of the mean over tasks: the sample standard deviation
of the tasks' own Pass@1, divided by the square root of the number of tasks. It says how far the
mean would move with other tasks of the same kind, so more tasks narrow it and more trials of
tasks that always or never succeed do not. A single task has none (`null`).

- An `error` counts as an unsolved trial. The counts of outcomes and the usage and cost cover all
  trials.
- A task with fewer than N trials that count leaves the job incomplete, without a success rate. The
  report lists what became of the others.
- `tide view` shows a task's trials side by side, one square each.
- The leaderboard takes three trials of every task: `-k 3`
  ([submit](https://github.com/RealtimeAgents/Realtime-Bench/blob/main/docs/submit.md)).

## Several seeds

Another [task seed](reference.md#task-seed) gives other instances of the tasks. Run one job per seed,
then report them together:

```bash
for seed in 1 2 3; do
  uv run tide run --bench realtime-bench --agent $AGENT -k 3 --seed $seed --job-name seed-$seed
done
uv run tide report jobs/seed-1 jobs/seed-2 \
  jobs/seed-3 --output seeds.json
```

The report shows each task's solved trials at each seed, and for a category and the bench the solve
rate of each seed, their mean, and two spreads:

| Field | The standard deviation of one seed's Pass@1 |
| --- | --- |
| `seed_spread` | From seed to seed, as measured |
| `repeat_spread` | That the seed's N trials per task would give by themselves, if every seed were equally hard |

When the two are close, the seeds are not shown to differ. With one trial per task and seed there is
no `repeat_spread`, and `seed_spread` contains what changes from run to run.

- The jobs may differ in their seed only. Two jobs of one seed, or jobs with another agent card,
  bench, tide version, `-k` or run setting are refused, and the message names what differs.
- A task marked `*` (`takes_seed: false`) does not take the job's seed: it plays the same content every
  time, so its seeds are repeats. tide knows it from the task, whose `applied_seed` is then `None` or
  the seed it always plays. It cannot find a task that says it applied the seed and did not.

## Several tempos

`tide report` over jobs that differ in their [tempo](#change-the-worlds-speed) only says how fast a
world the agent keeps up with. Run one job per tempo, each with `-k 3`, then report them together:

```bash
uv run tide report jobs/tempo-0.5 jobs/tempo-1 \
  jobs/tempo-2 --output tempos.json
```

- **Sustained tempo.** A task's is the highest tempo at which the agent solved it in every trial, having
  solved it in every trial at each lower tempo too. A task solved at 2× but not at 1× does not sustain
  2×. `none`: it was not solved in every trial at the lowest tempo.
- **A world that could not keep up.** A trial that ended in `tempo_not_sustained` measured the machine.
  It is left out, and a tempo without another trial shows `not measured`. The sustained tempo stops
  below a tempo that lacks a trial this way, even when a higher one was solved: `>= 1` says that 1 is
  sustained and the next tempo was not measured well enough to tell; `unknown` says so of the lowest.
  The job's own report still counts the trial as unsolved.
- **Pass@1.** Those of a category and the bench are over the tasks measured at every tempo, so that
  every tempo's rate is of the same tasks; `measured` says how many they are.
- **What is refused.** Every job needs a tempo of its own: a job without one, on the native wall clock,
  is not one at tempo 1. Jobs that differ in anything else, the seed included, are refused too.

## Check usage

- Only the output tokens the agent reported count. A count it did not report stays unknown,
  never 0.

A turn-based trial's `run_summary.json` keeps two totals of the output tokens the agent reported:
`token_accounting` for the results the episode settled, and `spend_accounting` with the results the
agent handed back late for decisions tide gave up on.

The agent may also write its usage to `agent/usage.jsonl` in the episode's directory: one line per
call of its model, with its output and input tokens and its cost in US dollars. The runner reads the file
after the episode into the summary's `usage` section, and the report adds the sections up for each
group. The file decides nothing of the run: without it the usage is unknown, and a broken one makes
only the `usage` section invalid. A [cost limit](#limit-the-actions-or-the-cost) reads the total
sent with each action instead. Claude Code writes no such file.

`tide view` shows a trial's output tokens and cost when the usage file makes them complete. The
fields are in [usage fields](reference.md#usage-fields), and those a run writes for the
leaderboard and other readers in [result fields](reference.md#result-fields).

## Streaming runs

A streaming run (`--interaction-mode streaming`) takes the agent's actions as they arrive, on the
wall clock. It needs an agent that plays through the interface's
[streaming rules](connect_an_agent.md#streaming). An agent [connected through MCP](#connect-an-agent-through-mcp) can, such as Claude Code:

```bash
uv run tide run --bench realtime-bench --interaction-mode streaming --agent ../tide/examples/claude_code.yaml --model MODEL
```

A streaming run is reported separately from turn-based runs; the runs the leaderboard takes are in
[submit](https://github.com/RealtimeAgents/Realtime-Bench/blob/main/docs/submit.md).

A streaming trial's `run_summary.json`, and each streaming group of its `report.json`, carry a
`streaming` section:

- the frames captured, pushed to the agent's side of the interface and dropped (and why), and those the
  agent's looks took: how many, how many a second, and how old each was when it was handed over
- the actions that arrived, the age of the frame each one named and what became of each
- the replies started and given up

The episode trace records each frame and action on its own: a frame's capture and push under its
observation id.

The fields that differ are in [streaming fields](reference.md#streaming-fields).
