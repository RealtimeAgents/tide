<!-- translated from 9874da06a9ad -->
# Skydive-Arena

十三个不等玩家的浏览器游戏，出自 MiniSkydive 的论文（[arXiv 2612.35593](https://arxiv.org/abs/2612.35593)，[代码](https://github.com/MiG-NJU/MiniSkydive/tree/6b1879aba6bfd1e5c805eb148313190ae6629417/skydive-arena)）。每个游戏都是五级阶梯式关卡，杯子则是十轮，由自己的网页打分，从 0 到 1000。

```bash
uv run adapters/convert.py skydive_arena --output temp/skydive_arena            # 不需要声音的六个
uv run adapters/convert.py skydive_arena --output temp/skydive_arena --sound    # 全部十三个
uv run tide run --bench skydive_arena ...
```

## 有哪些任务

| 任务 | 原版编号 | 没有声音能不能做 |
| --- | --- | --- |
| `skydive-cups`、`skydive-penguin`、`skydive-foley` | A1、A2、B3 | 能 |
| `skydive-studio`、`skydive-festival`、`skydive-duet` | C2、D2、E1 | 能：说出和播放的内容也会显示出来 |
| `skydive-that`、`skydive-chorus`、`skydive-stop`、`skydive-courier`、`skydive-desk`、`skydive-mask`、`skydive-robot` | B1、B2、C1、D1、E2、E3、E4 | 不能：有些关键内容只能听到；最后两个从第 3 级开始才这样 |

能接收声音的 agent 很少，所以这七个任务只在加上 `--sound`，或者用 `--task` 写出名字时才转换。Tide 把它们交给[能接收声音](../connect_an_agent.md#sound)的接入 agent，也交给成品应用。`task.toml` 的 `origin` 里写有原版编号，以及任务是否需要声音。

**试过的情况**，都在 Linux 上，由脚本完成，用 `uv run tide check --task ...` 从 `tests/plays.py` 运行：一共三个任务，只有杯子那个完整检查过（[`checked.txt`](../../../adapters/skydive_arena/checked.txt)）。它的正确做法得 877，错误的做法得 263，随机操作得 123，什么都不做得 0。Foley 的正确做法得 937，应当失败的做法没有运行。企鹅的正确做法还没有通过：最好得 660，及格需要 700；电脑繁忙时得分更低，因为它的世界会落后。所以 `tide check` 会对它报告 `MISMATCH`。这个任务本身可以完成：下面的 agent 得了 798。我们让 Codex（GPT-6.3 Astra，通过 MCP 接入）把十三个任务各做了一次：平均 512，其中不需要声音的六个平均 560，需要声音的七个平均 472。

## 得分

得分由网页自己给出，从网页保存的记录里读取：一般是五级的平均分，杯子则是十轮的总分。`reward` 是这个数除以 1000。判分结果的 `results` 里有原始得分、每一轮的情况，以及网页认为通过了几轮。`pass` 表示得分不低于 700，这是网页通常给一级定的及格线。只有测试做到最后，网页才有得分，任务也是如此。测试结束，这一局就结束。

## 与论文有什么不同

- **相同的地方**：网页、完整的五级、官方的那组种子（对应 Tide 平时用的种子 42；换成别的种子，就会生成另一组）、英语版本，以及给 agent 的文字，也就是网页自己的提示词。
- **开始。** 在论文里，agent 先读网页，再按 Start。在这里，任务一说出，第一级就开始，所以 agent 阅读说明的几秒会占用做任务的时间。
- **屏幕**是 1920 × 1080，不是 1280 × 800。游戏放大到 1.3 倍，论文里是 1.2 倍。
- **agent 得到什么。** 在这六个任务里只有画面，这与论文相同，但没有声音。文字仍然是网页自己的：六个任务中有五个写着“use only screen, audio, mouse and keyboard”。

因此，记住这些不同，就可以把一个游戏的 `score` 与论文表格里同一个游戏的得分对照。六个游戏的平均分不能当作十三个的平均分。

任务也有中文版（`--language zh`）：用户的话和网页都是中文；按网页自己的规则，同一个种子会产生另一个世界。

## 在原版中发现的问题

- 在企鹅游戏里，什么都不做也能得一点分：走到第一个缺口就有 39 分，满分 1000。
- 浏览器每秒画不到 20 帧时，企鹅的世界会落后于时钟。
- Foley、Studio、Festival 和 Duet 不需要听任何东西，但只要关掉网页的声音，测试就作废。
- 网页被隐藏时，这一轮作废。在五级的游戏里，测试随即结束，没有得分，任务失败；在杯子里，这一轮记 0 分。

原版采用 Apache License 2.0。

```bibtex
@article{nie2026miniskydive,
  title   = {MiniSkydive: Exploring Open-Source Full-Duplex Agents for Real-Time Computer Use and Interaction},
  author  = {Nie, Chang and Liu, Xiaoyu and Ji, Yuhao and Dong, Shaoqi and Du, Yuxuan and Fu, Chaoyou},
  journal = {arXiv preprint arXiv:2612.35593},
  year    = {2026}
}
```
