<!-- translated from 828d463d5e86 -->
# OS-Omni 的 Web 部分

[OS-Omni](https://github.com/OS-Copilot/OS-Omni)（NeurIPS 2026，[论文](https://arxiv.org/abs/2611.34232)）测试耗时较长的日常工作：在银行付账单、整理邮箱、做一张电子表格。Web 部分有 48 个任务，用到作者为它编写的 18 个应用。**它不是实时基准：** 屏幕上没有东西会自己动，只看结束时的状态。Tide 另外记录 agent 用了多长时间。

```bash
uv run adapters/convert.py os_omni --list
uv run adapters/convert.py os_omni --task openbank-ace-mira-dana-paperless-alerts-1787715900920-100250 \
  --output temp/os_omni
uv run tide run --bench os_omni --agent examples/turn_agent.yaml
```

## 第一次要花些时间

这些应用不在任何仓库里，只存在于作者发布的 Linux 虚拟机镜像中。适配器从作者那里下载镜像（14 GB），取出应用，再删除其余部分。这一步需要 `curl`、`tar` 和 `zstd`，期间要有 45 GB 空闲磁盘；除下载外，大约要十分钟。最后约有 1 GB 留在 `~/.cache/tide/adapters`。整个过程不启动虚拟机，也不需要 root 权限。读取磁盘用的是 [dissect](https://github.com/fox-it/dissect)，uv 只为这一步下载它。

如果你已经有这个镜像，请写明它的位置，可以是压缩包，也可以是解压后的文件夹。Tide 不会改动它：

```bash
export OS_OMNI_IMAGE=~/Downloads/os-omni-linux-ubuntu-x86-vm-20260831-v3.tar.zst
```

每个任务的文件夹里都有它用到的应用，大小从 14 MB 到 460 MB；全部任务约占 4 GB。

## 有哪些任务

48 个中的 45 个。没有收录的三个是 `opennavigation_route_review_2_1`、`openslide_qa70_review_199367` 和 `opentwitter_community_handoff_snap1`：它们的检查要读取作者自己的运行器写下的 agent 步骤日志。

Linux 部分使用普通的桌面软件，有[自己的适配器](os_omni_linux.md)，因为它需要作者的整台虚拟机。Windows 部分收录了[一个任务](os_omni_windows.md)。其他部分没有收录：macOS（48 个任务）、Android、iOS，以及跨两台设备的任务。

OpenDriver、OpenNavigation、OpenPhotoEdit 和 OpenShop 的任务会在固定的端口（4320、4321、8765、4310）上启动服务器。这几个应用，每个同一时间只能做一个任务。

## 哪些相同，哪些不同

任务的文字、准备步骤和检查都是作者自己的代码，原样运行。检查只运行一次，在 agent 说自己做完之后；检查之前先关闭浏览器，与原版相同。

| | OS-Omni | 这里 |
| --- | --- | --- |
| 机器 | VMware 或 QEMU 里的 Ubuntu | Tide 的 Linux 沙箱，桌面不同，Chrome 较新 |
| 开始时 | 桌面，或应用的窗口 | 总是应用的网页，Chrome 占满屏幕 |
| 限制 | 300 步 | 30 分钟：人平均用 67 步，每步按 25 秒算 |
| 机器的日期 | 当天：有一个服务本应把日期设为 2026 年 5 月 1 日，但它运行失败 | 当天。任务与日期有关时，应用有自己固定的“今天”；只有 OpenFinance 例外，它的检查接受任何月份 |
| 屏幕 | 1920x1080，有些任务是 1360x768 | 1920x1080 |

因此，与论文的得分比较时要谨慎：任务和判分相同，桌面和限制不同。

开始时的状态取自已发布的镜像。作者提到过一些快照，这个镜像里已经没有了；不过，准备步骤会检查任务需要的东西是否都在。

## 注意事项

- **OpenNavigation** 的地图图片来自 openstreetmap.org，地点和路线是它自己的。
- **OpenBank** 的许多行里会显示 `Â·`。作者的文件就是这样。
- **OpenNote** 有一个任务（`opennote-bakery-resume-route-photo2`）在开始时已经存有两条笔记。作者先用另一个 Chrome 把笔记存好，再打开网页；在这里，作者的脚本在已经打开的网页里做这件事。
- **OpenDriver** 在这里用 Chrome 打开；作者让它在自己的窗口里打开，用的是同一个服务器。

## 试过的情况

我们用真实的点击把 `openbank-ace-mira-dana…` 从头做到尾：全部做完时通过；少一笔转账，或者什么都没做，都不通过。OpenNavigation、OpenShop、OpenDriver 和 OpenNote 只在桌面上打开，没有操作，结果都不通过。全部 45 个任务的准备步骤和检查，都在没有桌面的情况下运行过：什么都不做时，没有一个通过。我们让 Codex（GPT-6.3 Astra，通过 MCP 接入）把 45 个任务各做了一次，通过 44 个。

代码和任务采用 Apache License 2.0；镜像里的应用采用什么许可，见镜像的页面。
