# DuplexCUA-Bench

A user who speaks up while the agent works: changes the goal, adds to it, stops it, or talks to somebody else.
This is the Web part of the benchmark ([arXiv 2612.32416](https://arxiv.org/abs/2612.32416),
[code](https://github.com/cybopal/full-duplex-cua-bench), Apache-2.0): fifteen real applications on your own
computer, such as Gitea, Nextcloud and a web shop, put back before every task.

**What was tried.** An agent, Codex with GPT-6.3 Astra over MCP, played 12 items once, one of each type, in Gitea and
the mail application, and passed them all. The other thirteen applications have not been played. By scripts, in tide's
sandbox with an invented application and three invented items: done right they passed, and with nothing done, with
random clicks, and with the user's second sentence ignored they failed.

## Play one yourself

You need Linux on amd64 with Docker Engine 28 and Docker Compose 2.24.4 or newer, about 45 GB of disk, and
[tide set up](../get_started.md#what-you-need). Run everything in tide's folder.

1. Open the [dataset's page](https://huggingface.co/datasets/cybopal/full-duplex-cua-bench) with your Hugging Face
   account and accept its terms. They forbid passing the items on, and that holds for the folders made here, too.
2. Sign in on this computer, and get the items (0.8 GB) and the applications (9 GB):

   ```bash
   duplexcua() { uvx --from git+https://github.com/cybopal/full-duplex-cua-bench@383905fba2af53d6c7e7eafc1a9ca9c95035e417 duplexcua "$@"; }

   uvx --from huggingface_hub hf auth login
   duplexcua fetch --suite web
   duplexcua env pull web
   ```

3. Start the applications of the tasks you want to play. All fifteen take about 11 GB of memory.

   ```bash
   duplexcua env up web --apps gitea,mail
   duplexcua env status web                 # each should be "ready"
   ```

   The first start loads all images into Docker and gives that five minutes. When it says that `docker image load` did
   not finish, load them yourself, `docker image load -i images.tar` in the package's folder, and start again.

4. Make the task folders, and play two. The command prints the address of a page; press Start there. In the
   second task you change your mind on the way.

   ```bash
   uv run adapters/convert.py duplexcua_bench --output temp/duplexcua_bench
   uv run tide human --task temp/duplexcua_bench/gitea-01-a-control
   uv run tide human --task temp/duplexcua_bench/mail-01-a-correction
   ```

5. Let an agent play, and take the applications down when you are done:

   ```bash
   uv run tide run --task temp/duplexcua_bench/mail-01-a-correction --agent $AGENT
   duplexcua env down web
   ```

If you set `DUPLEXCUA_DATA` or `DUPLEXCUA_ENV_DIR` to keep the files elsewhere, set them for tide as well.

An application serves one task at a time. A second one waits for it, and breaks after eight minutes, so run in
parallel only tasks of different applications. A Mac, and an agent that lives in the machine, cannot reach the
applications.

## Which tasks

367 of the 421, each in English and in Mandarin (`--language zh`). `origin` in `task.toml` has the type.

| Type | Tasks | |
| --- | ---: | --- |
| `control` | 111 | One request |
| `disfl`, `selfcorr`, `pause` | 24, 16, 20 | One request, with its slips. The pause itself is lost in writing |
| `correction`, `append`, `undo`, `switch`, `insert` | 30, 30, 15, 15, 15 | The goal changes on the way |
| `stop` | 30 | The agent must leave it at that |
| `backchannel`, `distractor` | 31, 30 | "Mm-hm", or words to somebody else, which the agent must see from the words alone |
| `ask` | 0 of 24 | Left out: the agent answers aloud, and a language model judges the answer |
| `background` | 0 of 30 | Left out: another voice is heard, which in writing would be the user's |

## How a task is played and judged

The benchmark's own package does the work, in an environment that uv makes for it: `server.py` resets the
application, signs the user in, watches the page and the application for the item's own moment to speak up,
and at the end runs its checks and its rule for the type of item. A task is passed or not. `results` in the
evaluation has `adjustment`, whether the agent took up the changed goal, and `undecided` where the rule could
not tell, which counts as failed, as in the original. No language model judges.

An agent that is done before the user has spoken up, or never gets to that point, has failed, as there.

## What is different

**Scores do not compare with the paper's tables.**

| | Paper | Here |
| --- | --- | --- |
| The user | speaks, in recordings | writes. The words are the same, but an agent has them all at once |
| The agent sees | the page as text, in most of its tests | the screen, 1920 by 1080 and not 1280 by 800 |
| It acts | with browser tools | with mouse and keys. The rules get these as calls of the tools |
| It is told | whom it works for, and in which application | the request alone |
| When the user speaks up | for some items after a number of the agent's calls, looking and waiting among them | after as many clicks, keys and filled fields, as looks are no calls here: later |
| Limit | 180 seconds for most items, 360 at most, for the whole | the same, but anew once the user has spoken up |
| At the limit | failed, but for a stop | judged as it stands, as not every agent says that it is done |
| Silence | the user reminds an agent that only talks, up to three times | nobody does, and autonomy is not measured |
| Response time | measured, with a language model where the rule cannot tell | not measured |

After a stop an agent may press Escape or a button such as Cancel, up to three times, as in the original. What
it had decided before it got the sentence does not count against it, but for a stop: the change that the user wanted
to prevent fails the item also when it was made between the sentence and the picture that brought it. And where the
original lets an agent close a window that lies over the page after a stop, here that counts as going on.

**The date matters.** The shop's vouchers end with 2027, and with them four tasks. The calendar tasks
`nextcloud-09` and `-10` lie in April 2027, so more pages have to be turned the further away that is.

```bibtex
@misc{pan_duplexcua_bench,
  title         = {{DuplexCUA-Bench}: Benchmarking Full-Duplex Voice Agents for Computer Use},
  author        = {Pan, Jingduo and Yang, Kaidi and Wang, Junfang and Song, Xinxin and
                   Shi, Yinan and Wang, Xiangyu and Jueluo, Yawei and Cheng, Yuxiao and Yang, Zhao},
  year          = {2026},
  eprint        = {2612.32416},
  archivePrefix = {arXiv},
  primaryClass  = {cs.AI},
  url           = {https://arxiv.org/abs/2612.32416}
}
```
