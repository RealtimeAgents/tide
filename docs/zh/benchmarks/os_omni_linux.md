<!-- translated from 50847a15bc84 -->
# OS-Omni 的 Linux 部分

[OS-Omni](https://github.com/OS-Copilot/OS-Omni)（NeurIPS 2026，[论文](https://arxiv.org/abs/2611.34232)）测试耗时较长的日常工作。Linux 部分有 48 个任务，使用普通的桌面软件，其中 19 个要用到两三个软件：在 Wireshark 里统计数据包，再把数字写进幻灯片；在 GIMP 里缩放一张照片，再放进报告；在 Thunderbird 里录入两个日程。**它不是实时基准：** 屏幕上没有东西会自己动，只看结束时的状态。Tide 另外记录 agent 用了多长时间。使用网页应用的任务见 [Web 部分](os_omni.md)。

```bash
uv run adapters/convert.py os_omni_linux --list
uv run adapters/convert.py os_omni_linux --output temp/os_omni_linux --task calc-freeze-header-range-hard
uv run adapters/os_omni_linux/image.py        # 只需一次：制作任务所用的虚拟机
uv run tide human --task temp/os_omni_linux/calc-freeze-header-range-hard
```

## 任务所用的机器

这些任务要在作者自己的 Ubuntu 虚拟机里做。你需要一台带 `/dev/kvm` 的 Linux 电脑，每个同时运行的任务占 4 GB 内存，还要装好 [uv](https://docs.astral.sh/uv/)。`image.py` 制作这台虚拟机，只需一次：

1. 下载作者的虚拟机（14 GB）并解压（再占 29 GB）。如果你已经有了，请用 `OS_OMNI_IMAGE` 写明它的位置，可以是压缩包，也可以是解压后的文件夹；它不会被改动。Web 部分用的是同一个文件。
2. 用 `qemu-img convert` 把 VMware 的两层磁盘合成一个 QEMU 磁盘。这是作者指定的方法。
3. 启动这个磁盘，加入 SSH 服务器、Tide 的密钥和 `xdotool`。这一步用的是 [OSWorld 的脚本](../../../adapters/osworld/image.py)，因为这台虚拟机就是 OSWorld 的 Ubuntu，只是多装了一些应用。

转换后的磁盘有 27 GB，和新加的内容一起保存在 `.cache/machines`。制作过程中需要 75 GB 磁盘；如果已经有解压后的文件夹，只需 30 GB。除下载和解压外，用了八分钟。如果电脑的负担太重，虚拟机可能来不及找到磁盘，于是停住不动，直到 `image.py` 在一刻钟后放弃。这时再运行一次即可，它会从转换好的磁盘继续。

## 有哪些任务

48 个中的 45 个。没有收录使用 Delta Chat 的三个：它们的准备步骤要运行 `deltachat_guest_seed.py`，而这个文件既不在作者的仓库里，也不在镜像里。有些任务的名字已经过时：`notepadqq-…` 和 `vscode-…` 实际用 Gedit 做，`spotube-…` 用 Rhythmbox 做。

## 哪些相同，哪些不同

虚拟机、任务的文字、准备步骤和检查都是作者自己的。作者的服务程序在虚拟机里运行，由作者的控制程序向它查询（[judge.py](../../../adapters/os_omni_linux/judge.py)）。检查只运行一次，在 agent 说自己做完之后，或者时间用完时。如果检查中途出错，就没有判分结果，与原版相同。

| | OS-Omni | 这里 |
| --- | --- | --- |
| 限制 | 300 步 | 30 分钟：人平均用 67 步，每步按 25 秒算 |
| agent 怎样操作 | 自己编写 Python 代码 | 用 Tide 的鼠标和键盘 |
| 准备步骤要下载的文档（15 个任务） | 由虚拟机下载 | 放在任务的文件夹里 |

文档随任务一起提供，这样即使网站变了，任务也不变。**日期**是当天的日期。虚拟机里有一个服务，本应把时钟设为 2026 年 5 月 1 日，但它每次启动都会失败（“NTP not supported”）。

有五个任务的准备步骤要等 LibreOffice 启动。这里最多尝试 90 次，而不是 6 次：作者用的虚拟机之前已经打开过 LibreOffice，而这里的每台虚拟机都刚刚启动。

因此，与论文的得分比较时要谨慎，并且要写明：这是 45 个任务的得分，每个任务 30 分钟。

## 注意事项

- 在五个任务（`calc-demographic…`、`calc-freeze…`、`impress-…`）里，作者的准备步骤会把标准答案文档放到虚拟机里，agent 有可能找到它。如果这些任务完成得特别快，请看一下录像。
- 有些任务当初是为一些快照编写的，已发布的镜像里已经没有这些快照。不过，准备步骤需要的东西（例如 Thunderbird 的文件夹）都在镜像的磁盘上。

## 试过的情况

我们让 Codex（GPT-6.3 Astra，通过 MCP 接入）在虚拟机里把 45 个任务各做了一次，通过 44 个。在 `calc-demographic-profile-pivots-hard` 里，它多加了一列，而作者的表格里没有这一列。

另有三个任务，我们用编造的回答代替虚拟机，运行了作者的准备步骤和检查：什么都不做，不通过；只做一半，不通过（试了一个）；全部做对，通过（试了两个）。

```bash
uv run --with pytest pytest adapters/os_omni_linux
```

代码和任务采用 Apache License 2.0；镜像采用什么许可，见镜像的页面。
