# Reference

The options of the commands that run and report, and every result field of a run. Each command's `--help` lists its own.
For the steps, see [running evaluations](evaluation.md).

## Run options

| Option | Use |
| --- | --- |
| `--bench NAME` | [The set of tasks](evaluation.md#choose-the-tasks): an installed one, such as `realtime-bench`, or a folder of tasks, by its path or its name in `temp/`. `realtime-bench@1.5` refuses to run unless that version is installed. |
| `--task TASK` | A task of the bench, or a pattern such as `'rt_*'` (default: all of them). Without `--bench`, [a task's folder or a folder of them](evaluation.md#run-tasks-by-their-folders), or the name of one that comes with tide: `youtube`, `tea`. Repeat it for more. `tide serve`, `tide human` and `tide check` take a task's name or its folder. |
| `--language en` | What the user speaks in tasks given by their folders, two small letters (default: each task's own); a task that [does not have it](write_a_task.md#a-second-language) is refused before anything starts. |
| `--agent AGENT`, `-a` | Who plays: [your own agent](evaluation.md#run-an-agent), by its folder or the `agent.yaml` in it, or a [finished product](direct.md) with [options of its own](#options-of-a-product), by its name or its folder. `tide list` shows those that come with tide. At most once. |
| `--model MODEL`, `-m` | The model it plays with, in place of its own. By itself: [Lighten plays it](direct.md#a-model-by-its-name). |
| `--effort high` | How much that model is to think, of an agent that connects and whose command takes `{effort}` (default: its own) |
| `-c FILE` | [The run in a file](evaluation.md#a-run-in-a-file): Harbor's form, and under `tide:` the options that Harbor has no place for. What is typed goes before it. The `config.json` of a job's results plays that job again. |
| `-k N` | Run every task N times (default: 1), all with the same task seed; see [repeats](evaluation.md#repeats). |
| `--duration-minutes 5` | Scored time limit per task in minutes (default: 5). |
| `--fps 1` / `--seed 42` | Environment frame rate and [task seed](#task-seed) (defaults shown; [10 in task folders](evaluation.md#pace-of-task-folders), turn by turn). |
| `--model-input-fps 1` | Frames per second fed to the agent, at most `fps`; `tokens_per_frame` counts these frames (default: `fps`). |
| `--interaction-mode turn_based` | `turn_based` (default): one decision at a time. `streaming`: actions at any time, on the wall clock, for an agent that plays under streaming rules; reported separately ([streaming runs](evaluation.md#streaming-runs)). |
| `--clock wall` | `wall` (default) or `token`; see [clocks](evaluation.md#choose-a-clock). |
| `--tokens-per-frame 64` | Token clock only: how many output tokens a frame lasts, or `unlimited` (its default), which pauses the world while the agent thinks. |
| `--tempo 2` | World seconds per real second, on the wall clock only (default: none, the world runs by itself); see [the world's speed](evaluation.md#change-the-worlds-speed). |
| `--action-delay-s 1` | World seconds every action takes effect later, on the wall clock only (default: none); see [delay every action](evaluation.md#delay-every-action). |
| `--actions-per-turn 5` | Most actions a turn-based decision may have (default: none, one action; [100 in task folders](evaluation.md#pace-of-task-folders)); see [several actions in one turn](evaluation.md#several-actions-in-one-turn). |
| `--frames-per-look 4` | Frames a turn-based look gives at most, 2 to 10: the current one and the environment frames before it (default: none, the current one alone); see [several frames per look](evaluation.md#give-several-frames-per-look). |
| `--max-actions 100` / `--max-cost-usd 0.5` | End the episode after this many actions, or once the agent reports it has spent this many US dollars (default: no limit); see [limit the actions or the cost](evaluation.md#limit-the-actions-or-the-cost). |
| `--max-job-cost-usd 20` | Start no more trials once those of the job have cost this many US dollars together, or `unlimited` (default: no cap, on a resume the job's own); also an option of `tide resume`; see [cap the cost of a job](evaluation.md#cap-the-cost-of-a-job). |
| `--ae NAME=VALUE` | A variable for the agent's environment, such as its key, whose value the results do not show. Repeat it for more. |
| `--ek lane=2` | Run on this [lane](evaluation.md#run-jobs-in-parallel) alone, instead of any free one. |
| `--env mac:HOST`, `-e` | The desktop's computer: [a macOS virtual machine](evaluation.md#on-a-mac) on the Mac that SSH knows as HOST, or `linux` (default: this computer, with its own system). [On a Mac](direct.md#on-the-mac-itself) `mac` alone is that Mac, and `linux` is refused. On Linux `mac` alone is the one that `TIDE_MAC=HOST` in the environment names, and `windows` is [a virtual machine with Windows](direct.md#on-windows) on this computer, for finished products. [Tasks for other systems](evaluation.md#choose-the-tasks) are left out. Every command that plays or makes an image takes it. |
| `-n N` | Run N trials at a time (default: 1). |
| `--job-name NAME` | Name the job's results directory (default: the time). |
| `--jobs-dir DIR` | Put the job's directory in DIR (default: `jobs`). |
| `--print-config` | Show the resolved Harbor configuration without running. |
| `--max-retries N`, `-r` | How often a trial that broke through no fault of who played is played again (default: 1) |
| `--agent-timeout-multiplier 2` | So many times as long until a trial that hangs is stopped |
| `--env-file FILE` | A file of `NAME=value` lines for the environment, such as a key |
| `--plugin module:Class`, `--pk` | A Harbor plugin of your own, and its options, each as `module:Class.NAME=VALUE` |
| `--quiet`, `-q` / `--debug` | Show no progress / log more to `job.log` |

What is not in this table is refused. [Harbor](https://github.com/harbor-framework/harbor), which runs the jobs, records
the resolved configuration in the job directory as `config.json`. The job's cost cap is not in it but in
`job_cost.json`, with what the job has spent and how many trials were not started.

The model and how the agent plays it are [the card's](evaluation.md#run-another-agent).

## `tide human` options

`tide human` runs one episode that a person plays
([play a task yourself](evaluation.md#play-a-task-yourself)).

| Option | Meaning |
| --- | --- |
| `--task TASK` | The task's name, as `tide list` or its bench has it, or its folder; required |
| `--env mac:HOST` | Play a task's folder [on the Mac you sit at](direct.md#play-a-task-yourself) (default: this computer) |
| `--player NAME` | A name for the player, in the run's card as `settings.player`. On a Mac this and `--language` are the only ones of the following |
| `--bench NAME` | The bench that the task is of, as for `tide run` |
| `--duration-minutes N` | The scored time limit in minutes (default: 5) |
| `--seed N` | The [task seed](#task-seed) (default: 42) |
| `--language en` | The language in which a task's folder [says its sentences](write_a_task.md#a-second-language) (default: the task's own) |
| `--tempo N` | World seconds per real second (default: none, the world runs by itself) |

## `tide serve` options

`tide serve` runs an episode for each task and prints its address and token, for an agent you start
yourself ([connect an agent](connect_an_agent.md#start-from-an-example)). Each episode has a lane of its own.

| Option | Meaning |
| --- | --- |
| `--task TASK` | The task's name, its folder or a folder of tasks; required. Repeat it for more episodes |
| `--agent AGENT` | Your agent, by its folder or its `agent.yaml`; required. Its `command` is not used |
| `--bench NAME` | The bench that the tasks are of, as for `tide run` |
| `--fps N`, `--duration-minutes N`, `--tempo N` and so on | Every [run option](#run-options) that `tide run` takes, with the same defaults |

## Options of a product

A [finished product](direct.md) plays in a virtual machine on a Mac, in one with Windows, or in the Linux sandbox. Of the
[run options](#run-options) it takes `--bench`, `--task`, `--language`, `--env`, `--seed`, `-k`,
`-n`, `--job-name`, `--jobs-dir`, `--print-config` and Harbor's, and beside them:

| Option | Meaning |
| --- | --- |
| `--account NAME` | An account of the accounts file (default: the one that the file names under `default`) |
| `--accounts FILE` | The accounts file (default: `accounts.yaml` in the folder you run tide in) |
| `--model MODEL` | The model, as the account names it (default: the product's for that type of account; [a server of your own](direct.md#a-model-on-your-own-server) has none). Without `--agent` [Lighten plays it](direct.md#a-model-by-its-name) |
| `--simulated-user KIND` | Who answers in the user's place [when the product asks for a confirmation](direct.md#when-a-product-asks-first): `always-yes`, `model`, [`informed`, `fixed`](write_a_task.md#a-user-who-can-be-asked), or a class of yours as `module:Class` (default: each task's own) |
| `--image NAME` | On a Mac or Windows: another image than the product's own (default: `tide-` and the product's name). It has to be made from the same product |
| `--speech` | On a Mac: [say the sentences aloud](direct.md#say-it-aloud) |
| `--vnc` | On a Mac or Windows: let the screen be watched from the computer the virtual machine runs on; the address is printed |
| `--shared-network` | On Linux: this computer's network in place of [one of its own](direct.md#on-linux) |

## `tide setup` options

`tide setup` alone downloads nothing: it lists what `--env` can name on this computer, and how large each is. With
`--env linux` it makes the images of the installed tasks; every run keeps them up to date by itself. For a Mac or Windows
it makes the image that all products start from there, if there is none yet.

| Option | Meaning |
| --- | --- |
| `--agent PRODUCT` | Make the image of this product, too: its folder, or the name of one that comes with tide |
| `--env NAME` | Required. The desktop to set up: `linux` or [`windows`](direct.md#on-windows) on this computer, `mac` on this Mac, or `mac:HOST` on another Mac, as SSH knows it |
| `--app FOLDER` | On a Mac or Windows: an [application](direct.md#add-an-application) to put on the common image, beside those tide has. Repeat it for more |
| `--rebuild` | Make the product's image anew. Without it one that is there stays: on a Mac and Windows the command then ends with an error, on Linux it is made anew only when what it is made from has changed |
| `--rebuild-base` | On a Mac or Windows: make the common image anew, with the applications tide has and those of `--app` |

## `tide view` options

`tide view FOLDER` shows the jobs in a folder [in the browser](evaluation.md#view-results) (default:
`jobs`).

| Option | Meaning |
| --- | --- |
| `--port PORT`, `-p PORT` | A port, or a range to take a free one from (default: `8080-8089`) |
| `--host ADDRESS` | The address to serve on (default: `127.0.0.1`); `0.0.0.0` lets other computers in. There is no password: whoever reaches it can see the jobs. Starting and deleting jobs is then switched off |

## `tide resume` options

`tide resume JOB` plays what is missing of a job, given by its directory: the trials that were
[not played](evaluation.md#view-results), those that were stopped, and those that broke through no fault of who played.
What it plays again takes the old one's place.

| Option | Meaning |
| --- | --- |
| `--filter-error-type ERROR`, `-f ERROR` | Of the trials that ended with an error, play these alone again, such as `RuntimeError`. Repeat it for more (default: `CancelledError`, which an interrupted trial has, `EpisodeBroken` and `GuestError`) |
| `--max-job-cost-usd 20` | Another [cap on the cost](evaluation.md#cap-the-cost-of-a-job) of the whole job, or `unlimited` (default: the one it had) |

## `tide pack`, `tide verify` and `tide upload` options

`tide pack JOB` puts the episodes of an agent into [a package to hand in](package.md). Give several jobs of
the same agent for several runs. `tide verify PACKAGE` adds up a package, its archive or its folder, again, and ends
with 1 when something does not fit. `tide upload PACKAGE` [hands its archive in](package.md#hand-it-in).

| Option | Meaning |
| --- | --- |
| `--output DIR` | `tide pack`: the folder the package and its archive are written to (default: `packages`) |
| `--tasks DIR` | `tide verify`: the folder of the tasks it must have played, all of them in each run. |

## Environment variables

They are read from the shell. None has to be set.

| Variable | What it does |
| --- | --- |
| `TIDE_MAC` | The Mac that `--env mac` is, from a computer that is none |
| `TIDE_REGISTER`, `TIDE_UPLOAD_URL`, `TIDE_UPLOAD_TOKEN` | Where [records of episodes](package.md#what-is-registered-when-an-episode-ends) and [packages](package.md#hand-it-in) go |
| `HARBOR_TELEMETRY` | `1`: Harbor sends its usage telemetry |
| `SANDBOX_GRAPHICS_MODE` | `gpu`: the Linux sandbox draws with the computer's NVIDIA card, as WebGL games need (default: `cpu`) |
| `SCREEN_RECORDING_ENCODER` | `gpu`: that card encodes the film, too (default: `cpu`) |
| `MESA_D3D12_DEFAULT_ADAPTER_NAME` | In WSL2, the card to draw with, by a part of its name (default: `NVIDIA`) |
| `SANDBOX_IMAGE` | An image of the Linux sandbox to use in place of the one that `tide setup` makes |
| `TIDE_CHROME_DEB_URL` | Another address to fetch Chrome from when the sandbox's image is made |
| `STREAM_ABANDONED_DRAIN_S` | Seconds to wait for a decision that the end of the episode gave up on (default: 30) |
| `STREAM_OBSERVATION_FREEZE_N` | So many frames that are the same make a stream that has stopped (default: 3) |
| `STREAM_PROVIDER_WATCHDOG_S` | Seconds without a word from the agent after which a run on the token clock ends; 0 for never (default: 300) |

## Task categories

A task's `category` in `task.toml` is one of `browser_game` (a game played in Chrome), `realtime`
(a web task in Chrome) and `desktop` (an application on a real desktop; see
[Desktop tasks](evaluation.md#desktop-tasks)). The agent reads it on its
[task sheet](connect_an_agent.md#the-task-sheet). A task folder names none. One whose
own page is all there is on the desktop is `realtime`, or with `keys` `browser_game`, and any other `desktop`.

## Task seed

`--seed 123` selects the task's random seed (unsigned 32-bit, default 42). It fixes task content,
not timing or provider sampling, and is part of the runtime hash. To report over seeds, see
[several seeds](evaluation.md#several-seeds).

## Result fields

What a run writes for those who read its results: the leaderboard, the results site and other
tools. Each episode's directory (`temp/<time>/<name>-<version>-<id>/<task>/`, whose results a Harbor
trial copies to its `agent/benchmark/`) holds `run_summary.json`; `tide report` adds a job's episodes up
into one report.

`verifier/evaluation.json` of a trial begins with `schema_version`, now `1`. It is the version of all the files that
tide keeps of a trial, this one, `events.jsonl` and `usage.jsonl`; without it they are from before tide's first
release. An older tide does not guess at files of a higher version: it says that they need a newer one.

### Run summary

| Field | Meaning |
| --- | --- |
| `agent_card` | The agent's [card](evaluation.md#run-another-agent), whole, as the run recorded it |
| `agent_id` | `sha256:` and the hash of the whole card: two runs share it only when every field of their cards is the same |
| `agent_name` | The card's name and version, and its main model (the one with `role: main`, else the first) with its reasoning effort |
| `task_id`, `public_category` | The task and its category in the bench |
| `bench`, `bench_version`, `bench_hash`, `harness_version`, `harness_hash` | The bench, as `--bench` names it, and tide's release the run used; a version ending in `+dev` is not a release. The bench's are `null` for a task folder |
| `options` | The [run options](#run-options), whole: each by its name with `_` in place of `-`, `null` where one is off. Runs are compared by it |
| `clock_mode`, `tokens_per_frame`, `fps`, `model_input_fps`, `interaction_mode`, `max_minutes`, `seed` | The same one by one, the clock and the time limit under other names; `tokens_per_frame` is `null` on the wall clock and for `unlimited` |
| `language`, `tempo`, `action_delay_s`, `actions_per_turn`, `frames_per_look`, `max_actions`, `max_cost_usd` | Likewise, each only in a run that sets it. With a [tempo](evaluation.md#change-the-worlds-speed) the times of the run's frames, actions and end are world seconds; `active_wall_time_s`, `total_run_time_s`, model latencies and every `*_unix_s` stay real. With [several frames per look](evaluation.md#give-several-frames-per-look) the earlier ones are `frames/frame_N_earlier_K.jpeg` beside the decision's own `frame_N.jpeg` |
| `pacer` | How the world kept its tempo, only in a run that sets one: `measured_tempo`, the world seconds reached over the real seconds they took; `lag_s`, how far the world was behind; `steps` and `step_cost_s`, its advances and the real seconds each took. A desktop application is not advanced: `app` stands in for the last three, as `app_clock` below |
| `app_clock` | How a [desktop application](evaluation.md#desktop-tasks-on-the-other-clocks) kept the time of its own clock, only in its runs on the token and pause clocks: `world_s`, its clock's seconds up to the last check; `app_s`, how far it got in them by its own count, and `app_s_per_world_s`, their ratio; `apart_s`, how far apart the two were at the `checks`; `real_timers`, its processes that had set a timer of the operating system's, [which comes in real time](evaluation.md#desktop-tasks-on-the-other-clocks) |
| `action_lists` | The lists of actions the agent submitted, only in a run with one: `decisions`, `actions`, `actions_per_list`, and `by_status`, how many of the actions ended with each status |
| `user_messages` | What the user said in the middle of the task, only for a [task whose user speaks](evaluation.md#tasks-whose-user-speaks): each message's `text`, when it was said and first received (`said_at_s`, `received_at_s`, in world seconds) and the `decision` whose frame brought it; `null` where that did not happen, and `decision` in a streaming run |
| `played_by` | `human`; only in a run [a person played](evaluation.md#play-a-task-yourself). `agent_name` is then `human 1`, and `agent_card.settings.player` the name they gave |
| `human_input` | What the person did, only in such a run: `actions`, the presses of a key or a button and the turns of the wheel (`key_down`, `mouse_down`, `scroll`); `refused`, those the task's rules kept out, which are not in the others; `first_action_at_s`, the first one's time in world seconds; `artifact`, the file with them all, one a line: `at_s`, `type`, `parameters`, and `refused` with the reason |
| `run_status`, `invalid_run` | `scored`, or `invalid` with the failure the run is invalid for |
| `solved`, `outcome`, `error_reason` | Whether the task was solved, and `pass`, `fail`, `error` or, in a task of an installed bench, `timeout` ([view results](evaluation.md#view-results)) |
| `stop_reason` | How the episode stopped: the task's own reason, `time_limit` (`tick_limit` on the token and pause clocks), `action_limit`, `cost_limit`, or `invalid_run` |
| `decisions`, `actions_executed`, `actions_failed` | The decisions the agent made and the actions that ran or failed |
| `world_time_s`, `total_run_time_s` | The world's time when the episode ended, and the run's real seconds, set-up included |
| `verification` | The task's evaluation of the frozen final state; a game's has `score_best` and `target`, and any task's may have [`progress`](evaluation.md#progress), and [`decisions` and `checkpoints`](#decisions-and-checkpoints). A task folder's has `reward`, the share of its sentences done, and [what became of each](direct.md#what-a-trial-keeps) |
| `applied_seed` | The seed the task reports it applied; `null`, or another than `seed`, when it does not take the seed |
| `usage` | The agent's usage file, read after the episode ([usage fields](#usage-fields)) |
| `streaming` | A streaming episode only ([streaming fields](#streaming-fields)) |

### Report

`tide report JOB` shows how a job went and ends with its [scores](evaluation.md#the-scores); `--output FILE` writes its
report to a file.
With several jobs it is one [report over seeds](#report-over-seeds) or [over tempos](#report-over-tempos), and
for jobs of task folders one [over products](#report-over-products).

| Field | Meaning |
| --- | --- |
| `schema` | `tide-report-v1` |
| `evaluation` | `self_reported`, or `maintainer_private` for a maintainer's official report |
| `bench`, `bench_version`, `bench_hash`, `harness_version`, `harness_hash` | As in the run summary, the same for every trial of the job |
| `options` | The run options of every trial, as in the run summary: a job mixes no two values of one |
| `fps`, `model_input_fps`, `interaction_mode`, `duration_minutes`, `clock`, `tokens_per_frame`, `seed` | The same one by one; `tokens_per_frame` only on the token clock |
| `tempo`, `action_delay_s`, `actions_per_turn`, `frames_per_look`, `max_actions`, `max_cost_usd` | Likewise, each only in a job that sets it. A tempo of 1 is not the native wall clock, which has none |
| `agent_id`, `agent_name`, `agent_card` | The agent, as each trial recorded it; a job takes one |
| `mode` | Always `default` |
| `integration_hash`, `system_configuration_sha256` | Hashes of the agent and of its card, which every run of a submission must share |
| `runtime_config_hashes` | The hashes of the episodes' runtime settings |
| `complete`, `expected`, `scored` | Whether every task of the bench has a trial that counts, and how many tasks there are and have one |
| `not_counted` | How many trials do not count, by [why](evaluation.md#view-results): `invalid`, `interrupted`, `not_finished`, `missing` |
| `broke` | Only for finished products and `tide human`, and when there are any: the trials that [broke through no fault of who played](direct.md#what-counts-against-the-product), which count as 0, each with its name and the reason |
| `job_cost_cap` | Why trials are missing when the [cap on the job's cost](evaluation.md#cap-the-cost-of-a-job) kept them from starting: `max_job_cost_usd`, `spent_usd` and `trials_not_started`; only then |
| `outcomes`, `success_rate` | The count of each outcome among the trials that count, and Pass@1, the passes over all tasks, only when complete |
| `progress` | [How far the agent got](evaluation.md#progress): `mean`, over the `tasks` that have a progress, of `of_tasks`; `mean` only when complete |
| `categories` | The same by category |
| `usage` | The usage of every trial added up, whether it counts or not ([usage fields](#usage-fields)) |
| `graded_decisions` | The grades added up, only when a task gives them ([decisions and checkpoints](#decisions-and-checkpoints)) |
| `diagnostics` | A line for each trial that does not count, with its name and the reason; not in a maintainer's report |
| `tasks` | Each task's `task_id`, and as [its folder says it](write_a_task.md#who-made-it) `task_name`, `task_version` and `task_authors`, each `null` when it does not; its `trial`, the name of its directory, `status` (`scored`, `error`, or a state of `not_counted`), `solved` and `outcome` (both `null` when the trial does not count), `ended`, [how it ended](evaluation.md#how-a-trial-ended) (`null` when that is not known or the trial does not count), `error_reason` and `progress`, with `progress_missing`, why it has none, and `machine`, [how the machine fared](evaluation.md#a-computer-that-is-too-busy), when tide saw it; not in a maintainer's report |

The report of a job of task folders, of [a finished product](direct.md) or of
[`tide run`](evaluation.md#run-tasks-by-their-folders), has the schema `tide-folders-report-v1`, the product
or the agent under `agent_name` and `agent_card`, its `input` (or for a person who played `played_by`), the
`language` that was asked for (`null`: each task's own), and of the fields above those from `complete` to
`progress`, `diagnostics` and `tasks`. Its tasks are those of the command, and `progress` is their
[score](direct.md#the-score). One of `tide run` also has `options`, without `duration_minutes`, which each
task sets, `harness_version`, `harness_hash` and `usage`.

The report of a job that ran each task N > 1 times ([repeats](evaluation.md#repeats)) counts trials
in `complete`, `expected`, `scored`, `outcomes`, `passed`, `success_rate`, `usage`, whose
`..._tasks` fields count trials too, and the `tasks` of `graded_decisions`, and differs in:

| Field | Meaning |
| --- | --- |
| `trials_per_task` | N, from the job's configuration; only in such a report |
| `task_count` | How many tasks the bench has, and in each of `categories` the category |
| `solved_every_trial_rate` | Pass^N, the share of tasks solved in all N trials, for the bench and each category; `null` while a trial is missing or does not count |
| `success_rate_spread`, `spread_method` | The standard error of `success_rate` over tasks, for the bench and each category, and the method in words; `null` for a single task or while a trial is missing or does not count |
| `tasks` | Each task's name, version and authors as above, its `solved_trials`, `solve_rate` and `solved_every_trial` (both `null` while a trial is missing or does not count), its `progress`, the mean over its trials that have one, and its `trials`: each one's directory name (`trial`; `null` for a missing one), `status`, `solved`, `outcome`, `ended`, `error_reason` and `progress` |

### Report over seeds

The report of several jobs that differ in their task seed only ([several
seeds](evaluation.md#several-seeds)):

| Field | Meaning |
| --- | --- |
| `schema` | `tide-seeds-report-v1` |
| `over` | `seed`, the setting the jobs differ in |
| `seeds`, `trials_per_task` | The jobs' seeds, ascending, and their `-k` |
| `jobs` | Each job's directory name (`job`) and its whole report, in the order of `seeds` |
| `success_rates`, `success_rate` | Pass@1 at each seed, and their mean, for the bench and each of `categories`; `null` while a trial is missing or does not count |
| `seed_spread`, `repeat_spread`, `spread_method` | The two spreads, for the bench, each category and each task, and the method in words; `repeat_spread` is `null` with one trial per task |
| `progress` | As in a job's report, a task's being the mean over the seeds that have one |
| `tasks` | Each task's `solved_trials` and `solve_rates` at each seed, `solve_rate`, and `takes_seed`: whether its scored trials report that they applied their job's seed, `null` without a scored trial |

### Report over tempos

The report of several jobs that differ in their world tempo only ([several
tempos](evaluation.md#several-tempos)). `trials_per_task` and `jobs` are as over seeds, and:

| Field | Meaning |
| --- | --- |
| `schema`, `over` | `tide-tempos-report-v1`; `tempo` |
| `tempos` | The jobs' tempos, ascending |
| `success_rates`, `measured_tasks` | Pass@1 at each tempo, over the tasks whose every trial measured the agent at every tempo, and how many they are, for the bench and each of `categories`; the rates are `null` while a trial is missing or does not count |
| `tasks` | Each task's `solved_trials` of its `measured_trials` at each tempo, their `solve_rates`, its `sustained_tempo`, and its `undecided_tempo`, the tempo it stopped below because not all its trials were measured there and none failed. Both `null`: not solved in every trial at the lowest tempo |

### Report over products

The report of several jobs of the same task folders: of finished products, of agents that connect, or a person's on a Mac
([compare products](direct.md#compare-products)):

| Field | Meaning |
| --- | --- |
| `schema` | `tide-products-report-v1` |
| `complete` | Whether every trial of the jobs counts. The shares are over those that do |
| `products` | A row for each product: `name`, `version`, `model`, `settings` and `agent_id` from its card, its `input` and, for one that ran on Linux or Windows, `system`, or the run `options` for an agent of `tide run`, with its `machine` where that was not the Linux sandbox (`mac`), or `played_by` for a person, the `language` that was asked for (`null`: each task's own), and the `jobs` that are added up in it. The typed ones come first, then those that were spoken to, then the agents of `tide run`, then people; and in each of these groups those in their own language first |
| | `expected`, `scored` and `progress` as in a job's report, `progress.mean` being `null` for a product that lacks a task; `solved_every_trial`, in how many tasks each trial was solved |
| | `used`: the `input_tokens`, `output_tokens` and `cost_usd` of the mean trial, each when it is known of all of them |
| `tasks` | For each task lists with one entry a product, in the order of `products`: `progress`, the mean share of the sentences done; `trials`, that of each trial; `ended`, how many ended in [each way](evaluation.md#how-a-trial-ended), without the task's own words, such as `{"time limit": 2, "task over": 1}`; `clicks` and `keys`, the median of how often a button and a key went down; `first_action_s`, the median, over the sentences of all trials, of the seconds to the first of these, all three `null` for an agent of `tide run`; and `steps` |
| `steps` of a task | For each sentence (`id`, `text`), or each goal of one, the same lists: `trials`, in how many it had to be done; `done`, in how many it was; and `took_s`, the median of the seconds that took |
| `jobs` | Each job's directory name (`job`) and its whole report, which names the trials that do not count |

A product none of whose trials in a job got to the first sentence has a row for that job alone, without a
version, as nothing recorded it.

### Decisions and checkpoints

A task's evaluation may grade the moments that demanded a reaction and time its steps
([what they mean](evaluation.md#decisions-and-checkpoints)). Times are world seconds. Nothing below
appears for a task that gives none.

| Where | Field | Meaning |
| --- | --- | --- |
| `verification` in the run summary, `evaluation.json` | `decisions` | As the task gave them: `id`, `opens_at_s`, `closes_at_s`, `acted_at_s` (`null` when it did not act) and `grade` (`correct`, `wrong`, `late` or `missed`) |
| | `checkpoints` | As the task gave them, in its order: `id` and `reached_at_s` (`null` when not reached) |
| A task's row of a run root's `report.json` | `graded_decisions` | `grades`, the count of each grade, and `reaction_s`, for each decision acted on, `acted_at_s` − `opens_at_s`; the row's `decisions` is the number of decisions the agent made |
| | `checkpoints` | `reached`, `total`, and `reached_at_s`, the time of each one reached |
| A group of `report.json`, and a job's report | `graded_decisions` | `tasks`, how many scored tasks grade their decisions, and `grades`, summed over them |
| The trial's `verifier/evaluation.json` | `timed_results` | The lines `tide view` shows |

## Usage fields

tide sees the output tokens the agent reports with each result: the decision's, reasoning included,
summed over its model requests. A turn-based trial's `run_summary.json` keeps two totals of them:

| Total | Fields | Counts |
| --- | --- | --- |
| Settled results | `token_usage`, `token_accounting` | Each result the episode settled, and each decision tide gave up on before its result came, at the time limit or at the limit for one decision. The second kind has no count, which leaves the totals incomplete. |
| Every result | `spend_accounting` | The same, except that a decision given up on counts the result the agent handed back late, if one came all the same. |

A decision given up on because the task ended or the run was invalidated is not in the settled
total. `spend_accounting` counts it only if the agent handed its result back all the same. Either way
the agent may have spent tokens on it: its usage file (below) has them if it wrote the decision's
line.

`spend_accounting` holds:

| Field | Meaning |
| --- | --- |
| `responses` | Results counted; `given_up_responses` of them are results handed back late |
| `tokens` | The output tokens the agent reported, with `total`, `known_total` and `complete` |

### The agent's usage file

An agent that wants its tokens and cost in the results writes `agent/usage.jsonl`, a line for each call of its model
in the words that [every trial's calls](package.md#usagejsonl) have, whoever counted them:

```json
{"action_id": "a7", "at": "2026-12-29T13:00:02Z", "model": "openai/gpt-6.1-terra", "input_tokens": 7908, "output_tokens": 42, "cost_usd": 0.0031}
```

| Field | Meaning |
| --- | --- |
| `action_id` | The id of the action the call came to, as the agent submitted it. Several calls may come to one action, and a call to none |
| `at` | When it began, in ISO 8601 with a time zone |
| `model`, `model_answered`, `effort` | The model that was asked, the name the one that answered gave itself, and how much it was to think. Without `model` it is the main one of the card |
| `input_tokens`, `cached_input_tokens`, `output_tokens` | The input, cached tokens included; the cached ones of it; the output, reasoning included |
| `cost_usd` | What the provider says it cost, in US dollars. A line with this alone is what all the calls cost together |
| `status` | The HTTP status with which the provider refused it |

Leave out what you do not know, or write `null`: never 0. A call that was cut short is a line without `output_tokens`,
which says that the sums are not all. A field of another name or a value of another type makes the whole file invalid.
A last line cut short, as when the agent is stopped while writing it, is left out.

`run_summary.json` reads the file into `usage`:

| Field | Meaning |
| --- | --- |
| `status` | `reported`, `not_reported` (no file) or `invalid`, with the `reason` |
| `rows`, `truncated_last_line` | The lines read, and whether a last line cut short was left out |
| `decisions_without_row` | The decisions settled in the episode that no line names, but for those the agent reported 0 tokens for |
| `output_tokens`, `input_tokens`, `cost_usd` | Each with `total`, `known_total`, `rows_with_count` and `complete`. `total` is set only when every decision has a line, every line has its `output_tokens`, and every line has the count. Costs are added as decimals. |
| `output_tokens_mismatches` | The decisions whose output tokens in the file differ from those the agent reported with its action. They are listed only; the run is scored as usual. |

The `usage` of a job's report from `tide report` adds up all its trials' `usage` sections, and that of
each group of a run root's `report.json` its scored ones': `reported_tasks`, `known_output_tokens`,
`known_input_tokens`, `known_cost_usd`, `mean_cost_usd` over the `cost_tasks` whose cost is
complete, `cost_incomplete_tasks`, and `output_tokens_mismatch_tasks`. A job's report has errored and
interrupted trials too: one cut short counts with what its usage file has, as incomplete.

`tide view` shows a trial's output tokens and cost only when the usage file makes them complete,
and never the input tokens, which it would show as uncached: an agent need not say how many were
cached.

## Streaming fields

A streaming episode has no turns, so some fields mean nothing:

| Field | Value in a streaming run |
| --- | --- |
| `decisions`, `avg_delta_ticks`, `dropped_intermediate_frames`, `avg_frame_age_at_action_s`, `max_frame_age_at_action_s`, `token_usage`, and the metrics drawn from the decision lifecycle, which it does not write | 0 or empty |

Read the `streaming` section instead. The report scores a streaming run only where its streaming
section is the one its episode trace gives.
