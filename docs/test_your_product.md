# Test your own product

You make an application that works a computer by itself, as Skydive does, and want to know how it does on real-time
tasks. This page goes from nothing to a result that you can publish. Each step links to the page with the details.

## 1. Set up

You need a Linux computer with tide ([what it takes](get_started.md#what-you-need)), and for a Mac application a Mac with
Apple silicon that this computer reaches over SSH without a password, with 60 GB free. The Mac you work on will do: your
application runs in a virtual machine there, and nothing on the Mac itself changes. An application for Windows runs in
one on the Linux computer ([what that takes](direct.md#on-windows)).

```bash
git clone https://github.com/RealtimeAgents/tide.git
cd tide
cp accounts.example.yaml accounts.yaml
```

In `accounts.yaml` say which account your application's model is asked with: a ChatGPT plan or a key of OpenRouter's
([accounts](direct.md#run-a-task)).

## 2. Describe your product

Make a folder with four files. This is all of it for an application that a command can give a task to:

```
my-product/
  product.yaml
  install.sh
  start.sh
  run.sh
```

```yaml
# product.yaml
name: my-product
version: 1.4.0
source: https://github.com/me/my-product
applications: [/Applications/My Product.app]
permissions: [accessibility, screen]      # what a user would allow it
models:
  openrouter: openai/gpt-6.1-terra        # the model it uses, for each type of account it takes
```

```bash
# install.sh: once, while the virtual machine's image is made
set -eu
curl -fsSL -o /tmp/my.zip https://github.com/me/my-product/releases/download/v1.4.0/MyProduct.zip
ditto -x -k /tmp/my.zip /Applications
```

```bash
# start.sh: before every episode. What a user does in its first window: sign in, choose the model
set -eu
defaults write com.me.my-product model "$TIDE_MODEL"
open -g -a "/Applications/My Product.app" --env OPENROUTER_API_KEY="$OPENROUTER_API_KEY"
```

```bash
# run.sh: each time the user says something. It returns when your product is done
exec "/Applications/My Product.app/Contents/MacOS/my-product" do "$TIDE_INSTRUCTION"
```

Most applications have no such command. Copy from one of those that come with tide, in
[`tide/direct/products/`](../tide/direct/products):

| Yours can be told what to do through | Begin with |
| --- | --- |
| a command | `lighten` |
| a socket, or a server on the machine | `freefall` |
| the text field of its window alone | `airglide` |
| a window that is a web page inside, as in Electron | `anydive` |

Leave your product as you deliver it. Where it asks the user before it goes on, have it
[ask tide's user](direct.md#when-a-product-asks-first) instead of switching the question off. The other files and
all the variables are in [Add a product](direct.md#add-a-product). For one that runs on Linux or Windows see
[A product on Linux](direct.md#a-product-on-linux) and [A product on Windows](direct.md#a-product-on-windows); it needs
no Mac.

## 3. Try one task

```bash
uv run tide setup --agent ./my-product --env mac:my-mac      # the first time it downloads macOS, 24 GB
uv run tide run --agent ./my-product --env mac:my-mac --task examples/tasks/tea
uv run tide view jobs                                      # the film, with what was said and when it was done
```

When it does nothing, look at `agent/start.log` and `agent/run.log` in the trial's folder: they have what your scripts
printed. `--vnc` lets you watch.

## 4. Run a benchmark

The 15 tasks of [Realtime-Bench](https://github.com/RealtimeAgents/Realtime-Bench), beside tide's folder. `--bench` takes
their path; in Realtime-Bench's own folder, where they are installed, it is `--bench realtime-bench`:

```bash
git clone https://github.com/RealtimeAgents/Realtime-Bench.git ../Realtime-Bench
uv run tide run --agent ./my-product --env mac:my-mac --bench ../Realtime-Bench/tasks --seed 1 -k 3
uv run tide report jobs/JOB
```

`--seed 1` makes the worlds that the leaderboard uses. `-k 3` plays each task three times, as one time says little: the
same product often passes a task once and fails it the next time. [Fourteen other benchmarks](benchmarks/README.md) can be played the same way. Run one episode at a
time, with nothing else at work on the Mac: a busy computer makes your product slower.

What the numbers mean is in [The score](direct.md#the-score), and what is held against a product and what is not in
[What counts against the product](direct.md#what-counts-against-the-product).

## 5. Publish it

Put all of it into one package: the score, a film of every episode, your folder, and what it ran on.

```bash
uv run tide pack jobs/JOB
uv run tide upload packages/PACKAGE.tar.gz
```

Look through the package before you upload it: it shows the screen of every episode
([before you hand it in](package.md#before-you-hand-it-in)). `tide upload` hands it in for the leaderboard. It takes all 15
tasks, three times each, and opens a page on which you say who you are ([more](package.md#hand-it-in)). Questions:
**realtime-agents@utlists.utexas.edu**.

Anybody who has the package can check it with `tide verify`, and play some of the episodes again with the folder in it.
With your own report of the numbers, name the version of your product, the model, and the `tide` version that the package names.
