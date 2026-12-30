<!-- translated from 503504679f17 -->
# GameWorld

[GameWorld](https://github.com/gameworld-project/GameWorld)（arXiv 2604.07429，ECCV 2026）让 agent 玩 34 个浏览器游戏，例如 Flappy Bird、Pac-Man 和 Wolfenstein 3D，每个游戏五个任务，例如“在一次游戏里至少穿过 3 根管子”。游戏自己报告进行到哪里，GameWorld 的判分程序据此判断。

```bash
uv run adapters/convert.py gameworld --output temp/gameworld        # 129 个任务，0.6 GB
uv run adapters/convert.py gameworld --output temp/gameworld --all  # 再加上下表中标着 --all 的三行，共 36 个
uv run tide run --task temp/gameworld/flappy-bird-1 --agent AGENT
```

## 有哪些任务

| | 任务数 | |
| --- | --- | --- |
| 默认转换 | 129，来自 26 个游戏 | 游戏世界会自己变化 |
| 加上 `--all` | 20：2048、Astray、Minesweeper、Wordle | 玩家不动就什么都不发生，所以不测试实时能力（`adapter.py` 里的 `WAITING`） |
| 加上 `--all` | 11：Cubefield、Hextris、Edge Surf 1 | 没有人碰按键也能完成（`FOR_NOTHING`） |
| 加上 `--all` | 5：Run 3 | 在这里试了两次，两次都因为它自己脚本里的错误停住（`STOPS`） |
| 从不转换 | 5：Fireboy and Watergirl | 要两个 agent 一起玩，而 Tide 的一局只有一个 |

任务用游戏名和编号命名：`flappy-bird-1` 就是 GameWorld 的 `13_flappy-bird+13_01`。

## 与 GameWorld 相同的地方

- **得分。** GameWorld 的判分程序（`env/task_evaluator.py`）和每个任务的规则都原样复制。一次游戏失败后，游戏重新开始，最好的成绩仍然有效。`reward` 是 GameWorld 的进度，也就是达到了目标的多大比例；`solved` 是它所说的成功。
- **文字**：规则、角色、操作说明和任务，与电脑操作 agent（computer-use agent）收到的相同。
- **画面**：1280 × 720 的网页，放大到充满浏览器窗口。
- **按键和鼠标按键**：只有 GameWorld 允许的才有效。其他按键到不了游戏，包括游戏的暂停键。

## 与 GameWorld 不同的地方

| | GameWorld | 这里 |
| --- | --- | --- |
| agent 思考时 | 游戏停住；论文的 GameWorld-RT 里，游戏继续 | 游戏继续 |
| 限制 | 100 步 | 240 秒：100 步，每步 2.4 秒，这是论文的 GameWorld-RT 里最快的 agent 的速度 |
| 什么时候判分 | 每一步之后 | 每秒四次 |
| 失败后重新开始 | 不占步数 | 占用 240 秒里的时间；多数游戏只要一瞬间，Vex 3 要几秒 |
| 随机性 | 30 个游戏自己设定种子，总是 42 | 相同。Tide 的种子只对 Boxel Rebound、Core Ball、GeoDash 和 Hextris 起作用 |
| 互联网 | 可以访问 | 网页不加载自己文件夹以外的任何东西，Doodle Jump 因此没有纸张背景 |

**得分不能与论文的主表比较**，也不能与 GameWorld 的 README 里较新的 400 步结果比较：在那些测试里，游戏会等 agent。最接近的是 GameWorld-RT：它的四个 agent 完成了 15.6% 到 17.1%，进度是 32.9% 到 34.0%。但它按步数计算，所以较慢的 agent 在那里有更多时间。

任务开始之前，游戏已经加载好，停住不动。这时用的是 GameWorld 自己的暂停功能，开始之后就不再使用。

## 注意事项

- **文字的要求比规则检查的多**，原版就是这样：Temple Run 2 要求 “zero stumbles, deaths, or resurrects”，Rocket League 2D 要求 “without conceding a goal”，而实际只看得分或进球数。Tetris 3 和 4 的目标相同。
- **网页里的脚本可以读取游戏状态**（`gameAPI.getState()`），也可以让游戏停住。只有鼠标和键盘的 agent 做不到。请不要让 agent 有办法在浏览器里运行脚本。
- **有时靠运气就够了**：一个随机点击、随机按键的玩家完成了 Wolfenstein 3D 1，因为那里的两个守卫就站在面前。在一次模拟中，只敲一下方向键就完成了 NS-Shaft 1，它要求坚持 6 秒。
- **没有显卡时**，浏览器用处理器绘图，3D 游戏会很慢：在负担很重的 16 核电脑上，Minecraft 每秒 6 帧，Vex 3 是 21 帧，Temple Run 2 是 26 帧。其他游戏大多有 60 帧。
- **试过的情况**，都在 Tide 的 Linux 沙箱里：每个游戏都能加载、停住、继续；`checked.txt` 里的任务，用正确的、错误的、什么都不做的和随机的做法各试过，这些脚本不在仓库里。什么都不做会得到什么结果，只在一部分游戏上测量过。我们让 Codex（GPT-6.3 Astra，通过 MCP 接入）做了 22 个任务，各一次，通过 18 个。
- GameWorld 的代码采用 Apache 2.0；游戏属于各自的所有者，只能用于非商业研究。

```bibtex
@article{ouyang2026gameworld,
  title={GameWorld: Towards Standardized and Verifiable Evaluation of Multimodal Game Agents},
  author={Ouyang, Mingyu and Hu, Siyuan and Lin, Kevin Qinghong and Ng, Hwee Tou and Shou, Mike Zheng},
  journal={arXiv preprint arXiv:2604.07429},
  year={2026},
}
```
