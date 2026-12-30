# GameDojo

[GameDojo](https://arxiv.org/abs/2611.30771) has 120 boss fights in 20 well-known games, which its authors made
anew as web pages: side-scrollers, shooters, sword fights, bullet hell, car races. It tests how well an agent
plays with keyboard and mouse while the game does not wait. Who does nothing is dead after a few seconds in many
of them.

```bash
uv run adapters/convert.py gamedojo --list
uv run adapters/convert.py gamedojo --output temp/gamedojo
uv run tide human --task temp/gamedojo/terraria-king-slime-easy
```

**The tasks.** 114 fights of 19 games, each at two of the original's three tiers, the car races only with `--all`: `normal`, its runner's
default, and `easy`, where a boss has a fraction of the health. Minecraft's six are left out: its page needs a
Python server that draws with OpenGL.

**The score** is the original's, read from the page's own state. A win passes. The reward is its `boss_damage`:
the share of the boss's health that is gone at the end, 1 for a win. When the player dies the episode is over.
`results` in the evaluation has the original's `outcome` and `seconds`, too.

**What is different here**

- **The clock.** The original's runner advances the game in steps of 200 ms. By default it waits for the model,
  and its `realtime` adds empty steps for the time the model took. Here the page runs by itself, as for a person.
  From the first moment it never stops: pausing, and beginning again after a loss, are taken away, as is the short
  freeze at each hit, which the original's runner does not have either.
- **The screen.** A model gets 854 x 480 there. Here the same picture fills the browser window.
- **The keys** are pressed and held as on any page, not listed for the next six 33 ms. The view is turned by
  dragging, as the pages offer it beside locking the pointer.
- **The words** are those of the original's prompt, without its form of answering.
- **The seed** makes one world here and another there.

So the scores are near in meaning to the paper's `realtime` results for keyboard and mouse, and not the same
measurement. They do not compare with its `paused` ones.

**Speed.** Without a graphics card the two-dimensional games and Doom ran at 60 frames a second, the
three-dimensional ones at 20 to 58, and `nfsmw`, the car races, at 8, on a busy computer with 16 cores. In
all 50 fights measured a second of the game took a second, to within 3 percent. At 8 frames a second the car
races are hardly playable, so they are written only with `--all`, for a computer with a graphics card. `behind_s` in `results` says how
many seconds a run lost; an episode that loses more than 30 is broken and counts for nobody.

**What was tried.** `checked.txt` lists the fights that scripts played; `tide check`
repeats doing nothing and random play, which must not win. An agent, Codex with GPT-6.3 Astra over MCP, fought
12, drawn by lot, once at each tier: at `easy` it won 8 and took 81 % of the health, at `normal` it won none and took 26 %.
That is far above the paper's `realtime`, where GPT-6.1-Sol took 13.7 and 2.9 %: there an answer is worth 200 ms of keys, and
none is pressed while the model thinks, and here a key can stay down and a list of actions goes on.

**Known of the original.** Doing nothing wins none of the fights at `easy`, but it scores in two. In
`nfsmw-pursuit` half of the health goes for being seen by the police, and in `doom-revenant` an eighth to the
boss's own side. The page of `genshin` alone forgets a key that goes down and up within one frame, so a short tap
can be lost where frames are slow, and a key is better held.

The authors allow use for non-commercial research.

```bibtex
@article{zhang2026gamedojo,
  title   = {GameDojo: Benchmarking Real-Time Interactive Agents in Video Games},
  author  = {Zhang, Kuan and Yang, Zhihao and Chen, Yukun and Yin, Xingyiliang and Ouyang, Mingyu and Su, Yue and
             Wu, Xiangnan and Li, Jiaming and Chen, Longze and Luo, Run and Chen, Zirong and Wang, Lu and Li, Yiming},
  journal = {arXiv preprint arXiv:2611.30771},
  year    = {2026}
}
```
