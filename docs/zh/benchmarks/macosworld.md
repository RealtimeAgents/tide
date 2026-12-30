<!-- translated from 8a5943e6698a -->
# macOSWorld

[macOSWorld](https://arxiv.org/abs/2506.04135) 要求 agent 在 Mac 上做普通的事：改一项设置、写一条备忘录、添加一个联系人、在“地图”里找一个地方。一个任务就是一句话。屏幕上没有东西会自己变化，所以它不测试反应。

```bash
uv run adapters/convert.py macosworld --output temp/macosworld
uv run tide run --env mac:my-mac --agent AGENT --bench macosworld
```

`AGENT` 可以是[成品应用](../direct.md)，也可以是[你自己接入的 agent](../evaluation.md#on-a-mac)。两者都需要一台 Mac。第一行下载原版（32 MB，固定在一个 commit）。

## 有哪些任务

202 个中的 82 个。原版的 29 个安全任务不在考虑之内。

| 未收录 | 原因 |
| --- | --- |
| 55 | 用到 Keynote、Numbers、Pages、Xcode 或 iMovie，Tide 的机器上没有这些应用 |
| 37 | 需要的文件、提醒事项、联系人或联系人群组只存在于作者的磁盘镜像里 |
| 3 | 用到小组件：Tide 的机器关闭了通知中心 |
| 16 | 与 macOS 26 或虚拟机不相容：“启动台”没有了；程序坞不同，两项设置的名字也不同；查不到屏幕分辨率；登录会结束当前会话；程序坞里除了 Safari 还有 Chrome。另有七个，在这里做对了，但检查只认旧版的窗口和文件，判为没有完成 |
| 9 | 原版的检查有错：正确的结果也得不到满分 |

[adapter.py](../../../adapters/macosworld/adapter.py) 里的 `LEFT_OUT` 逐个列出最后一类任务和它们的问题。其中两个，`05eb3ac3` 和 `0a1b981d`，[已有人报告过](https://github.com/showlab/macosworld/issues/3)。

## 哪些相同，哪些不同

- **检查是原版的**：使用原版的 shell 和 AppleScript 命令，由原版的 `evaluator.py` 判断。只检查一次，在 agent 说自己做完之后，等待的时间也与原版相同。有些任务可以得部分分，在 Tide 里就是这次测试的 `progress`；论文只统计满分，在 Tide 里就是 Pass@1。
- **没有回答就不给分。** 应用没有回答时，原版的一些检查会输出 “True”。在这里，AppleScript 出错或运行超过 30 秒，都算“没有完成”。
- **系统是英文的 macOS 26，分辨率 1920x1080**；原版是 macOS 15，1024x768。用户的话有原版的五种语言，只有五个 `advanced-` 任务例外，它们只有英语。默认是英语；要用其他语言，例如 `--language zh`，请用 `--task` 写明任务，因为只要有一个任务缺少这种语言，运行就会停止。系统始终是英文的。如果 macOS 26 用另一个名字保存某项设置，正确的结果也会被判为错误。凡是还没有[试过](#tried)的任务，都可能有这种情况。
- **程序坞**是 macOS 自带的样子；原版的程序坞只存在于它的磁盘镜像里。
- **限制时间，不限制步数。** 原版在 15 步后停止。这里一个任务有 300 秒，相当于每步 20 秒；这个数字是估计的。

因此，不要把结果与论文的比较。请让几个产品做同样的任务，在它们之间比较。

<a id="tried"></a>
## 试过的情况

我们在 Tide 的虚拟机里用脚本（不是 agent）做过：

- [checked.txt](../../../adapters/macosworld/checked.txt) 里的两个任务：什么都不做和错误的结果都不算完成，正确的结果算完成。其中 `sys-and-interface-23c1acf7` 是在“系统设置”里用真实的点击做的；
- 另外 57 个任务：什么都不做时，不算完成。

我们让 Codex（GPT-6.3 Astra，通过 MCP 接入）做了全部 82 个任务，各一次，通过 81 个。在这个过程中，我们发现有八个任务的检查在 macOS 26 上不接受正确的结果，这些任务已经去掉。转换程序和判分还用编造的回答测试过（`adapters/test_mac.py`）。

## 引用

Pei Yang、Hai Ci、Mike Zheng Shou：*macOSWorld: A Multilingual Interactive Benchmark for GUI Agents*，NeurIPS 2025，arXiv 2506.04135。它的仓库注明采用 CC BY-NC 4.0。
