<!-- translated from debb93d0042a -->
# GameDojo

[GameDojo](https://arxiv.org/abs/2611.30771) 有 120 场 Boss 战，来自 20 个知名游戏，由作者重新做成网页：横版动作、射击、剑斗、弹幕、赛车。它测的是游戏不等人的时候，agent 用键盘和鼠标玩得怎么样。在许多战斗里，什么都不做，几秒后就会死。

```bash
uv run adapters/convert.py gamedojo --list
uv run adapters/convert.py gamedojo --output temp/gamedojo
uv run tide human --task temp/gamedojo/terraria-king-slime-easy
```

**有哪些任务。** 19 个游戏的 114 场战斗，赛车只在加上 `--all` 时转换。原版有三个等级，这里每场战斗取两个：`normal`，原版运行器的默认等级；`easy`，Boss 的血量只有一部分。Minecraft 的六场没有收录，因为它的网页需要一个用 OpenGL 绘图的 Python 服务器。

**得分**用原版的，从网页自己的状态读取。打赢就通过。`reward` 是原版的 `boss_damage`，也就是结束时 Boss 的血量减少了多大比例，打赢是 1。玩家一死，这一局就结束。判分结果的 `results` 里还有原版的 `outcome` 和 `seconds`。

**这里有什么不同**

- **时钟。** 原版的运行器每次让游戏前进 200 毫秒。默认情况下它会等模型；它的 `realtime` 模式按模型所用的时间补上空的步。在这里，网页自己运行，与人玩的时候一样。从第一刻起它就不会停：暂停和输了重来的功能都去掉了，每次击中时的短暂停顿也去掉了，原版的运行器同样没有这种停顿。
- **屏幕。** 在原版里，模型得到 854 x 480 的画面。在这里，同样的画面充满浏览器窗口。
- **按键**像在普通网页上那样按下和按住，不用为接下来的六个 33 毫秒逐一列出。转动视角用拖动：除了锁定鼠标指针，网页也提供这种方式。
- **文字**用的是原版的提示词，去掉了回答的格式。
- **种子**在这里产生的世界，与在原版里产生的不同。

因此，这里的得分与论文中用键盘和鼠标的 `realtime` 结果含义相近，但不是同一种测量。它们不能与 `paused` 的结果比较。

**速度。** 在一台负担很重的 16 核电脑上，不用显卡时，二维游戏和 Doom 每秒 60 帧，三维游戏每秒 20 到 58 帧，赛车游戏 `nfsmw` 每秒 8 帧。在测量过的全部 50 场战斗里，游戏中的一秒就是真实的一秒，误差不超过 3%。赛车每秒只有 8 帧，几乎没法玩，所以只在加上 `--all` 时转换，适合有显卡的电脑。`results` 里的 `behind_s` 说明一次运行落后了多少秒；落后超过 30 秒，这一局就作废，不计入成绩。

**试过的情况。** `checked.txt` 列出了用脚本试玩过的战斗；`tide check` 会重做其中的两种：什么都不做，以及随机操作。这两种都不能赢。我们让 Codex（GPT-6.3 Astra，通过 MCP 接入）打了随机抽取的 12 场，每个等级各一次：`easy` 赢 8 场，打掉 81% 的血量；`normal` 一场没赢，打掉 26%。这远高于论文的 `realtime` 结果，那里 GPT-6.1-Sol 打掉 13.7% 和 2.9%。原因是，在论文里，一次回答只管 200 毫秒的按键，模型思考时没有按键按下；在这里，按键可以一直按住，动作列表也会继续执行。

**原版的已知问题。** 在 `easy` 下，什么都不做赢不了任何一场，但有两场能得分：在 `nfsmw-pursuit` 里，被警察看见就会减少一半血量；在 `doom-revenant` 里，八分之一的血量是被 Boss 自己一方打掉的。只有 `genshin` 的网页会漏掉在同一帧里按下又松开的按键，所以在帧率低的时候，敲得太短可能无效，最好按住一会儿。

作者允许用于非商业研究。

```bibtex
@article{zhang2026gamedojo,
  title   = {GameDojo: Benchmarking Real-Time Interactive Agents in Video Games},
  author  = {Zhang, Kuan and Yang, Zhihao and Chen, Yukun and Yin, Xingyiliang and Ouyang, Mingyu and Su, Yue and
             Wu, Xiangnan and Li, Jiaming and Chen, Longze and Luo, Run and Chen, Zirong and Wang, Lu and Li, Yiming},
  journal = {arXiv preprint arXiv:2611.30771},
  year    = {2026}
}
```
