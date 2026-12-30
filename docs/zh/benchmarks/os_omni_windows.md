<!-- translated from 5ba89dff63e1 -->
# OS-Omni 的一个 Windows 任务

[OS-Omni](https://github.com/OS-Copilot/OS-Omni)（NeurIPS 2026，[论文](https://arxiv.org/abs/2611.34232)）有 48 个 Windows 任务。我们转换了其中一个，`windows.notepad.append_text`，为的是在 Tide 的 Windows 上做一个其他基准的任务：记事本里已经打开一个文本文件，agent 要在里面写十二行字，再在一个新文件夹里建三个小文件。**它不是实时基准：** 屏幕上没有东西会自己动。

```bash
uv run adapters/convert.py os_omni_windows --output temp/os_omni_windows
uv run tide run --env windows --agent AGENT --bench os_omni_windows
```

做它的是[有 Windows 文件夹的成品应用](../direct.md#on-windows)。

另外 47 个没有转换，因为它们需要作者自己的机器上的应用和数据。

## 哪些相同，哪些不同

- **文字和检查都是原版的。** 原版的 PowerShell 脚本读取记事本的文件，原版的运行器逐字比较另外三个文件。准备步骤的第一行原样运行，窗口由 Tide 打开。
- **什么时候判分。** 原版只在 agent 说自己做完时检查一次。在这里，四个文件中只要有一个变了，就检查一次；检查一通过，任务就完成。
- **限制时间，不限制步数。** 原版允许 300 步。这里一个任务有 1800 秒。
- **系统**是 Tide 的 Windows，用户名是 `user`。检查里的路径写的是 `C:\Users\User`，指的是同一个位置。

**试过的情况。** 在 Tide 的 Windows 上，用脚本在记事本里输入文字：什么都不做和只做一半都得 0 分，全部做完得满分。还没有模型做过这个任务。
