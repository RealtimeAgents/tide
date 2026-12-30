# Skydive-Arena

Thirteen games in the browser that do not wait for the player, from the paper on MiniSkydive
([arXiv 2612.35593](https://arxiv.org/abs/2612.35593),
[code](https://github.com/MiG-NJU/MiniSkydive/tree/6b1879aba6bfd1e5c805eb148313190ae6629417/skydive-arena)).
Each is a ladder of five levels, the cups ten rounds, and its own page scores it from 0 to 1000.

```bash
uv run adapters/convert.py skydive_arena --output temp/skydive_arena            # the six that need no sound
uv run adapters/convert.py skydive_arena --output temp/skydive_arena --sound    # all thirteen
uv run tide run --bench skydive_arena ...
```

## Which tasks

| Task | Its number | Without sound |
| --- | --- | --- |
| `skydive-cups`, `skydive-penguin`, `skydive-foley` | A1, A2, B3 | Yes |
| `skydive-studio`, `skydive-festival`, `skydive-duet` | C2, D2, E1 | Yes: what is said or played is also shown |
| `skydive-that`, `skydive-chorus`, `skydive-stop`, `skydive-courier`, `skydive-desk`, `skydive-mask`, `skydive-robot` | B1, B2, C1, D1, E2, E3, E4 | No: something that counts is only heard, in the last two from level 3 on |

Few agents hear, so the seven are written only with `--sound`, or when `--task` names one. Tide gives them to a
connected agent [that hears](../connect_an_agent.md#sound), and to a finished product. `origin` in `task.toml` has the original's
number, and whether the task needs sound.

**What was tried**, on Linux, by scripts that `uv run tide check --task ...` runs from `tests/plays.py`: three
tasks, of which only the cups were checked in full ([`checked.txt`](../../adapters/skydive_arena/checked.txt)). There the right play has 877, a wrong one 263, one at random 123, none 0.
With Foley the right play has 937; its failing plays were not run. The penguin's right play has not passed
yet: 660 at best, where 700 is needed, and less on a busy computer, as its world falls behind there. So `tide check`
reports a mismatch for it. The task itself can be done: the agent below had 798. An agent, Codex with GPT-6.3 Astra over MCP, played all thirteen once: a mean of
512, of 560 in the six without sound and of 472 in the seven with it.

## The score

It is the page's own, read off the record it keeps: the mean of the five levels, or for the cups the sum of
ten rounds. The reward is that number divided by 1000. `results` in the evaluation has it as it is, with each
round and how many the page calls passed. `pass` means 700 or more, the page's usual mark for a level. The page
has a score only for a test played to its end, and so has the task. The episode ends with the test.

## What is different from the paper

- **The same**: the pages, the whole ladder, the official set of seeds (tide's usual seed, 42; any other
  makes a set of its own), the English track, and the words to the agent, which are the page's own prompt.
- **The start.** In the paper the agent reads the page and presses Start. Here the first level begins as the
  task is said, so the seconds an agent takes to read it are lost to it.
- **The screen** is 1920 by 1080, not 1280 by 800. The game is drawn 1.3 times its size, there 1.2 times.
- **What the agent gets** in these six is the picture alone, as in the paper, but no sound. The words are the page's own all the
  same: five of the six tasks say "use only screen, audio, mouse and keyboard".

So a `score` can be set beside the paper's table for the same game, with these in mind. An average over the
six is no average over the thirteen.

A task has Chinese, too (`--language zh`): the sentence, the page, and by the page's own rule another
world from the same seed.

## Found in the original

- Doing nothing is worth a little with the penguin: 39 of 1000 for the way to the first gap.
- The penguin's world falls behind the clock when the browser draws fewer than 20 pictures a second.
- Foley, Studio, Festival and Duet are void once the page's sound is turned off, though nothing in them has to
  be heard.
- A page that is hidden makes the round void. In the five-level games the test then ends without a score, and
  the task is lost; with the cups that round counts 0.

The original is under the Apache License 2.0.

```bibtex
@article{nie2026miniskydive,
  title   = {MiniSkydive: Exploring Open-Source Full-Duplex Agents for Real-Time Computer Use and Interaction},
  author  = {Nie, Chang and Liu, Xiaoyu and Ji, Yuhao and Dong, Shaoqi and Du, Yuxuan and Fu, Chaoyou},
  journal = {arXiv preprint arXiv:2612.35593},
  year    = {2026}
}
```
