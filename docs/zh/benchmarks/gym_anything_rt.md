<!-- translated from c179df592388 -->
# Gym-Anything-RT

100 个网页小游戏，玩家思考时游戏照常进行：接住飘过的字母，让球落在漂移的果岭上，顶着水流稳住绞盘（[arXiv 2610.37567](https://arxiv.org/abs/2610.37567)，[代码](https://github.com/gym-anything/gym-anything-rt)，MIT）。

```bash
uv run adapters/convert.py gym_anything_rt --output temp/gym_anything_rt
uv run tide run --task temp/gym_anything_rt/ballast-lantern-d1 ...
```

**任务：198 个。** 100 个游戏中的 99 个，每个取五级难度中最容易和最难的两级（`-d1`、`-d5`）。操作方式用完整的那一种：拖动和按住按键，不用代替它们的按钮。要选别的难度或操作方式，请改 `adapter.py` 里的 `DIFFICULTIES` 和 `INTERACTION`。

未收录的有：

- Reverse Identity Gate：玩的时候要在它打开的多个标签页之间切换，而接入的 agent 只能使用任务自己的网页。
- 与这 100 个游戏对应、但会等待玩家的 100 个版本。它们不测试实时能力。

**哪些是原版的。** 游戏、每个任务的文字（包括基准对所有 agent 说的话）、按种子生成题目的方法，以及判分：由游戏的服务器给提交的结果评分，最后由原版的验证程序决定，与论文相同。如果提交没有通过，游戏继续，多数情况下会换一道新题。大约一半的游戏，任务里写着第一次失败就算最终结果；即使如此，这一局仍会运行到时限。

**有什么不同**

| | 论文 | 这里 |
| --- | --- | --- |
| 时钟 | 实时、放慢或暂停 | 只有实时：用户说出任务之前，网页静止不动；之后不再停 |
| 限制 | 100 步和 6 小时；论文测试的成品应用是 10 分钟 | 基准给每个游戏规定的游玩时间，60 到 600 秒，多数是 90 到 180 秒。论文的运行关闭了这项限制。要改时限，用 `LIMIT_S`。在 `popup-exorcist-v3`、`fluke-census-v3` 和 `firewatch-fold-v3` 里，它也是游戏自己的时钟，点击之后才开始走，所以阅读说明会占用这段时间 |
| 得分 | 在 agent 说自己做完时 | 在第一次成功时 |
| 屏幕 | 只有网页，1920x1080，有四个游戏是 1280x720 | 同样大小的屏幕上的 Chrome 窗口，所以网页大约矮 110 像素 |
| agent | 一步可以有几个动作，每步之后一张截图 | 按 agent 卡片所写 |

因此，得分不能与论文的比较。论文的表格是难度 5（`-d5`）的结果，对它测试的模型没有限制秒数。

**服务器**在一个 Linux 镜像里运行，镜像里只有 Python，约 40 MB。它的答案、判定和时钟只给 Tide 使用。但是，网页必须知道自己要画的题目，并且由网页报告玩家做了什么。所以，如果 agent 的机器上有程序读取网页的数据，或者代替网页上报，就可以作弊；原版也是这样。

**试过的情况。** `checked.txt` 列出了不用模型、在沙箱里试玩过的任务：正确的做法通过；错误的做法、随机点击和什么都不做都不通过。前两种做法的脚本不在仓库里，`tide check` 只重复后两种。其余的任务只启动过服务器：同一个种子每次都生成同样的题目。我们让 Codex（GPT-6.3 Astra，通过 MCP 接入）玩了 21 个游戏，难度 1 和难度 5 各一次，分别通过 12 个和 2 个。在难度 5 下，论文中的 GPT-6 Astra 是 8% 到 9%。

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
