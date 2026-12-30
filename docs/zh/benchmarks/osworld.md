<!-- translated from c2153cb4ec65 -->
# OSWorld

[OSWorld](https://arxiv.org/abs/2404.07972) 是最知名的电脑操作测试：在 Ubuntu 桌面上做普通的工作，用到 Chrome、LibreOffice、GIMP、VLC、VS Code 和 Thunderbird，也有要跨几个应用的任务。一个任务就是一句话，只看结果：一个文件、一项设置、一个打开的网页。屏幕上没有东西会自己变化，所以它不测试反应。

这是第一代 OSWorld，用的是它仓库的最新状态。作者另外做了第二代，任务都是新的，见 [OSWorld 2.1](osworld2.md)。

<a id="start"></a>
## 开始

你需要一台带 `/dev/kvm` 的 Linux 电脑，装好 [uv 和 Apptainer](../get_started.md#what-you-need)，有 40 GB 磁盘；每个同时运行的任务占 4 GB 内存。在 Tide 的文件夹里运行：

```bash
uv run adapters/osworld/image.py                          # 只需一次：制作任务所用的虚拟机
uv run adapters/convert.py osworld --output temp/osworld --task vs-code-9d425400
uv run tide human --task temp/osworld/vs-code-9d425400    # 自己做一遍
uv run tide run --bench osworld --agent AGENT
```

第一行下载作者自己的 Ubuntu（12 GB），并启动一次，加入 Tide 连接它所需的东西：SSH 服务器和 `xdotool`。新加的内容放在叠加的第二个磁盘里，作者的磁盘保持原样。两个磁盘都在 `.cache/machines` 里：`osworld-original.qcow2`（24 GB）和 `osworld.qcow2`。

第二行如果不写 `--task`，就转换全部任务。这要下载 1 GB，也就是各任务开始时用到的文档，并写出 1.8 GB。

## 有哪些任务

原版的 `test_all.json` 有 368 个任务，这里收录 310 个。没有收录的有：

- **49 个要访问真实网站的任务**，例如某家航空公司的网站。这些网站会拒绝许多电脑，原版通过付费代理访问它们。这样的任务可能因为与 agent 无关的原因失败，网站一改版就不能用了。`convert.py --all` 也会写出它们，并在 `task.toml` 里标上 `live_site = true`；它们的得分要单独报告。
- **8 个需要 Google 账号的任务。**
- **`02ce9a50`**：它的检查用一个软件包读取图片里的文字，而这个软件包要带上 PyTorch。

这 310 个里，有些仍会打开真实网站，但那些网站谁都可以访问。另有 26 个**无法完成**，例如在没有蓝牙的机器上“打开蓝牙”：agent 必须用动作 `fail` 说明做不到。它们标有 `can_be_done = false`。

## 哪些相同，哪些不同

- **桌面、句子和检查都是原版的。** 桌面由原版自己的代码布置，判分也由它完成，固定在一个 commit（由 [judge.py](../../../adapters/osworld/judge.py) 运行，环境由 uv 建立）。如果检查中途出错，就没有得分，与原版相同，这次测试不计入成绩。
- **只判一次**：在 agent 说 `done` 或 `fail` 之后 20 秒，或者时间用完之后 20 秒。有 142 个任务，原版会先按下保存或导出文档的快捷键，所以 agent 在这些任务里不必自己保存。得分可以是 0 到 1 之间的部分分，它就是这次测试的 `reward`。
- **限制时间，不限制步数。** 原版在 15 步后停止 agent，步数也可以自己选。这里一个任务有 900 秒，与 Harbor 版的这些任务相同。人做这些任务，用时的中位数是 112 秒，通过了 72%。
- **模型思考时，时钟照走。** 原版会等模型。这在这里影响不大，因为没有东西会变化。
- **agent** 看到的桌面相同，都是 1920x1080 像素，通过 MCP 时缩小到 1280x720；只是没有鼠标指针，而原版的画面里有。它用 Tide 的动作操作，不是自己编写 Python 代码。用户的话里写有密码，与原版的提示词相同。原版关闭了按键的重复输入；在这里，按键按住半秒后就会重复。

因此，这里的结果接近 OSWorld 自己的排行榜，但不是同一种测量。请写明：这是 310 个任务的结果，每个任务 900 秒。论文里的数字来自这些任务的较早版本。

## 试过的情况

我们让 Codex（GPT-6.3 Astra，通过 MCP 接入）在虚拟机里做了 85 个任务，各一次：75 个得满分；原版以平均分为准，这里的平均分是 0.894。其余十个中，有四个是无法完成的任务，agent 没有说明做不到，而是做了别的事。`os-5812b315` 没有通过，因为它建立的用户无法登录，而检查会试着登录；用脚本照用户的话去做，在同一台虚拟机上可以通过。其他任务还没有试过。

**电脑很忙时**，虚拟机要一两分钟才能启动，截一次屏偶尔要 20 到 40 秒。

全部任务都转换过：每个任务都能加载，它的步骤和检查在原版代码里都存在。判分用五个任务的编造结果测试过，以一个替身代替虚拟机：什么都不做、做对、做错、放弃。

```bash
uv run --with pytest pytest adapters/osworld
```

## 引用

Tianbao Xie 等：*OSWorld: Benchmarking Multimodal Agents for Open-Ended Tasks in Real Computer Environments*，NeurIPS 2024，arXiv 2404.07972。代码采用 Apache License 2.0。
