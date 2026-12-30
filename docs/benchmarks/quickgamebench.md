# QuickGameBench

[QuickGameBench](https://github.com/gstar-2026-team-project/QuickGameBench) asks whether a model can play
short browser games as people do, while the game runs on: 20 games at 24 frames a second, each over within
a minute, such as catching a ball, stacking blocks or following a cup. Five people who had never played them
reach 0.79 on average, the best AI system 0.61, and every other one on its leaderboard less than 0.13.

```bash
uv run adapters/convert.py quickgamebench --output temp/quickgamebench
uv run tide human --task temp/quickgamebench/circles
uv run tide run --bench quickgamebench --interaction-mode streaming --fps 24 \
  --agent AGENT
```

All 20 games are converted, at the seed that everybody plays. A run's own seed changes nothing.

**The task.** The words are those of the original: the first two sentences of its Harbor task, then the
brief that a person reads before the game. The page is the original's own player, in a frame. It starts the
game when the task is given, and there is no menu and no name to enter. The original's site keeps a record
of every game; that is turned off, so nothing leaves the computer.

**The score** is the game's own `performance.js`, from 0 to 1, read when the game is over, and it is the
reward. Partial credit is small on purpose: four of five waves give 0.3. A task is passed at 1, the goal of
the game, which the paper calls cleared: people clear 72 of 100 games. The evaluation's `results` have the
game's raw score and its milestones, too. `people_performance` in `task.toml` is the mean of the five people. Only the first
game counts: the episode ends when the page is loaded anew.

**What is different from the original**

| | Original | Here |
| --- | --- | --- |
| What the agent sees | The game's 768 by 768 pixels, every frame | A desktop of 1920 by 1080 with the game in its middle, at its own size. Over MCP a picture is 1280 by 720, so the game is 512 wide |
| What it does | Sends keys and mouse to the game's server | Presses the desktop's keys and moves its mouse. It is told which keys the game takes |
| When the computer is slow | The game runs slower, and frames are counted as late | The game keeps to the clock and skips pictures. `late_frames` in `results` counts them the same way |

So scores can be set beside the paper's with care: the games, the clock and the scoring are the same, the way
to the game is not. Look at `late_frames` first: the original takes a run as real time up to about 2% of late
frames, and a game has at most 1440.

Agents that take turns see one frame per decision. Streaming is nearer to the original, whose agents
get every frame.

**Checked.** Clear Two was played in the sandbox (`checked.txt`): with nothing done and at random it fails, and
the original's own solver, seeing tide's pictures and pressing its keys, reaches the goal. In Circles that solver
got four of five notes on an overloaded computer, and clicks without drags two. Each of the 20 games was opened
and ran for some seconds at its rate, and asked nothing of another computer. The four recordings of whole games
that the original has in `replays/website` score here what they score there.

The original is under CC BY 4.0, with parts of others under their own licences.

```bibtex
@misc{quickgamebench2026,
  title = {QuickGameBench: Benchmarking AI Systems That See, Think, and Act in Realtime},
  author = {Hui Kang Tong and Thinh Nguyen and others},
  year = {2026}, eprint = {2612.40075}, archivePrefix = {arXiv},
}
```
