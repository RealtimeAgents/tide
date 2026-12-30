<!-- translated from 4d799cde718b -->
# MacAgentBench

[MacAgentBench](https://arxiv.org/abs/2606.22557) 要求 agent 使用 Mac 上的应用，有些任务要用到两个：先在“日历”里查一个日期，再写一条相关的备忘录。屏幕上没有东西会自己变化，所以它不测试反应。它有 676 个文件，也就是 169 个任务，每个任务四种措辞，名字和数字各不相同。

```bash
uv run adapters/convert.py macagentbench --output temp/macagentbench           # 加上 --all 转换全部四种措辞
uv run tide run --env mac:my-mac --agent AGENT --bench macagentbench
```

`AGENT` 可以是[成品应用](../direct.md)，也可以是[你自己接入的 agent](../evaluation.md#on-a-mac)。两者都需要一台 Mac。第一行下载原版（10 MB，固定在一个 commit），以及它的检查要用的程序（几 MB）。

## 有哪些任务

169 个任务中的 62 个，每个取一种措辞。加上 `--all`，就是这些任务的全部 245 个文件。

| 未收录的文件数 | 原因 |
| --- | --- |
| 210 | 用到 Tide 的机器上没有的命令行程序，例如 tmux、ffmpeg 或 conda |
| 124 | 用到 Keynote、Numbers、Pages、Obsidian 或 Visual Studio Code |
| 32 | 用到“时钟”：[有人发现](https://arxiv.org/abs/2608.02352)，其中 12 个答对了也得 0 分；其余的用的是同样的检查 |
| 33 | 需要的文件或数据只存在于作者的磁盘镜像里，或者问的是那个镜像里的版本 |
| 16 | 问天气：答案要与某一家服务的预报比较，而任务没有说是哪一家 |
| 16 | 检查有问题：新版 Safari 无法通过，或者一开始就通过了一半；要找的东西任务里没有说；或者任何图片都接受 |

规则和每一项的原因都写在 [adapter.py](../../../adapters/macagentbench/adapter.py) 里。

**大多数任务不需要屏幕。** 备忘录、提醒事项、日程和文件，用一行 AppleScript 或 shell 命令也能创建，所以会用命令的产品不看屏幕也能完成。

## 哪些相同，哪些不同

- **检查用的是原版的代码**，每个任务里都有一份：`evaluate_task` 和它的检查点，在 agent 说自己做完时运行一次。各检查点的加权和就是这次测试的 `progress`，每个检查点都列在 `results` 里；得满分的比例就是 Pass@1，与论文相同。
- **准备任务的命令如果失败**，这一局就作废，不计入成绩。原版会继续做下去：要删除的列表如果根本没有建成，任务从一开始就算完成。
- **应用没有回答**时不给分。原版的一些检查会把这种情况当成“已经不在了”。
- **memo、macnotesapp 和 remindctl** 是原版用来读取备忘录和提醒事项的程序，它们随任务一起提供。agent 不会得知它们的存在，而原版的 agent 可以使用它们。版本是我们选的（[tools.py](../../../adapters/macagentbench/tools.py)），因为作者没有写明用的是哪些版本。
- **“下周”** 在一年的最后一周无法通过，因为原版只是把周数加 1。有 12 个文件提到“下周”，它们在那一周不判分。
- **限制时间，不限制步数。** 原版在 50 步后停止。这里每个任务有 600 秒，这个数字是估计的。

论文里的 agent 在另一种机器上运行，做的是全部 676 个文件，所以不要与它的结果比较。

## 试过的情况

我们在 Tide 的虚拟机里用脚本（不是 agent）做过 [checked.txt](../../../adapters/macagentbench/checked.txt) 里的那个任务：什么都不做得 0，三个日程完成两个得 0.75，全部完成得 1。

我们让 Codex（GPT-6.3 Astra，通过 MCP 接入）做了 59 个任务，各一次，通过 58 个。另外三个用到“提醒事项”（`reminders-1-1`、`reminders-multi-2-1`、`reminders-multi-3-1`），在一年的最后一周无法判分，因为原版的检查那时找不到下一周。转换程序和判分还用编造的回答测试过（`adapters/test_mac.py`）。

## 引用

Yikun Fu、Bowen Fu、Zhenyu Wu 等：*MacAgentBench: Benchmarking AI Agents on Real-World macOS Desktop*，EMNLP 2026，arXiv 2606.22557。它的仓库注明采用 MIT 许可证。
