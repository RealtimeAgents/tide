# GameWorld

[GameWorld](https://github.com/gameworld-project/GameWorld) (arXiv 2604.07429, ECCV 2026) has an agent play
34 browser games, such as Flappy Bird, Pac-Man and Wolfenstein 3D, with five tasks each: "Pass at least 3
pipes in one run". The game itself tells how it stands, and GameWorld's evaluator judges by that.

```bash
uv run adapters/convert.py gameworld --output temp/gameworld        # 129 tasks, 0.6 GB
uv run adapters/convert.py gameworld --output temp/gameworld --all  # with the 36 of the next three rows
uv run tide run --task temp/gameworld/flappy-bird-1 --agent AGENT
```

## Which tasks

| | Tasks | |
| --- | --- | --- |
| Written | 129, of 26 games | The world moves by itself |
| With `--all` | 20: 2048, Astray, Minesweeper, Wordle | Nothing happens until the player acts, so they do not test real time (`WAITING` in `adapter.py`) |
| With `--all` | 11: Cubefield, Hextris, Edge Surf 1 | They are solved when nobody touches a key (`FOR_NOTHING`) |
| With `--all` | 5: Run 3 | It stopped with an error in its own script both times it was tried here (`STOPS`) |
| Never | 5: Fireboy and Watergirl | Two agents play it together, and tide has one in an episode |

A task is named after its game and number: `flappy-bird-1` is GameWorld's `13_flappy-bird+13_01`.

## As in GameWorld

- **The score.** Its evaluator (`env/task_evaluator.py`) and each task's rule are copied unchanged. When a run
  fails the game starts anew, and the best result counts on. The reward is GameWorld's progress, the share of
  the target that was reached; `solved` is its success.
- **The words**: the rules, the role, the controls and the task, as a computer-use agent gets them.
- **The picture**: a page of 1280 by 720, enlarged to fit the browser window.
- **The keys and buttons** that GameWorld allows. Others do not reach the game, its pause key among them.

## Different from GameWorld

| | GameWorld | Here |
| --- | --- | --- |
| While the agent thinks | The game stands still; in the paper's GameWorld-RT it runs on | It runs on |
| Limit | 100 steps | 240 seconds: 100 steps of 2.4 s, the fastest agent of the paper's GameWorld-RT |
| When it is judged | After every step | Four times a second |
| Starting anew after a failure | Costs no step | Takes from the 240 seconds; a moment in most games, some seconds in Vex 3 |
| Chance | 30 of the games seed themselves, always with 42 | The same. tide's seed counts in Boxel Rebound, Core Ball, GeoDash and Hextris alone |
| Internet | Open | The page loads nothing from outside its folder. Doodle Jump lacks its paper background by that |

**Scores cannot be compared with the paper's main table**, nor with the newer 400-step results in GameWorld's
README: there the game waits. GameWorld-RT is the nearest: its four agents solved 15.6 to 17.1 %, with a
progress of 32.9 to 34.0 %. But it counts steps, so a slow agent has more time there.

Until the task begins the game stands still, loaded and ready. GameWorld's own pause holds it, which is not used
after that.

## Good to know

- **Words that ask for more than the rule checks**, as in the original: Temple Run 2 says "zero stumbles,
  deaths, or resurrects" and Rocket League 2D "without conceding a goal", and only the score or the goals count.
  Tetris 3 and 4 have the same target.
- **A script in the page can read the state** (`gameAPI.getState()`) and stop the game. An agent with a mouse and
  a keyboard cannot; do not give one a way to run scripts in the browser.
- **Chance can be enough**: a player that clicks and presses keys at random solved Wolfenstein 3D 1, whose two
  guards stand in front of it. In a simulation one tap of an arrow key solved NS-Shaft 1, to survive for 6 seconds.
- **Without a graphics card** the browser draws on the processor, and the 3D games are slow: on 16 busy cores
  Minecraft had 6 pictures a second, Vex 3 21 and Temple Run 2 26. Most others had 60.
- **What was tried**, in tide's Linux sandbox: that every game loads, stands still and goes on; the tasks in
  `checked.txt` with play that is right and wrong, with none and with random play; these scripts are not here. What doing
  nothing gives was measured for a part of the games. An agent, Codex with GPT-6.3 Astra over MCP, played 22 tasks
  once, and passed 18.
- GameWorld's code is under Apache 2.0; the games belong to their owners and are for non-commercial research.

```bibtex
@article{ouyang2026gameworld,
  title={GameWorld: Towards Standardized and Verifiable Evaluation of Multimodal Game Agents},
  author={Ouyang, Mingyu and Hu, Siyuan and Lin, Kevin Qinghong and Ng, Hwee Tou and Shou, Mike Zheng},
  journal={arXiv preprint arXiv:2604.07429},
  year={2026},
}
```
