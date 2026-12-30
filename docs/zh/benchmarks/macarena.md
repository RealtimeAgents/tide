<!-- translated from 4618d6504af8 -->
# MacArena

[MacArena](https://arxiv.org/abs/2606.06560) 要求 agent 在 Mac 上做普通的事，用一句或几句话说明：修改一个联系人，把备忘录移到一个文件夹，在“自动操作”里建一个工作流程。屏幕上没有东西会自己变化，所以它不测试反应。它的 421 个任务中，有 372 个来自 OSWorld 和 macOSWorld；这个适配器只从它自己的 49 个里选取。

```bash
uv run adapters/convert.py macarena --output temp/macarena
uv run tide run --env mac:my-mac --agent AGENT --bench macarena
```

`AGENT` 可以是[成品应用](../direct.md)，也可以是[你自己接入的 agent](../evaluation.md#on-a-mac)。两者都需要一台 Mac。第一行下载原版（135 MB，固定在一个 commit）。有两个任务在开始时会从互联网下载一张图片。

## 有哪些任务

49 个中的 19 个。

| 未收录 | 原因 |
| --- | --- |
| 16 | 用到 Tide 的机器上没有的应用，例如 Xcode、Obsidian 或 Numbers |
| 10 | 判分有误，[已有人发现](https://github.com/MacPaw/MacArena/issues/3)：什么都不做也通过，或者正确的结果不通过 |
| 2 | 检查需要机器上有 Python 软件包 PIL 或 pdftotext |
| 1 | 检查要找的文件名，任务里没有说 |
| 1 | 要求使用墙纸 Ventura，而 macOS 26 没有这张墙纸 |

[adapter.py](../../../adapters/macarena/adapter.py) 里的 `LEFT_OUT` 逐个列出后四行的任务和它们的问题。

收录的任务里，有一个可能把正确的结果判为错误：`system-and-interface-2c38b942` 把一个列表的行数与一个文件夹及其子文件夹里的文件数作比较，而“访达”可能在那里放了一个隐藏文件。

## 哪些相同，哪些不同

- **检查是原版的**：使用原版的命令，按原版 `desktop_env.py` 的方法判断。只检查一次，在 agent 说自己做完之后，等待的时间也与原版相同。任务只有完成和没完成两种结果，没有部分分。
- **AppleScript 出错**，或者运行超过 30 秒，都算“没有完成”。
- **机器**用的是 Tide 的 macOS 26 和系统自带的应用，不是作者的磁盘镜像。
- **限制时间，不限制步数。** 原版在 15 步后停止。这里一个任务有 300 秒，相当于每步 20 秒；这个数字是估计的。

这里只有 49 个任务中的 19 个，机器也不同，所以结果不能与论文的比较。

## 试过的情况

我们在 Tide 的虚拟机里用脚本（不是 agent）做过 [checked.txt](../../../adapters/macarena/checked.txt) 里的两个任务：什么都不做和只做一半都不算完成，正确的结果算完成。我们让 Codex（GPT-6.3 Astra，通过 MCP 接入）做了全部 19 个任务，各一次，通过 17 个。转换程序和判分还用编造的回答测试过（`adapters/test_mac.py`）。

## 引用

Victor Muryn、Maksym Shamrai、Sofiia Mazepa、Yehor Khodysko：*MacArena: Benchmarking Computer Use Agents on an Online macOS Environment*，2026，arXiv 2606.06560。它的仓库注明了几种许可证，各部分不同。
