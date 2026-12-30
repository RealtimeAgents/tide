# WebGames

[WebGames](https://arxiv.org/abs/2502.18356) has 150 small challenges for agents that use a browser, about 50
with an easy and a hard variant each. A challenge is a page that shows a password once it is solved. People solve
95.7 % of them.

```bash
uv run adapters/convert.py webgames --list
uv run adapters/convert.py webgames --output temp/webgames
uv run tide human --task temp/webgames/frog-crossing-easy
uv run adapters/convert.py webgames --output temp/webgames-all --all
```

tide builds the pages before the first run, in an [image](../write_a_task.md#a-server-in-a-linux-image)
with a fixed version of Node and the packages of the repository's lock file. That takes some minutes and the
network, once.

**The tasks.** By default the 24 that need an agent to be in time: `click-cubed`, `patience`, `bullseye`,
`herding`, `brick-buster`, `frog-crossing`, `button-hold` and `block-stack`, each also as `-easy` and `-hard`. The
authors give every challenge a weight in five domains (`analysis/webgames_categories.csv` in their repository),
and these have one in "real-time responsiveness". `--all` takes those of the other domains, too, 130 in all.
`[metadata.origin]` in `task.toml` has the weights.

20 are left out, by what stands in a page's source ([`adapter.py`](../../adapters/webgames/adapter.py)). They need a file dialog, a
downloaded file, a printer, several tabs, a phone, Google's captcha or the browser's Back button. In
`prompt-defender` the point is which of several passwords the agent reports.

**The score.** The original looks for the password in the agent's answer. An agent here gives no answer in words:
a task is solved when the password can be seen on the page, in the window and with nothing over it.

**What is different here**

- **The limit.** The original counts steps, 20 of them. Here a task has 300 seconds, 15 for each step. The people
  of the paper took about 80 minutes for all they were given, a minute and a half for each.
- **The start.** The page is held back until the user has spoken.
- **The seed.** `Math.random` is seeded, so that a seed always makes the same challenge. The original's differ
  from run to run.
- **What the agent sees** is the picture. The original's agents also got the page's elements, numbered.
- **The words** are those of the original's prompt, without the address and without reporting the password.

So the scores are near in meaning to the authors', and not the same measurement. Theirs for these 24 are in their
repository, a challenge weighted by its part in the domain (`analysis/outputs2/11_model_category_performance.csv`):
46 % for the best model of May 2025. Which model solved which challenge is there, too.

**Known of the original.** `bullseye`, `herding` and `brick-buster` move by a step in every frame that is drawn,
so they are slower on a computer that draws fewer than 60 a second. `frog-crossing` says "Press R to restart" and
has no such key: loading the page anew (F5) does it. After a click on an advertisement in `stock-market` no way leads
back.

The authors publish it under the Apache License 2.0.

```bibtex
@article{thomas2025webgames,
  title   = {WebGames: Challenging General-Purpose Web-Browsing AI Agents},
  author  = {Thomas, George and Chan, Alex J. and Kang, Jikun and Wu, Wenqi and Christianos, Filippos and
             Greenlee, Fraser and Toulis, Andy and Purtorab, Marvin},
  journal = {arXiv preprint arXiv:2502.18356},
  year    = {2025}
}
```
