# MiniWoB++

[MiniWoB++](https://miniwob.farama.org) has small web pages of 160 by 210 pixels, each with one thing to do:
click a button, fill in a form, drag a shape, find an email. An instruction stands in a yellow box at the top and
changes with the seed. A page gives 7 to 30 seconds, most of them 10.

**Is it real time?** The countdown runs while the agent thinks, but most pages stand still. On five something
moves or has to be waited for: `button-delay`, `chase-circle`, `moving-items`, `simon-says` and `stock-market`.
They have `moves = true` in their `task.toml`.

```bash
uv run adapters/convert.py miniwob --list
uv run adapters/convert.py miniwob --output temp/miniwob
uv run tide human --task temp/miniwob/click-test
uv run adapters/convert.py miniwob --output temp/miniwob-60 --set limit_s=60     # a minute for nearly every page
```

`chase-circle` and `moving-items` end by themselves after ten seconds also then, and `stock-market` has no more prices.

**The tasks.** 127 of the 130 pages. `hover-shape` is left out, as nothing one does there is ever rewarded, and so are
`click-pie` and `click-pie-nodelay`: in today's Chrome their menu takes no click once it has unfolded. The
copies of airlines' sites (`flight.*`), which are larger and judged by the share of a form's fields, are not taken.

**The score** is the page's own reward without its deduction for time. It has to be 1, as in the library's
`get_binary_reward`, which most papers use. On eight pages the reward says how near an answer came and hardly
ever is 1. There it has to be 0.8 to 0.95, and on `chase-circle` and `moving-items` 0.5; the library leaves this
value to its user, and ours are in [`adapter.py`](../../adapters/miniwob/adapter.py) with their reasons. `results` in the evaluation has
the page's `reward`, with the deduction, and `raw_reward`, without it, for another way to count.

**What is different here**

- **The size.** The page is shown in the middle of the screen, four times as large on tide's Linux desktop. It is
  drawn at that size and not blown up, and takes clicks and keys as before. Only the lists of `choose-list` and
  `form-sequence-3` open in small print, as the browser draws them itself.
- **What the agent sees.** The picture alone. The library also gives the instruction as text and the page's
  elements, and many published results use these. The user here says "Do what the yellow box at the top of the
  page says", as the words are not there before the start.
- **The start.** The countdown begins when the user has spoken, not with a click on START. It is over after the
  first answer; the page does not offer another round.
- **The clock.** As in the library, the page does not wait for the agent. Ten seconds are two or three looks for a
  slow model. The library has no option for the limit; `limit_s` sets the variable in its pages that holds it.
- **Five sentences.** On `email-inbox-nl-turk` and `email-inbox-forward-nl-turk` people wrote the instructions, and
  in five of them the two names stand the wrong way round: who does what they say is told it was wrong. Here they
  say what the page looks for.
- **The seed** goes into the page's own generator, as the library's `reset(seed=...)` does.

So success rates are the same measurement as the paper's for an agent that works from pixels within the page's
own limit. With `limit_s` they compare with those who lifted the limit.

The authors publish it under the MIT licence.

```bibtex
@inproceedings{liu2018reinforcement,
  author    = {Evan Zheran Liu and Kelvin Guu and Panupong Pasupat and Tianlin Shi and Percy Liang},
  title     = {Reinforcement Learning on Web Interfaces using Workflow-Guided Exploration},
  booktitle = {International Conference on Learning Representations (ICLR)},
  url       = {https://arxiv.org/abs/1802.08802},
  year      = {2018}
}
```
