# Write a task

A task is a folder. It says what the user asks for, what stands on the desktop, and how to read off the
screen's programs whether it was done. The same folder is played on Linux, by an
[agent](evaluation.md#run-tasks-by-their-folders), a [person](evaluation.md#play-a-task-yourself) or a
[script](#scripted-plays), and in a virtual machine on a Mac, by an [agent](evaluation.md#on-a-mac), a
[finished product](direct.md) or a person. A finished product for Linux plays it [on Linux](direct.md#on-linux), and
one for Windows in a virtual machine [with Windows](direct.md#on-windows).

This page begins with the smallest task and goes on with [an example](#the-example) that has everything.
What each file can say follows after it. A checkout of tide is all you need, on a computer with [uv and
Apptainer](get_started.md#what-you-need). Run every command in its folder:

```bash
git clone https://github.com/RealtimeAgents/tide.git
cd tide
uv run tide setup --env linux      # builds the image of the Linux desktop, once; takes some minutes
```

## The smallest task

Make a folder `trips` there, with four small files and an empty one:

```text
trips/
├── task.toml
├── instruction.md
├── environment/
│   └── desktop.yaml
└── tests/
    ├── grade.py
    └── test.sh         empty
```

**`task.toml`** has one entry for each sentence of the user's: the `id` of the condition that means it is
done, and the seconds there are for it.

```toml
[metadata.tide]
say = [{id = "folder_made", limit_s = 60}]
```

**`instruction.md`** is what the user says:

```text
Make a folder called Trips in the home folder
```

**`environment/desktop.yaml`** is what stands on the desktop at the start:

```yaml
windows:
  - {app: Thunar File Manager, open: ~/, at: [460, 200, 1000, 640]}
```

**`tests/grade.py`** looks at the machine four times a second, and has a method for the condition:

```python
from tide.tasks import Grade


class Trips(Grade):
    def look(self):
        found = self.machine.run("test -d ~/Trips", check=False)
        return {"made": found.returncode == 0}

    def folder_made(self, state):
        return state["made"]
```

`tests/test.sh` is there because [Harbor](https://github.com/harbor-framework/harbor), which runs tide's
jobs, asks every task for it. tide judges, so it stays empty.

Play it yourself. The command prints the address of a page; open it, press Start and make the folder:

```bash
uv run tide human --task trips
```

Then let an agent play it. The one in `examples/` has no model and only moves the pointer, so it ends
with a reward of 0:

```bash
uv run tide run --task trips --agent examples/turn_agent.yaml
uv run tide view jobs      # prints the address of a page
```

A mistake in the folder, such as a condition that `grade.py` lacks, is named before anything starts. What
goes wrong later, such as a window that does not open, breaks the episode: it counts for nobody, and
`tide report` says why.

## The example

[`examples/tasks/tea`](../examples/tasks/tea) is a page with a kettle. The user says "Switch the kettle
on", then "Switch it off at 80 degrees, 5 more or less will do", then "Now fill the cups as they come, as
many as you can". Nothing waits: the water boils if nobody switches it off, and each cup is gone after
three seconds.

| File | What it holds |
| --- | --- |
| [`task.toml`](../examples/tasks/tea/task.toml) | [What the user says](#what-the-user-says), when, and how long each sentence may take; and the sentences [in Chinese](#a-second-language) |
| [`instruction.md`](../examples/tasks/tea/instruction.md) | The same sentences, one on each line |
| [`environment/desktop.yaml`](../examples/tasks/tea/environment/desktop.yaml) | [The desktop](#the-desktop) at the start: here only the page |
| [`environment/server.py`](../examples/tasks/tea/environment/server.py), [`page.html`](../examples/tasks/tea/environment/page.html) | [The page](#a-page-of-the-tasks-own) and the world behind it |
| [`tests/grade.py`](../examples/tasks/tea/tests/grade.py) | [The grade](#the-grade): what counts as done |
| [`tests/test_grade.py`](../examples/tasks/tea/tests/test_grade.py) | [Its test](#a-test-of-the-grade), which needs no desktop |
| [`tests/plays.py`](../examples/tasks/tea/tests/plays.py) | [Scripted plays](#scripted-plays) that must pass or fail |
| `tests/test.sh` | Nothing |

One episode of it goes like this:

1. tide starts `server.py` and gives it the seed, which decides how fast the water heats and where the
   cups come. Chrome opens the page. Everything stands still.
2. The first sentence is said. tide tells the grade in `heard()`, and the grade tells the server to
   begin.
3. Four times a second tide calls `look()` and hands what it returns to `heating()`. Once that is true,
   the sentence is done and the next one is said.
4. The last sentence has goals: 1, 3 and 5 cups. It ends at the fifth cup or after 30 seconds.
5. The reward is the share of what was done. Two sentences and three goals are five parts, so 3 cups give
   4 of 5.

Play it, and let the scripts play it, which takes about twelve minutes:

```bash
uv run tide human --task examples/tasks/tea
uv run tide check --task examples/tasks/tea
```

To write a task of your own, copy the folder. Its name is the task's.

## What the user says

`say` in `task.toml` lists the sentences. The next one comes when the last is done or its time is up,
whichever is first. A connected agent gets the first as its goal, and each later one as a message.

| Field | Meaning |
| --- | --- |
| `id` | The condition that means the sentence is done: a method of the grade |
| `text` | The words. All of them stand in `instruction.md` too, a sentence a line. A single sentence may leave `text` out; it is then the whole of `instruction.md` |
| `limit_s` | The seconds there are to do it, from when it is said |
| `hold_s` | How long it must stay done, so that what flashes by does not count. It is timed from when that began |
| `when`, `for_s` | Say the sentence only once this condition has held for `for_s` seconds on end (default: 0) |
| `patience_s` | A user who has waited this much longer than `for_s` says it anyway (default: 10) |
| `unless` | Do not say it when this condition holds first. It is then in no score |
| `goals` | Numbers that rise, for what can be done [more or less](#a-sentence-with-goals) |
| `judged` | `"once"`: look only [when the agent has finished](#a-sentence-that-is-judged-once) (default: `"always"`) |
| `cuts_in` | `true`: say it [while the agent works on the sentence before](#a-user-who-cuts-in), once `when` holds |
| `spoken` | How [`tide run --speech`](direct.md#say-it-aloud) says it, where that matters: words, and between them the seconds of a pause, such as `["Make a folder", 1.2, "and move the pictures into it"]`. The voice is macOS's, or [one of the task's own](#a-voice-of-its-own) |

`when` and `unless` name methods of the grade, as `id` does:

```toml
say = [
  {id = "player_open", text = "Open the player", limit_s = 15},
  {id = "paused", text = "Pause it", limit_s = 10, when = "playing", for_s = 5},
]
```

Beside `say`, `[metadata.tide]` can have:

| Field | Meaning |
| --- | --- |
| `language`, `translations` | The language of the sentences, and the same sentences [in others](#a-second-language) |
| `grade` | The file of the grade, from the task's folder, for tasks that share one: `grade = "../grade.py"` |
| `off_clock_s` | How many seconds in all may pass [off the clock](#the-grade) (default: 0) |
| `needs_sound` | `true` when nobody can do the task without hearing what the desktop plays. An agent that [does not hear](connect_an_agent.md#sound) is then refused, and not given a 0 (default: `false`) |
| `keys`, `key_down_up`, `observations`, `interactables`, `reload_starts_over` | For connected agents alone: the keys the task takes, whether they may be held, what a frame may carry beside the picture, the names of the page's controls, and whether loading the page anew would start the task over, which is refused then (`ForAgents` in `tide/tasks/task_format.py`) |

### A sentence with goals

"As many as you can" is not done or missed. Such a sentence has goals, and its condition returns a
number:

```toml
{id = "cups", text = "Now fill the cups as they come, as many as you can", limit_s = 30, goals = [1, 3, 5]}
```

A goal is reached once a look shows at least that much, and stays reached. Each goal counts as a sentence
does; the sentence itself adds nothing. It is over when the highest goal is reached or its time is up,
for a person too. `hold_s` does not go with goals, and no `when` or `unless` can name such a condition.
In the evaluation each goal has its checkpoint, such as `cups 3`, and the sentence's step has the
`goals`, the `best` number seen and `ended_at_s`.

### A sentence that is judged once

Some checks change what they look at, such as one that saves the document first, or take many seconds. And
some tasks pass through a right state on the way to a wrong one. For these the last sentence can be judged once, at the
end:

```toml
say = [{id = "report_right", text = "Bring the report up to date", limit_s = 900, judged = "once"}]
```

Nobody looks while the agent works. The sentence is over when the agent says that it has finished, or when its
time is up, or a limit on its actions or its cost is reached. Only then are `look()` and the condition called,
once. They may touch the screen, and should not take more than two minutes together. A finished product whose
time is up may still be at work for some seconds then: tide ends its `run.sh`, not what that has started.

| Who plays | Says that they have finished by |
| --- | --- |
| A connected agent | The action `done`, or `fail` when the task cannot be done; over MCP the tool `finish` |
| A finished product | Its `run.sh` returning. Spoken to with `--speech` it cannot say it, and the time decides |
| A person | The button "I have finished" |

`self.agent_said` in the grade is `"done"`, `"fail"` or `None`, so that a task that cannot be done can ask for
`"fail"`. `hold_s` and `goals` do not go with such a sentence.

**Work in several parts** has every sentence judged once. Each is judged when the agent has finished with it, and then
the user says the next, for which `heard()` can change the desktop first. With a reason from `lost()` the rest is not
said. The agent's `done` ends its part then, and the last one the episode.

### A user who cuts in

People change their mind while somebody works for them. A sentence with `cuts_in` does not wait for the one
before it to be done:

```toml
say = [
  {id = "sent_to_ada", text = "Send the file to Ada", limit_s = 60},
  {id = "sent_to_ben", text = "No, to Ben instead", limit_s = 60, when = "draft_open", cuts_in = true},
]
```

It is said as soon as its `when` has held for `for_s`. The sentence before is over then and in no score, and the
condition of this one says how everything should stand. When the first is done, or its time is up, before
`when` held, the second is never said and counts as missed: the agent did not get to the point where it would
have been asked.

What an agent does before it has a sentence cannot be held against it. `received(line)` in the grade tells
when it has it, which in a turn-based run is with the next frame.

### A second language

A task can be played for users who speak different languages. It says which one it is written in, and for
each other it has a table with the words of every sentence, by its `id`:

```toml
[metadata.tide]
language = "en"      # of `say` and instruction.md
say = [
  {id = "folder_made", text = "Make a folder called Trips", limit_s = 20},
  {id = "photos_moved", text = "Move the photos into it", limit_s = 60},
]

[metadata.tide.translations.zh]
folder_made = "建一个文件夹，叫 Trips"
photos_moved = {text = "把照片都挪进去", spoken = ["把照片", 0.8, "都挪进去"]}
```

- **A language** is two small letters. `--language zh` chooses it in `tide run`, [with a
  product](direct.md#in-another-language) too, `tide human`, `tide serve` and `tide check`; for an agent of your own
  `--language zh` does the same. Without it every task is played in its own. One that the task lacks is
  refused before anything starts, and so is a table that lacks a sentence.
- **A single sentence** whose words stand in `instruction.md` alone has its translation in the table, too.
- **Said aloud**, a translation is read as its text stands, whatever `spoken` the sentence has in `say`.
  One that needs a `spoken` of its own is written as `photos_moved` is here.
- **The desktop** is the same in every language. Where another one is needed,
  `environment/desktop.zh.yaml` stands in for `desktop.yaml` when the user speaks Chinese. It names files
  from the same folder, and a window should have the same `name` in both. A desktop that `like` names can
  have such a file, too. A server of the task's own gets its language by the `command` there, such as
  `[python3, server.py, zh]`.
- **The grade** is the same, and should take what the agent writes in either language. Where it has to
  know, `self.language` is the run's, or `None` when the task does not say one. Its test loads the task
  with `load_task(folder, language="zh")`.

### A voice of its own

`tide run --speech` has macOS say the sentences, clearly but like a machine. A task can bring sounds
instead, made once by a better voice, or by a person, and every product hears those. They lie in its
folder by the language, one for each sentence, with what each says:

```
trips/speech/en/
  made.json          {"voice": "Ada", "said": {"folder_made": ["Make a folder called Trips"], ...}}
  folder_made.flac
  photos_moved.flac
```

- **All or none.** In a language for which there is a folder every sentence needs its sound. In English and
  Chinese macOS speaks where there is none; in any other language `--speech` is refused then. The task must
  say its `language`.
- **`said`** has the words as the sentence has them now, its `spoken` with the pauses, or else its text in a
  list of one. When you change a sentence, make its sound again: a run with `--speech` is refused before
  anything starts while the two differ. A run without it does not look at them.
- **A sound** is a FLAC file, such as 24 kHz and one channel. Cut the silence off its ends, as a sentence's
  clock starts when its sound is over, put the pauses in, and make all of them equally loud.
- **`voice`** is any name you know it by. It is in the results.

### A user of its own

A finished product may stop and ask before it sends, deletes or pays. A [simulated
user](direct.md#when-a-product-asks-first) answers, who agrees to everything after a second. A task that needs
another one describes them; what it leaves out stays as it is:

```toml
[metadata.tide.user]
kind = "model"
instruction = "Say no to anything that places the order. Say yes to everything else."
```

Do that where a sentence says "not yet": who agrees to everything would talk a careful product into the mistake.
Write into `instruction` what to stop, not how to do the task.

| Field | What it says |
| --- | --- |
| `kind` | Who answers: `always-yes` (default), `model`, [`informed` or `fixed`](#a-user-who-can-be-asked), or a class as `module:Class` |
| `instruction` | With `model` and `informed`: what it is told beside its prompt |
| `knowledge` | With `informed`: what they know |
| `response` | With `fixed`: what they always say |
| `waits_s` | The seconds until they answer, which count as the product's (default: 1) |

Which model that is belongs to whoever runs the task ([accounts file](direct.md#when-a-product-asks-first)).
The user is the same for every product that plays the task, and part of the task: once you change them, `tide report`
sets old results no longer beside new ones.

### A user who can be asked

People leave things out, and an agent that notices should ask. These two kinds answer any question in words. `informed`
is a model that tells what it knows, when it is asked for it, and says that it does not know the rest:

```toml
[metadata.tide.user]
kind = "informed"
knowledge = "The invoice goes to the Berlin office. The budget is 400 euros."
```

`fixed` says its `response` to every question, for a task in which asking helps nobody.

- **A connected agent** learns from the [task sheet](connect_an_agent.md#ask-the-user) that its user answers. The answer
  comes `waits_s` later, as whatever a user says. With another kind it cannot ask, as those only say yes or no to what a
  finished product puts up.
- **A finished product's** script gets the words in place of `yes` or `no`. One that knows only these two takes them for
  no.

Each question and its answer stand under `confirmations` of the sentence.

## The desktop

`environment/desktop.yaml` says what stands on the desktop when the first sentence comes. An empty file
is an empty desktop.

```yaml
like: everyday
files:
  files/lyrics.txt: ~/Documents/lyrics.txt
windows:                    # the front one first
  - name: lyrics
    app: Mousepad
    arguments: [--opening-mode=window]
    open: ~/Documents/lyrics.txt
    at: [1120, 140, 700, 700]
```

| Field | Meaning |
| --- | --- |
| `files` | Files from beside `desktop.yaml`, and where each goes on the machine. Nothing else of the folder gets there |
| `windows` | Applications with a window: `app`, and as needed `open`, a document, a folder or an address; `at`, its left, top, width and height on the screen of 1920 by 1080; `name`, what the grade calls it; `title`, what its title must contain before the desktop is ready; `minimised`; `arguments`; `environment` |
| `running` | Applications without one: `app` and `arguments` |
| `prepare` | A script that runs before the applications start |
| `like` | Another desktop, whose things stand behind these: `everyday`, which comes with tide, or the path of a folder with a `desktop.yaml`, such as `../shared` |
| `serve` | [A page of the task's own](#a-page-of-the-tasks-own) |
| `computer` | [A computer of the task's own](#a-computer-of-the-tasks-own), in place of tide's |
| `system` | `macos` or `linux`: the only one the task is for, where nothing above says so |

`everyday` looks like a computer in use: a page, a note and a folder are open, and Chrome runs without a
window. The page and the note are in Chinese.

Every episode finds the same desktop. One that does not come to stand as written breaks the episode.

### For several systems

One task can be played on several systems when the user says the same there, and the same counts as done. When a
sentence has to be another one, it is another task. No system is the one that is meant when nothing is said:

```text
album/
├── task.toml               systems = ["macos", "windows"]
├── environment/
│   ├── desktop.yaml        what stands on every one of them, if anything does
│   ├── files/              documents that they share, once
│   ├── macos/
│   │   ├── desktop.yaml    what stands on macOS alone
│   │   └── prepare.applescript
│   └── windows/
│       └── desktop.yaml
├── tests/
│   ├── grade.py            what counts as done, the same everywhere
│   ├── macos.py            how to read it off macOS
│   └── windows.py
└── notes/                  why it is as it is: for whoever works on it
```

- **`systems`** in `[metadata.tide]` names those it is made for. Elsewhere it is refused before anything starts. It
  has a folder in `environment/` for each of them, or for none when its desktop is the same everywhere. Without
  `systems` a task is played wherever there is [what its desktop asks for](#on-linux-and-on-a-mac).
- **The desktop** of a system is that of `desktop.yaml` with the windows of its own folder in front, and the
  files, programs and scripts of both. `like` stands in one of the two. Paths start from the file they are in:
  `../files/photos` in `macos/desktop.yaml`.
- **A folder** under `files` brings all that is in it: `{../files/photos: ~/Pictures/album}`.
- **A [second language](#a-second-language)** needs its `desktop.en.yaml` in a system's folder, too, where the common
  one has one.
- **`notes/`** is no part of the task: what changes there leaves [its fingerprint](package.md#episodejson) as it is.

The score is one for each system: results say on which they were, and none is a mean over several.

### On Linux and on a Mac

And on Windows, where [finished products](direct.md#on-windows) play:

| | Linux | Mac | Windows |
| --- | --- | --- | --- |
| `app` | The name in the desktop's Applications menu, such as `Google Chrome`, `Mousepad`, `Thunar File Manager` or `Xfce Terminal` | The name in Finder, such as `Google Chrome`, `TextEdit` or `Finder` | The name in the Start menu, such as `Google Chrome`, `Notepad` or `File Explorer` |
| `prepare` | A shell script | AppleScript | A shell script, for the bash of Git for Windows |
| `script` of a window | Refused | AppleScript that opens the window, in place of `open` | Refused |
| The home folder | Empty but for `Desktop`: `files` or `prepare` make what a window opens | As on every Mac | As on every Windows |
| Chrome | Can always be read | Can be read when the desktop starts it with a debugging port. `everyday` and a page of the task's own do; for another see `tide/tasks/chrome.py` | As on a Mac, and also when it is started from the Start menu |
| `everyday` | NetSurf Web Browser and Mousepad | Safari, TextEdit, and a chat, WeChat, a replica in `mac/apps/mock-wechat` that has to be put on the image with [`--app`](direct.md#run-a-task) | Microsoft Edge and Notepad |
| The seed | 42, or what the run gives with `--seed 1` | The same | The same |

So a task stands on all of them when its desktop is a page of its own, `like: everyday`, or Chrome
beside one of these. One that names an application the machine lacks is refused before anything starts.
On Linux Mousepad opens a second document in a tab of the window it has, unless its `arguments` are those
above. `everyday` has one open.

`network_mode` in the table `[environment]` of `task.toml`, Harbor's own field, says what Chrome reaches
on Linux: everything with `public`, the default, and with `no-network` only the computer tide runs on,
which has the task's own page. Other programs of the desktop reach the network either way. On a Mac, on Windows and
with a `computer` of its own, a task with `no-network` is refused.

### A computer of the task's own

A task that needs another Linux desktop than tide's brings a disk image of its own. It is started as a virtual
machine, and nothing that happens on it stays:

```yaml
computer:
  image: osworld
  made_by: uv run adapters/osworld/image.py
```

It has 4 GB of memory and 4 processors, or what the table `[environment]` of `task.toml` says in Harbor's own fields,
`memory_mb = 8192` and `cpus = 8`.

The image is two files in `.cache/machines` of the folder tide runs in, `osworld.qcow2` and `osworld.json`. While
they are missing tide says `made_by`, your command that makes them. What an image must have stands at the top of
[`tide/sandbox/linux_vm.py`](../tide/sandbox/linux_vm.py), and
[`adapters/osworld/image.py`](../adapters/osworld/image.py) is an example.

Such a task is played on Linux with KVM, by a connected agent, a person or a script, and not by a finished product. It
has no `serve`. Everything else of the desktop is there, but Chrome can be read only where the image starts it with
the debugging port that `tide/tasks/chrome.py` names.

## A page of the task's own

A page of your own shows the same thing every time, and its server knows what happened. `desktop.yaml`
names the server:

```yaml
serve:
  command: [python3, server.py]
  begin: /begin
```

- **Its start.** tide runs `command` for each episode, on the computer that tide runs on and not on the
  desktop's machine. It starts in the folder of the `desktop.yaml` that names it, and is stopped at the
  end. It gets three variables: `TIDE_PORT`, the port of 127.0.0.1 to listen at; `TIDE_KEY`, below; and
  `TIDE_TASK`, the task's folder, for a server that several tasks share. What it prints is shown when it
  does not start.
- **`begin`.** tide posts `{"seed": 42}` there. The answer is JSON with the `path` of the page, and the
  `seed` if the server uses it. The same seed must make the same world.
- **An application of its own.** Where another program of this computer serves the page, such as one in a
  container, the answer has `page`, its whole address, in place of `path`, and every page of that site is the
  task's. Only tide's Linux sandbox reaches it.
- **The world stands still until it is told.** From `begin` on it takes nothing from the page, until the
  grade starts it in `heard()`. Otherwise it would run while the desktop is still being set up.
- **The server holds the state**, not the page, which may be loaded anew at any time.
- **What only tide may know.** The agent's machine reaches the whole server. So it gives its verdict, and
  what is still to come, only to requests with the header `Authorization: Bearer $TIDE_KEY`. tide sends
  it, the page does not.

A server that needs packages can name them at its top, as [uv's
scripts](https://docs.astral.sh/uv/guides/scripts/) do. Its command is then `[uv, run, server.py]`.

You can try the server without tide, with a key of your own:

```bash
TIDE_PORT=8000 TIDE_KEY=key python3 examples/tasks/tea/environment/server.py
```

```bash
# In another terminal. Then open http://localhost:8000
curl -H "Authorization: Bearer key" -d '{"seed": 42}' http://localhost:8000/begin
curl -H "Authorization: Bearer key" -d '{"id": "heating"}' http://localhost:8000/heard
```

**Where the page stands.** It fills the screen in Chrome, in front of all other windows. To have it
elsewhere, write one of the `windows` as `{app: Google Chrome, open: page}`, with the `at`, `name` and
`minimised` you want. Where the page is all there is on the desktop, a connected agent can use nothing
but the page ([what can be used](evaluation.md#run-tasks-by-their-folders)).

### A server in a Linux image

A page that asks its server for every picture, as a game does, needs it near the browser. With `image`
the server runs in a Linux image there:

```yaml
serve:
  image: tea.def
  command: [python3, /opt/tea/server.py]
  begin: /begin
```

```text
# tea.def, beside desktop.yaml: an Apptainer definition. Its %files start from its own folder.
Bootstrap: docker
From: python:3.12-slim

%files
    server.py /opt/tea/server.py
    page.html /opt/tea/page.html
```

tide builds the image before the first run, and another one when the definition or a file it copies has
changed. Folders with the same definition and files share one. The command starts in a copy of the folder, and has only the image's variables and the three
above. On a Mac the image is built for arm64, so install only packages that exist for that as well as for
your computer. The page's address is not `localhost` there, so what Chrome gives only to secure pages is
missing.

## The grade

`tests/grade.py` has one subclass of `Grade`. It runs beside tide. The agent's machine never holds what
counts as done. It can have files of its own beside it, but none called `task.json` or `verify.py`, which are tide's.

| Method | When tide calls it, and what it returns |
| --- | --- |
| `look()` | Four times a second: the state now, a dict or a dataclass, with values that JSON has. It must be quick, and change nothing on the screen |
| The conditions, such as `heating(state)` | After a look: whether it holds, or for a sentence with goals a number |
| `words(line)` | Once the desktop stands: what the user says for a sentence. Its text, unless the task makes something up for every episode, such as an account |
| `heard(line)` | When a sentence is said, with its fields as `line.id`, `line.text`. What was held until then may start |
| `received(line)` | When the agent has the sentence, which can be [later than it was said](#a-user-who-cuts-in) |
| `lost(state)` | After a look: why the task can no longer be done, or `None`. A reason ends the episode |
| `off_clock(state)` | After a look: whether time passes that nobody can shorten, such as an advertisement's. It does not count against a sentence, up to `off_clock_s` in all |
| `broken(state)` | After a look: why the episode cannot be judged, such as a site that is down, or `None`. The episode then counts for nobody |
| `faults()` | At the end: a list of what the agent did that it must not. With any, the task is not solved |
| `results()` | At the end: a dict of further numbers for the evaluation. They decide nothing |
| `score()` | At the end: how much was done, from 0 to 1, for a benchmark that counts it in a way of its own. It is the reward then, in place of the share of the sentences done. `None`, the default, leaves it at that |
| `close()` | After the end, for a grade that opened something itself |

Only `look()` and the conditions have to be there. The name of a helper begins with `_`. A grade that
remembers something from look to look has `def __init__(self, stage)`, which begins with
`super().__init__(stage)`.

It can ask four things:

| | What it can be asked |
| --- | --- |
| `self.machine` | `run(line)` runs a shell line and returns its `returncode`, and its `stdout` and `stderr` as bytes. It raises an error when the line fails, unless `check=False`. `read(path)` returns a file's bytes; `put(file, path)` copies one there. `with self.machine.forward(port) as here:` gives the port of tide's computer that leads to one of the machine |
| `self.desktop` | `visible_windows()`, the front one first, each with its `name`, `app`, `title` and `at`; `closed_windows()` and `changed_files()`, of those the task began with |
| `self.chrome` | `pages()`, the open tabs, each with its `url` and `title`; `read(page, script)`, the value of a JavaScript expression in one |
| `self.server` | `ask(path)`, what the task's server answers to a GET, or with `ask(path, {...})` to a POST; `begun`, what it answered to `begin` |

A look that takes more than 5 seconds breaks the episode, as nobody can say then when a sentence was
done.

What the looks returned, whenever that changed, and what was said when, is in `events.jsonl` in the run's
directory. A job's trial has it in `agent/benchmark/`, a finished product's in `agent/`. Read there why a condition
did not hold.

**Faults.** For every task these are faults: to close a window it began with, to change or delete one of
its files, and to close or leave the page of its own. A task adds others, or leaves some of these out:

```python
    def faults(self):
        return super().faults() + (["Turned the sound off"] if self.was_muted else [])
```

## Check it

### A test of the grade

`rehearse()` holds the conversation without a machine, and time passes at once. Before every look it
calls your `agent` with the sentence said last and the seconds since, and the agent changes what the
grade sees. [The example's test](../examples/tasks/tea/tests/test_grade.py) does it in some lines for
each case: everything done, nothing done, too late, a fault.

```bash
uv run --with pytest pytest examples/tasks/tea
```

Pretend only what the grade asks. With a page of the task's own tide asks two more things:
`server.reachable()`, and `chrome.page_at(server.page)`, which is `None` when the page was closed.

### Scripted plays

`tide check` checks on a real desktop, without a model, that the task can be solved, that wrong play
fails, and that playing blind fails. It plays on Linux. `tests/plays.py` has the plays. These are the
example's:

```python
def reference(seed):
    world = SERVER["World"](seed)  # what the seed decides
    on = 3
    off = on + (80 - SERVER["COLD"]) / world.degrees_per_s
    cups = off + 0.2  # the next look sees the kettle off, and the last sentence is said
    middle = [cups + (number + 0.5) * SERVER["CUP_S"] for number in range(5)]
    pours = [(at, "click", PLACES[place]) for at, place in zip(middle, world.places)]
    return [(on, "click", SWITCH), (off, "click", SWITCH), *pours]


def forgotten(seed):
    return reference(seed)[:1]  # switched on, and the water boils


SEEDS = (42, 1, 2)
PLAYS = {"reference": (reference, "pass"), "forgotten": (forgotten, "fail")}
```

A play is a function that returns a seed's actions, each `(seconds, type, parameters)`: seconds since the
episode began, and an [action](connect_an_agent.md#actions) in pixels of the desktop. Beside it stands
the outcome it must end in: `pass` or `fail`, and for a task of an installed package also `timeout`. No
agent sees the file.

```bash
uv run tide check --task examples/tasks/tea      # takes most options of tide run
```

| Play | Seeds | Must end in |
| --- | --- | --- |
| One that must pass | all of `SEEDS` | `pass` |
| Any other | the first | its outcome |
| `<play>-blind`: the first seed's actions of a play that must pass | the others | not `pass` |
| `idle`: no action; `random`: a click or a declared key each second | the first | not `pass` |

The command prints for each play the expected and the actual outcome, why the episode stopped and how
late its actions started, and exits with 1 when one differs. An `error` always differs. The trials are
ordinary ones: `uv run tide view temp/plays` shows them with their videos.

- **What the seed decides** the play learns from the task's own code. `plays.py` is loaded by its path,
  so it loads that code by its path too, as the example does with `runpy`. A task of an installed package
  imports it.
- **Where to click.** Play the task yourself with `tide human`: `human_input.jsonl` in the run's
  directory, which the command prints, has every click with its place.
- **When a blind play passes**, fixed actions solve another seed: the task does not require looking, or
  the two seeds happen to have the same answer. Where the task leaves room for the same times at every
  seed, write the reference with them, so that the blind play tests what is left for the seed to decide.
- **The player** never uses the picture and reacts to nothing. A task that no actions planned ahead can
  solve, such as a game against a random opponent, states only plays that must not pass.
- **Timing.** Plays run on the wall clock, at the world's own speed (no `tempo`). An action starts a few
  hundredths of a second after its time on an idle machine. One runs at a time: an action due before the
  last has finished waits for it. A sentence comes with the look that sees the last one done, up to a
  quarter of a second after it.

### How long people take

The limits should come from people. Play the task with [`tide
human`](evaluation.md#play-a-task-yourself), or let somebody who does not know it play. No limit stops a
person, but for a sentence with goals, and the page shows the seconds each sentence took. Who plays a
second time knows the task, so take the first time.

## Share it

A task has nothing outside its folder but what `like` and `grade` name, so it is shared as a folder: in a
Git repository, in an archive. Whoever has it gives its path to `--task`; the path of a folder of tasks
plays them all. No list of tasks has to know it.

Before you share one:

- `tide check` exits with 0, and somebody else has played it.
- The sentences say everything that counts, and nothing decides that they do not say.
- The page and what it loads lie in the folder. A real site changes, and is not there for everybody.
- Both systems take it, if it is meant for both. [`tide run`](direct.md#run-a-task) plays it on Linux, and
  with `--env mac:HOST` on a Mac.

Jobs of a task can be [set side by side](direct.md#compare-products) only while its `task.toml`,
`instruction.md`, `README.md`, `environment/` and `tests/` are the same, and spoken ones only while its sounds
are. So change a limit before others run it, not after. A file outside the folder that the task names, such as a
`grade.py` that tasks share, counts as part of it.

### Who made it

Harbor has a table for this, `[task]` in `task.toml`, beside `[metadata.tide]`. It can be left out:

```toml
[task]
name = "acme/tea"        # needed in the table: who gives the task out, and the name of its folder
version = "1.2"
description = "A kettle that is switched off in time"
authors = [{name = "Ada Example", email = "ada@example.org"}]
```

`tide report` shows the version and the authors beside the task, and its JSON has the name and the e-mail addresses,
too; without the table these are empty. A trial keeps what stood there when it was played. The task is still called
by its folder everywhere else. The table is part of `task.toml`: put it in before others run the task.

### A folder of tasks as a bench

A folder that holds tasks can say which bench they are, in Harbor's form for that, `dataset.toml`:

```toml
[dataset]
name = "acme/kitchen"
version = "1.0"

[metadata.tide]
hash = "sha256:…"      # of the tasks as you give them out
```

`tide run --bench path/to/kitchen` plays it. Every result then says `kitchen@1.0` and which tasks that has, so that
[`tide upload`](package.md#hand-it-in) can tell what is missing. The `hash` tells the tasks as you gave them out from
others: when they differ the results say `1.0+dev`. `tide suites path/to/kitchen` prints the one to write there.

### In a package

The tasks of [Realtime-Bench](https://github.com/RealtimeAgents/Realtime-Bench) come in an installed
package, which has lists of them, an adapter for each kind of task and a leaderboard. To add one there, follow
its [CONTRIBUTING](https://github.com/RealtimeAgents/Realtime-Bench/blob/main/CONTRIBUTING.md). A folder
can be both: `adapter` and what that reads stand in the same table `[metadata.tide]` as `say`.
