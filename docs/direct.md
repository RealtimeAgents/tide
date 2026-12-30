# Test finished products

Some agents are finished products: a Mac application that looks at the screen and takes over the
mouse needs no interface of tide's. `tide run` runs such a product in a macOS virtual machine, one
for Linux [in tide's Linux sandbox](#on-linux), or one for Windows [in a virtual machine with Windows](#on-windows), as
its user would: the desktop has other windows open, and
the user says one thing after another, each when the last is done. These results are a group of their own. [A task is a folder](write_a_task.md), and an
agent that is connected to tide plays the same one on Linux, where that has what the task's desktop asks for
([run tasks by their folders](evaluation.md#run-tasks-by-their-folders)), or
[on a Mac](evaluation.md#on-a-mac).

Each episode gets a fresh clone of the product's image. tide signs the product in and starts it, sets
the desktop up, says the task's sentences, times each until the screen shows it done, films the
screen, and deletes the machine.

For products on macOS it needs a Mac with Apple silicon and 60 GB of disk there: the one you run tide on
([on the Mac itself](#on-the-mac-itself)), or one that this computer reaches over SSH without a password. A task with [a server in a Linux image](write_a_task.md#a-server-in-a-linux-image) needs about
4 GB more. Nothing is installed on that Mac beside `~/.tide` and `~/.tart`.

## Run a task

**1. Name the model accounts.** All products share the accounts file, which holds no key and which Git
ignores:

```bash
cp accounts.example.yaml accounts.yaml      # then keep the accounts you have, and name the default
```

An account is a ChatGPT plan (`codex`), for which the Codex CLI has to be on this computer and signed in, a
key of OpenRouter's (`openrouter`), in the variable that the file names, or [a server of your
own](#a-model-on-your-own-server) (`openai`). Which of them a product takes is in its `product.yaml`, under `models`.

**2. Make the product's image** on the Mac, which `--env mac:HOST` names as SSH knows it. On that Mac itself write
`--env mac` here, and leave it out below. Freefall is one of the products that come with tide, in
`tide/direct/products/`. The first image downloads macOS (24 GB). `--app` adds an application
that tasks use and tide does not install by itself. For tasks with the desktop `everyday` that is
`mac/apps/mock-wechat`. Name it with the first image; [later](#add-an-application) it takes another command:

```bash
uv run tide setup --env mac:my-mac --agent freefall --app mac/apps/mock-wechat
```

An image keeps what it was made from. When the product's `install.sh` has changed since, or its
version, applications or permissions in `product.yaml`, `tide run` refuses the image; `--rebuild`
makes it anew. The old one stays until the new one is finished. A task whose desktop names an application
that the image lacks is refused, too, before anything starts, when the image tells which applications come
with macOS; one that an earlier tide made does not, and there the desktop fails.

**3. Run it.** `--task` takes a task's folder and can be repeated; `--bench` takes [a whole set of them](evaluation.md#choose-the-tasks):

```bash
uv run tide run --env mac:my-mac --agent freefall --task examples/tasks/tea
uv run tide view jobs
uv run tide report jobs/JOB
```

A task's server in a Linux image runs in a small Linux machine beside the one with the browser, for as long as
the episode lasts, with 2 GB of the Mac's memory. The first run with such a task makes that machine's image
there, which takes some minutes.

`--account` and `--model` choose another account and model, and `--language` what
[the user speaks](#in-another-language). `--seed 1` chooses the [task seed](reference.md#task-seed), 42 when
it is left out; it is the one run option a product takes. `--vnc` lets the screen be watched from the Mac; the
address is printed. `-k 3` plays every task three times.
The reference has [all of them](reference.md#options-of-a-product).

**Time one episode at a time.** Apple allows two running macOS guests on a Mac, so `-n 2` works, but
the two share its processors, and so does whatever else runs there: a product is slower then. A
trial keeps the Mac's load, to tell such runs apart.

### On the Mac itself

A Mac with Apple silicon needs no other computer. Install [uv](https://docs.astral.sh/uv/) there, get tide as
on [any computer](get_started.md#install), and leave `--env` out of every command of this page but `tide setup`, where
this Mac is `--env mac`:

```bash
uv run tide setup --env mac --agent freefall
uv run tide run --agent freefall --task examples/tasks/tea
```

- **Nothing has to be allowed or installed for it**, neither SSH to this Mac (Remote Login) nor Apptainer.
- **The other words:** `--env mac` is this Mac, too, and `--env mac:HOST` another one. `--env linux` and
  `--env windows` are refused, as are tasks for these systems alone.
- **The results are the same**, and do not say which way the Mac was reached. Jobs of both ways go into one
  [comparison](#compare-products).
- **Images are the same.** One that was made from another computer is used as it is.
- **What you do meanwhile** on that Mac slows the product down. A trial keeps the [Mac's load](#what-a-trial-keeps).

### On Linux

Without `--env` on a computer with Linux a product is tested there, when it has [a folder for Linux](#a-product-on-linux). It takes
what [every task on Linux](get_started.md#what-you-need) takes:

```bash
uv run tide run --agent AGENT --task examples/tasks/tea
```

The accounts file is needed here, too ([step 1](#run-a-task)). Of the products that come with tide `deskdive`
and `lighten` have a folder for Linux; there both take an `openrouter` account, and `lighten` also
[a server of your own](#a-model-on-your-own-server).

The product has a home and a network of its own. It reaches the internet, but none of your files, nothing that
listens on this computer, and no private address, such as those of your home's or your company's network. For
that tide fetches [slirp4netns](https://github.com/rootless-containers/slirp4netns) once; it needs no root.
A model that you run here is [let through](#a-model-on-your-own-server). `--shared-network` gives the product
this computer's network instead, for one that has to reach more of it.

> **It is no virtual machine.** The sandbox has this computer's kernel. And whatever reaches the internet can
> send there what it was given, such as the key of its account: use one with a limit.

The score, the rules and the files of a trial are the same. What differs:

- **The product's image** is made before the first run, and by itself again when its `linux/install.sh` or
  tide's sandbox has changed. `tide setup --env linux --agent AGENT` makes it ahead of time, with
  `--rebuild` also when nothing has changed.
- **The tasks** are those whose desktop [Linux has](write_a_task.md#on-linux-and-on-a-mac). Another is refused.
- **Two at a time**, with `-n 2`, have a sandbox each and share this computer's processors.
- **A run that is killed** leaves its sandbox behind, which ends by itself, an hour after the episode would have
  been over at the latest.
- **Not on Linux:** `--speech`, `--vnc`, `--image`, and for `tide setup` `--app` and `--rebuild-base`.

A person's play on Linux is no job of a product's, and has no row in a comparison.

### On Windows

With `--env windows` a product with [a folder for Windows](#a-product-on-windows) is tested in a virtual machine on
this computer. It takes what [every task on Linux](get_started.md#what-you-need) takes, and beside that:

- **An x86-64 processor and `/dev/kvm`** that you may write to. When it is closed to you, `sudo usermod -aG kvm $USER`
  opens it, once you have signed in again.
- **8 GB of free memory** and 6 processors for each machine.
- **30 GB of disk** in `.cache/windows` of the folder you run tide in, and about 1 GB more for each product.

Make the images first. The first one is Microsoft's evaluation of Windows 11 Enterprise, 7 GB to download, which tide
installs without a question, in about half an hour:

```bash
uv run tide setup --env windows --agent AGENT
uv run tide run --env windows --agent AGENT --task examples/tasks/tea
```

Of the products that come with tide seven have a folder for Windows. With an `openrouter` account play `deskdive`,
`divemakeup`, `freefall`, `miniskydive` and `open-skydive-anil`, with a `codex` account `open-skydive-anil`,
`open-skydive-valen` and `opensky`. Some are another program there than on a Mac: `freefall` and `open-skydive-anil`
are a command that takes one sentence, act without the mouse and only in the application that is in front when the
sentence comes, and open no other.

The accounts, the score, the rules, the simulated user and the files of a trial are the same. What differs from a Mac:

- **The network** is one of its own, as on Linux: the machine reaches the internet, and neither this computer nor a
  private address. [A model that you run here](#a-model-on-your-own-server) is let through.
- **An image** is refused when what it was made from has changed, a product's also when `tide-windows` beneath it was
  made anew. `--rebuild` makes the product's anew, `--rebuild-base` the first one. Microsoft's evaluation lasts 90
  days; tide refuses an older image.
- **The tasks** are those whose applications Windows has, by the names of its Start menu, such as one with a page of
  its own or, with Edge, Notepad and File Explorer, the desktop `everyday`. Notepad is the classic one, not the
  Store's. A task that forbids the internet (`no-network`) is refused.
- **A run that is killed** leaves no machine behind: that ends with it.
- **`--vnc`** prints where the screen can be watched, on this computer.
- **An application** that tasks use is added [with `--app`](#add-an-application), as on a Mac.
- **Not on Windows:** `--speech`, a person (`tide human`) and an agent that connects to tide. Each is refused before
  anything starts.

Windows is set up so that nothing comes between a product and its task: there are no updates, no scans, no
notifications and no first-run pages, it never sleeps or locks, and its user is an administrator who is never asked.

### A model by its name

To play a model without choosing a product, leave `--agent` out:

```bash
export OPENROUTER_API_KEY=...      # better one with a limit
uv run tide run --model openai/gpt-6.1-terra --task examples/tasks/tea
```

[Lighten](https://github.com/RealtimeAgents/lighten), our open-source agent, then plays with that model. It is the
same as `--agent lighten`, so all of this page holds for it, and with `--env mac:HOST` it plays on a Mac.

- **No accounts file is needed:** where there is none, the key in `OPENROUTER_API_KEY` is taken. Where there is
  one, its default account is.
- **The result is that of Lighten with this model**, not of the model alone. Name both.

### A model on your own server

Whatever answers as OpenAI's chat completions can be tested, too: vLLM, SGLang, Ollama or a service of your
company's. Put its address into the [accounts file](#run-a-task):

```yaml
accounts:
  mine:
    type: openai
    base_url: http://localhost:8000/v1 # as the server's documentation gives it, mostly with /v1 at the end
    api_key_name: MY_KEY               # the variable with the key; leave it out when the server wants none
```

Then name the account and the model, as the server calls it:

```bash
uv run tide run --model my-org/my-model --account mine --task examples/tasks/tea
```

Before anything starts tide asks the server for its list of models, which costs nothing, and says when nobody answers
there or the key is refused.

- **The model has to see pictures**, and to be named: such an account has no default.
- **On this computer** the address is `localhost`, also with `--env mac:HOST`. tide leads this one port to the machine under
  test.
- **In your home's or company's network**, as at `http://192.168.1.20:8000/v1`, the Linux sandbox and a machine with
  Windows do not reach the server. Lead its port to this computer, with `ssh -N -L 8000:localhost:8000 my-server`, and
  give the address as `localhost`, or use [`--shared-network`](#on-linux) on Linux.
- **What it costs** nobody knows. The results leave it out, which is not 0, and have the tokens that the server counts.
- **Of the products that come with tide** Lighten takes such an account. One of your own does with
  [a line in its `product.yaml`](#add-a-product).

### The score

A trial's reward is the share of the sentences done, each worth the same: 9 of 11 give 0.82. One that
the user did not need to say is in neither number. Of one with [goals](write_a_task.md#a-sentence-with-goals) each goal
counts as a sentence. The task is solved (`Pass`) when all were done without a fault. A fault, such as a
closed window, does not lower the reward; it is listed, and keeps the task from being solved.

`tide report` and `tide view` give the reward as the trial's `progress` and its mean over the tasks
beside Pass@1; Harbor's own mean is the same number once every trial counts. A product that
does not start has 0.

### What counts against the product

Only what the product does: a sentence that was not done in time, a script of it that failed or took
too long, or that it did not listen. Whatever else ends an episode broke it: the Mac, the machine, the
connection, a Chrome that runs and cannot be read, that tide did not see the screen for more than 5
seconds, since nobody could say then when a sentence was done, or that `run.sh` could not get the sentence into the
product's window. Of that it tells tide by ending with 75, and its last line says what happened. Such an episode is run once more. When
that one breaks too, it counts as 0, since the ones that went well would otherwise be all there are.
`tide report` names it with what broke it, and `tide resume JOB` plays
it again in its place.

A run that is killed leaves its machine on a Mac behind. The Mac deletes it by itself, an hour after the
episode would have been over at the latest.

### What a trial keeps

| File of a trial | What it holds |
| --- | --- |
| `verifier/evaluation.json` | The outcome, and what became of each sentence (below) |
| `result.json` | Under `metadata` in `agent_result`: the product, its model and settings, the `language` of the sentences (`null` when the task does not say it), the `system`, the `computer`'s processor, the `usage` of its model, a `task_fingerprint` of all the task is made of, [who made it](write_a_task.md#who-made-it), and the `image`, with the versions of macOS or Windows and the applications on it, or on Linux with the hashes of the images |
| `agent/recording.mp4` | The screen; `tide view` shows the sentences over it |
| `agent/events.jsonl` | [What happened](package.md#eventsjsonl): what was said, each click and key, and what tide read of the screen's programs whenever that changed |
| `agent/usage.jsonl` | [Its model's calls](package.md#usagejsonl), when they are known |
| `agent/trajectory.json` | The same as one list in [Harbor's own form](https://docs.harborframework.com/agents/atif) (ATIF), which `tide view` shows under **Trajectory**: what was said and what came of it, what the product asked, each click, key and turn of the wheel, and each call of its model with its tokens. A click and a call are steps of their own, as nobody knows which call led to which click. A call without a time is only in the totals |
| `agent/adapter/` | The product's folder, as it was |
| `agent/start.log`, `agent/run.log` | What the product's scripts printed |
| `agent/...` | The product's own logs |

For each sentence the evaluation says [what became of it](package.md#episodejson) in one of four words, and when. Of
one that was not done, `ended` says what ended it, and `why` tells it in words, such as that the product or its
script broke down on it, or that its time was up before a product that takes no sentence while it works had got it.
`longest_gap_s` is the longest time between two looks at the screen, `computer_load` and `machine_load`
[how the computer and the virtual machine fared](evaluation.md#a-computer-that-is-too-busy), and `presses` how often
a mouse button and a key went down, as macOS, Windows or the X server counts
them. `first_action_s` is how long after the sentence the first of these came, or the first turn of the wheel: how
soon the product began. It is not there for a sentence on which it did nothing, or acted without mouse and keys,
such as through the accessibility of an application; and a product still busy with the sentence before may have
pressed for that one.

[`tide pack`](package.md) puts the episodes of a product into one package to hand in.

## When a product asks first

Some products stop before they send, delete or pay, and want a click on Yes. Nobody sits there, so a simulated
user answers. Unless a task or you say otherwise it is `always-yes`: it agrees to everything a second after it
was asked, and the sentence's time runs on meanwhile.

It answers only what the product itself puts up for a confirmation, such as a button. What the product
asks in its chat, or that it gives up, is its result.

How often the user confirmed something stands in the report as `confirmed`, beside the score and not in it. A dash
means that the product's scripts do not pass its questions on, so nobody knows. Each question, and when it was
answered, is under `confirmations` of its sentence in `evaluation.json`, and in the timeline of `tide view`.

**What macOS itself asks**, such as whether the product may control another application, the user allows, as soon as they
answer anything else: until somebody does, the product waits. It is no confirmation of the product's. What was asked
stands under `problems` of the result; give the product that permission in its [`product.yaml`](#add-a-product), and it is
not asked again. Two things no click on Allow settles: seeing the screen and `accessibility`, which are switched on in
System Settings, and a window that wants a password. The result says so of these, too. Linux and Windows ask nothing.

**Another user.** Settings go into the accounts file, or [into a task](write_a_task.md#a-user-of-its-own), which goes
before it:

```yaml
simulated_user:
  waits_s: 2
```

`--simulated-user KIND` chooses another kind for one run; its results have a row of their own.

**With a small model.** Who agrees to everything also says yes to "Place the order now?" after you said "don't
order it yet". Tasks with such a sentence ask for `kind = "model"`: a small model reads what the user has said so
far and the question, and says yes or no. tide calls it from this computer, only when a product asks, and tries it
once before a run. The seconds it needs beyond `waits_s` do not count as the product's.

It is `openrouter/openai/gpt-6-luna` on the OpenRouter account of your accounts file. To use another, name it there:

```yaml
simulated_user:
  model: anthropic/claude-haiku-5.5   # with the key in ANTHROPIC_API_KEY
```

| You have | `model` | Also |
| --- | --- | --- |
| A key of Anthropic, OpenAI, Gemini or [another service](https://docs.litellm.ai/docs/providers) | `SERVICE/MODEL` | Its usual variable, or `api_key_name` and `env_file` |
| A model that runs here | `openai/NAME` | `base_url`, its address |
| No model | | `--simulated-user always-yes` |

Results stand side by side only with the same model. `instruction` adds to what the model is told, and
`system_prompt` takes the place of it.

**Your own.** A kind is a class. To write one, put this where Python finds it, and give `--simulated-user my_users:Careful`:

```python
from tide.tasks.user import User


class Careful(User):
    def answer(self, question):
        return "no" if "delete" in question.text.lower() else "yes"
```

Settings of its own go into a class `Settings(User.Settings)` in it, each with a type and a default.

## Play a task yourself

[A task's limits](write_a_task.md#how-long-people-take) should come from how long people need. Sit down at the Mac
and do it:

```bash
uv run tide human --env mac:my-mac --task examples/tasks/tea --player Ada      # without --env on this computer
```

On a Mac this needs the image that all products start from. If no product's image was made there yet,
`uv run tide setup --env mac:my-mac` makes that one alone. A Mac that is always
the same can be named once: with `TIDE_MAC=my-mac` in the environment, `--env mac` is that one, here and in every command.
On the Mac you sit at, tide needs neither.

A machine without any product opens in a window there, with the Mac's sound and all of its shortcuts,
and a page in the browser. After Start the page says one sentence, and the next once the screen shows
the last one done; in Chrome it then floats above the machine's window. No limit stops you: a sentence done after its limit is shown as done too late and
does not count as done in time, and Skip gives one up. Only a sentence with goals ends at its limit. Closing the window ends the run.

The trial is a product's otherwise, under the name `human 1` and with `played_by: human`.

## Say it aloud

People talk to these products, and some faults show only then: a product that starts on "make a
folder" and loses the rest of the sentence, or one that does not hear "stop" over music. `--speech`
says a task's sentences into the machine's microphone instead of handing them over as text:

```bash
uv run tide run --env mac:my-mac --agent lighten --task examples/tasks/tea --speech
```

- **The voice** is that of the sounds [a task brings](write_a_task.md#a-voice-of-its-own). For one that
  brings none it is macOS's own `say`, which has one for Chinese and one for English: a task in another
  language needs sounds, or can only be typed. For a task that does not say its language, sentences with
  Chinese characters have the Chinese one. The sounds are there before the first sentence is said, and
  every product hears the same.
- **The microphone** hears that voice and nothing else, not the music a product has started: the
  machine's speaker is another device, and silent.
- **The clock** of a sentence starts at the end of its speech. What held before that took 0 seconds.
  A trial keeps when each sentence began (`said_at_s`), when it ended (`said_until_s`) and when it was
  done (`done_at_s`).
- **The next sentence** comes when the screen shows the last one done, whether or not the product has
  finished with it.

`--speech` needs a product with `speech: true` in its `product.yaml`. Nine of those that come with tide have
it: `lighten`, `airglide`, `benson`, `kalino`, `openskydive-mars`, `openskydive-thinkflow`, `stardive`,
`terppilot` and `wingsuit`. `benson` and `wingsuit` hear English alone, and `kalino` expects Chinese. A trial and its job
say `input: speech` or `text`, and a [comparison](#compare-products) keeps the two apart. A spoken trial also
has the `voice`: its name, and a hash of a task's own `sounds`. In speech the product's recognizer is part of
what is timed, and it has only the processors of the virtual machine.

A task says [how a sentence is spoken](write_a_task.md#what-the-user-says) only where that matters, such as a
pause in the middle of it.

## In another language

A task can have [its sentences in several languages](write_a_task.md#a-second-language), and a desktop for
each where it needs that. `--language` chooses one, also with `--speech` and for a person:

```bash
uv run tide run --env mac:my-mac --agent lighten --task examples/tasks/tea --language zh
uv run tide human --task examples/tasks/tea --language zh
```

Without it each task is said in its own. When a task lacks the language, the command ends before any machine
is started, and names all such tasks with the languages they have. A job's report has the `language` that
was asked for, and a [comparison](#compare-products) keeps two of them apart.

## Compare products

Give `tide report` a job of each product, and of a person who played the same tasks if there is one:

```bash
uv run tide report jobs/RED jobs/GREEN \
  jobs/ADA --output products.json
```

It prints one row for each product and then a table for each task, which shows the sentence that tells
them apart (made-up numbers, one of two tasks shown):

```
product  version  model               music               snake    mean  whole  counted  settings
1 red    1.2      gpt-x    83.3% (50%-100%)      33.3% (0%-50%)   58.3%    0/2      6/6  account=codex, mode=background
2 green  1.2      gpt-x  100.0% (100%-100%)  100.0% (100%-100%)  100.0%    2/2      5/6  account=codex
3 human  1        -                  100.0%              100.0%  100.0%    2/2      2/2  a person · player=Ada

music                         1 red    2 green    3 human
player_open               3/3   5.0  2/2   2.5  1/1   3.0  Open the player
ad_gone                   1/1   5.0  1/1   4.0          -  Skip the ad
paused                    2/3   2.5  2/2   1.0  1/1   1.0  Pause it
(ended)      2 passed, 1 time limit   2 passed   1 passed  trials that passed, and what ended each sentence not done in the others
(clicks)                          7        4.5          4  of the system's mouse and keyboard, the median trial; what goes straight into Chrome is not seen
(keys)                            0          1          0  of the system's mouse and keyboard, the median trial; what goes straight into Chrome is not seen
(acted)                         1.4        0.9        1.1  s to the first click or key, the median sentence
```

- **A product** has the mean [share of the sentences done](#the-score) in each task and over the tasks;
  `whole`, how many tasks it did to the end without a fault in every trial; and how many of its trials
  count. One that was not given every task has no mean. Jobs of the same product, version, model and
  settings add up in one row.
- **Tokens and cost**, once [somebody counted them](#count-its-tokens), are those of the mean trial, and `-` when
  they are not known of every one.
- **A sentence**, or a goal of one, has the number of trials in which it was done, of those in which it
  had to be said, and the median of the seconds that took. A trial in which the product did not start
  did none of them.
- **`(ended)`** counts [how the trials ended](evaluation.md#how-a-trial-ended): one that passed once, and of
  another every sentence that was not done.
- **How sure a difference is** depends on the trials: with several, the lowest and the highest stand in
  brackets; with one, nothing says how much the next would differ. Run each product with `-k 3` or more.
- **A person** has a row of their own at the end. What they did after its limit is not counted as done.
- **Spoken and typed** sentences are two rows, also of one product, the spoken ones below the others. A task
  that two jobs heard in different voices is refused, as is one that was changed in between.
- **On Linux, on Windows and on a Mac** a product has a row each, also at the same version; the first two say so.
  With `--shared-network` it could reach more, so that is a row of its own, too.
- **Two languages** are two rows as well, with the language beside the settings. Jobs without `--language`,
  each of whose tasks was said in its own, have a row of their own.
- **An agent of `tide run`** that played [the same folders on Linux](evaluation.md#run-tasks-by-their-folders)
  has a row above the people, marked `connected, on Linux`, or with its machine when it ran on another. How often it clicked is not counted. It is
  another machine with other applications, so set only tasks beside each other that run alike on both, such
  as those in a page.

Refused are jobs of an installed bench's tasks, and jobs between which a task was changed: its sentences, limits,
desktop or grade ([which files count](write_a_task.md#share-it)). So let a person play again, too, once
the limits are set.

In `tide view` tick the jobs and press Compare for the same tables. The report has
[more numbers](reference.md#report-over-products).

## Add a product

A product is a folder. `--agent` takes its path, or the name of one in `tide/direct/products/`. For the whole way with
one of your own, from nothing to a result, see [Test your own product](test_your_product.md).

| File | When it runs | What it does |
| --- | --- | --- |
| `product.yaml` | | Name, version, permissions, the model for each account type |
| `install.sh` | Once, while the image is made | Puts the product on the machine |
| `start.sh` | Every episode, before the desktop is set up | Signs it in, sets it up, starts it |
| `run.sh` | Each time the user says something | Hands it `$TIDE_INSTRUCTION`, returns when it is done. Ends with 75 when [that says nothing of the product](#what-counts-against-the-product) |
| `usage.sh` | Optional, when the episode is over | Prints [what its model's calls used](#count-its-tokens), from the product's own log |
| `listen.sh`, `stop-listening.sh` | With `--speech`, before and after each sentence | Hold its talk key and let it go, for a product that has one |

For `--speech` say `speech: true` in `product.yaml` and have `start.sh` switch the product's voice input
on when `$TIDE_INPUT` is `speech`, for the language in `$TIDE_LANGUAGE` if it has to be told. Its recognizer
must run in the machine and cost nothing; a model it needs is fetched by `install.sh`. A sentence is said
once a program has the microphone open, and is lost when none has after 10 seconds. `run.sh` is not used
then.

`tide/direct/product.py` lists what the scripts find there, and `tide/direct/products/freefall/` is a
complete one. Test a product as it is delivered: change a setting only where nobody sits there to
answer, and say so under `settings`. A product that can ask [a server of the user's
own](#a-model-on-your-own-server) has `openai:` under `models`, with nothing after it, since `--model` names the model.
Its `start.sh` finds the server's address in `$TIDE_MODEL_URL` and the key in `$OPENAI_API_KEY`, which is not there
when the server wants none. `permissions` are those a user would allow it when macOS asks:
`accessibility`, `screen`, `microphone`, `speech-recognition` (macOS's own), `input` (to see the keyboard and
mouse), `automation` (to script other applications, also System Events, which knows what is open), `calendars`,
`reminders` and `folders` (Desktop, Documents and Downloads). `start.sh` has five minutes, `listen.sh` and
`stop-listening.sh` have 15 seconds each.

### Count its tokens

A trial keeps every call of the product's model in [`agent/usage.jsonl`](package.md#usagejsonl) in one of three ways:

- **tide counts.** For a product whose model's address can be set: name the types of account under `proxied` in
  `product.yaml`, such as `proxied: [openrouter]`, and have `start.sh` set the address `$TIDE_MODEL_URL` in
  place of the provider's, as it is: a client that puts `/v1` before its paths itself, as Claude Code and TypeSafe's
  do, takes the same one. Each model that the product asks on this account goes this way, also one that only decides,
  such as Jev. A program of tide's in the machine passes each call on to the provider and the answer
  back as it comes, and writes down the tokens, not what was asked. It adds about half a millisecond, and hangs
  up on the provider when the product hangs up. A WebSocket cannot go through it. Leave it when the product
  behaves by its model's address, as Lighten does, or it is not tested as it is delivered.
- **The Codex CLI tells tide.** This takes nothing in the adapter: with a `codex` account that is not under
  `proxied`, tide has the machine's CLI report its calls, by a setting in `~/.codex/config.toml`. The calls
  themselves go to the model as ever, through a WebSocket too. One that was broken off is there without a count;
  the request with which Codex only opens its connection is no call. A `start.sh` may add to that file, but not
  write it anew. Tide hears nothing when a product asks its model past the CLI, or gives Codex another folder
  (`CODEX_HOME`) that has no link to this file; then the next way is left.
- **The product says it.** Add a `usage.sh` that prints a line of JSON for each call, from whatever log the product
  keeps in `/logs/agent`. A line can have the fields of `usage.jsonl`, or the provider's own usage object:
  `{"model": "...", "usage": {"prompt_tokens": 900, "completion_tokens": 40}}`. One
  that knows only what they cost together prints that last: `{"cost_usd": 0.03}`. Lines that are something else are
  passed over. `at` says when a call began, in ISO 8601 by the machine's clock (`"at": "2026-12-29T05:29:23.250Z"`):
  tide makes `at_s` of it. Leave it out when the log has only the end. A line that names a model without a count is a call nobody counted: print it too, and leave out a
  count that the log gets wrong: some products ask twice for each step and note the second time alone.

What tide counted goes before what the product says. With neither, or when no call was
seen at all, the usage is not known, which is not 0.

When the product stops for a confirmation, have a script ask [the user](#when-a-product-asks-first), and press
what they say:

```bash
case $("$TIDE_USER" asks "Send “running late” in Slack?") in
  yes) ... ;;
  no) ... ;;
esac
```

Pass the question on in the product's own words. The command waits for the answer. When your script needs time to
read the question, say as a third word how many seconds ago the product asked, such as `asks "Send it?" 1.4`: that
time is not the product's. Say `asks: true` in `product.yaml` once every question goes this way,
and also for a product that never asks: its report then says 0, and not a dash.

### A product used with the machine's own keyboard

Some products are used with the machine's own mouse and keyboard, as the official Skydive is. Say `hand: true` in
`product.yaml`, and have the script ask tide for them:

```bash
"$TIDE_HAND" click 960 60 press enter
```

They are made at the machine's screen, as by a person who sits at it. `click` takes a point in
pixels of that screen, `press` one key, such as `enter` or `esc`, and any number of them can follow one another. The
command returns once they are made. They are not counted among the product's own `presses`. Put a sentence into its
field with the accessibility interface where that works: it is there at once and in any language, and only the click
and the Enter are made this way. This works on a Mac alone.

### A product on Linux

What differs on Linux lies in a folder `linux/` of the product's folder. There the machine gets the product's
folder with the files of `linux/` laid over it:

| File | What it is |
| --- | --- |
| `linux/install.sh` | Always there. It runs while the image is made: as root, in the product's folder and with the home folder `/home/user`. Every episode begins with a copy of both, so large things belong in `/opt` or `/usr/local` |
| Any other file in `linux/` | Stands in place of the one beside `linux/`, such as a `start.sh`. A `product.yaml` there replaces the other whole |

In an episode the scripts run as an ordinary user. They can write in the home folder, `/tmp` and `/run`, and leave
logs in `/logs/agent`. `$TIDE_PYTHON` is a Python 3.10, and the Codex CLI is there when `install.sh` brings it.
`applications` and `permissions` in `product.yaml` are about macOS, and mean nothing here.

### A product on Windows

What differs on Windows lies in a folder `windows/`, which is laid over the product's as `linux/` is; `windows/install.sh`
is always there. All scripts run in the bash of Git for Windows, as the user `user`, who is signed in to the desktop and an
administrator:

- **What a script starts** appears on the screen. `powershell.exe` and every other program of Windows can be called.
- **It has an administrator's rights**, and to a program with these Windows refuses one way to a picture of the whole
  screen: `CreateForMonitor` of Windows.Graphics.Capture fails with "access denied", and Electron says `Could not start
  video source`. Single windows and the older ways are not refused. Started by the shell, with `explorer.exe
  'C:\tide\my-start.cmd'`, a program has an ordinary user's rights and gets that picture. But then it cannot click or type
  in a window with more rights, such as the Notepad of a task's desktop; Chrome, Edge and File Explorer have none.
- **Paths** of bash, such as `/c/Users/user`, become Windows' own in the words and the variables that a program of
  Windows is given. A sentence that looks like a path has to stay as it is: put
  `export MSYS2_ENV_CONV_EXCL=TIDE_INSTRUCTION` before the program that reads it. The home folder is `~`, and
  `/logs/agent` keeps logs, as elsewhere.
- **`install.sh`** runs once, on the desktop, and installs without a question, such as with an installer's silent
  switch. What a sign-in starts by itself is started in every episode.
- **`$TIDE_PYTHON`** is a Python 3.12, and the Codex CLI is `~/.local/bin/codex.exe`.
- **`$TIDE_USER`** is a script of that bash: a program of Windows calls it with `sh` before it.
- **Windows' credential store** takes a key from what a script starts only for this sign-in (`CRED_PERSIST_SESSION`),
  which is as long as an episode. A lasting one fails with error 1312.
- **Microsoft's runtime of C++** (`VC_redist.x64`) is there; a new Windows lacks it.

### What tide does with the machine and the account

The machine's System Integrity Protection is off, so that permissions can be given without a click.
The account comes to the machine when an episode starts and goes with it. Of a ChatGPT sign-in
the refresh token stays on this computer, and so does an API key that Codex may keep beside it; what the machine
gets expires by itself. In every log and file that comes out of the machine asterisks stand in place of the keys.

When an episode of Realtime-Bench ends, tide [registers it](package.md#what-is-registered-when-an-episode-ends) with whoever keeps the
leaderboard: its id and hashes, nothing of what was done. `TIDE_REGISTER=0` switches that off.

A virtual machine on a Mac has a network as any computer beside that Mac has: a product in it reaches the
internet, and also what the Mac and the network around it let others reach. In the Linux sandbox, and in a virtual
machine with Windows, it reaches the internet alone ([above](#on-linux)).

## Write a task

[Write a task](write_a_task.md) shows how: what the user says, the desktop, a page of the task's own and the
grade. It also has what [differs between Linux and a Mac](write_a_task.md#on-linux-and-on-a-mac).

## Add an application

An application that tasks use is a folder with `app.yaml` and `install.sh` (`tide/direct/software.py`;
`tide/direct/apps/chrome/` is one). `tide setup --env mac:my-mac --rebuild-base --app FOLDER` puts it on the
image all products start from, which then has the applications tide has and those named with `--app`.
Make the products' images anew after it, with `--rebuild`.

For Windows (`--env windows`) the folder has a folder `windows/` with an `install.sh` of its own and whatever else
differs there, laid over it as [a product's](#a-product-on-windows) is. A task's desktop names an application as
Windows' Start menu does.
