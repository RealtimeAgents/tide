# Gym-Anything-RT

100 small games in a web page that go on while the player thinks: catch a letter as it passes, land a ball
on a drifting green, hold a winch against a current ([arXiv 2610.37567](https://arxiv.org/abs/2610.37567),
[code](https://github.com/gym-anything/gym-anything-rt), MIT).

```bash
uv run adapters/convert.py gym_anything_rt --output temp/gym_anything_rt
uv run tide run --task temp/gym_anything_rt/ballast-lantern-d1 ...
```

**Tasks: 198.** 99 of the 100 games, each at the easiest and the hardest of its five difficulties (`-d1`,
`-d5`), acted on in full: with drags and held keys, not with the buttons that replace them. `DIFFICULTIES`
and `INTERACTION` in `adapter.py` choose others.

Left out:

- Reverse Identity Gate, which is played across tabs that it opens. A connected agent can use only the
  task's own page.
- The 100 counterparts that wait for the player. They do not test real time.

**What is the original's.** The games, the words of each task with what the benchmark tells every agent, the
making of each challenge from the seed, and the scoring: the game's server grades a submission, and its
verifier has the last word, as in the paper. After a failed submission the game goes on, most often with a
new challenge. In about half of the games the task says that the first failure is final; the episode runs on
to its limit all the same.

**What is different**

| | Paper | Here |
| --- | --- | --- |
| Clock | live, slowed or paused | live only: the page stands still until the task is said, and never again |
| Limit | 100 steps and 6 hours; 10 minutes for the finished product it tested | the play time that the benchmark gives each game, 60 to 600 seconds, mostly 90 to 180. The paper's runs had it switched off. `LIMIT_S` sets another. In `popup-exorcist-v3`, `fluke-census-v3` and `firewatch-fold-v3` it is also the game's own clock, which starts with a click: the time to read is lost there |
| Score | when the agent says it is finished | at the first success |
| Screen | the page alone on 1920x1080, in four games 1280x720 | Chrome's window on such a screen, so about 110 pixels less in height |
| Agent | several actions in a step, a screenshot after each step | as its agent card says |

So scores do not compare with the paper's. Its table is for difficulty 5 (`-d5`), without a limit in seconds
for the models it tested.

**The server** runs in a Linux image with nothing but Python, about 40 MB. Its answers, its verdict and its
clock are only for tide. But the page has to know the challenge that it draws, and it reports what was done.
So a program on the agent's machine that reads the page's data or reports in its place could cheat, as in the
original.

**What was tried.** `checked.txt` lists the tasks played in the sandbox, without a model: the right play
passes, a wrong one, random clicks and doing nothing do not. The scripts of the first two are not here: `tide check`
repeats the last two. Of the others only the servers were started: each
makes the same challenge again from the same seed. An agent, Codex with GPT-6.3 Astra over MCP, played 21 games once at
difficulty 1 and once at 5, and passed 12 and 2. At 5 the paper has 8 to 9 % for GPT-6 Astra.

```bibtex
@misc{aggarwal2026gymanythingrt,
  title         = {Gym-Anything-RT: Scaling Real-Time Environments for Vision-Language Agents},
  author        = {Aggarwal, Pranjal and Welleck, Sean},
  year          = {2026},
  eprint        = {2610.37567},
  archivePrefix = {arXiv},
  primaryClass  = {cs.LG},
  url           = {https://arxiv.org/abs/2610.37567}
}
```
