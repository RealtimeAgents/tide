<!-- translated from c5e0d5110ba1 -->
# 准备电脑

<a id="what-you-need"></a>
## 需要什么

| | Mac | Linux | Windows |
| --- | --- | --- | --- |
| 电脑 | Apple 芯片的 Mac | Linux 电脑 | x86-64 处理器、支持 KVM（`/dev/kvm`）的 Linux 电脑 |
| 软件 | [uv](https://docs.astral.sh/uv/) | uv、[Apptainer](https://apptainer.org/)（含 fakeroot） | uv、Apptainer（含 fakeroot） |
| agent 运行在 | macOS 虚拟机 | Apptainer 沙箱 | Windows 11 虚拟机 |
| 下载 | 24 GB | 0.7 GB | 7 GB |
| 磁盘 | 60 GB | 1 GB | 30 GB |
| 选项 | `--env mac` | `--env linux` | `--env windows` |

只需下载一次。为某个系统编写的任务只能在该系统上运行。

<a id="install"></a>
## 安装

```bash
git clone https://github.com/RealtimeAgents/tide.git
cd tide
uv run tide setup                     # 列出这台电脑能安装什么
uv run tide setup --env mac           # 或 linux、windows
```

可以同时安装一个 agent：`uv run tide setup --env mac --agent freefall`。

<a id="check-the-installation"></a>
## 检查安装

用一个只移动鼠标的 agent 运行示例任务，不需要模型和密钥：

```bash
uv run tide run --task examples/tasks/tea --agent examples/turn_agent.yaml
uv run tide view jobs                 # 打印录像的网址
```

得分为 0 且没有报错，说明安装成功：只移动鼠标本来就无法完成任务。

<a id="connect-a-model"></a>
## 连接模型

agent 使用 `accounts.yaml` 中的账号。文件里不存密钥，Git 也会忽略它：

```bash
cp accounts.example.yaml accounts.yaml
```

| 账号 | 使用什么 |
| --- | --- |
| `codex` | ChatGPT 套餐，通过已登录的 Codex CLI |
| `openrouter` | [OpenRouter](https://openrouter.ai/) 密钥，放在 `OPENROUTER_API_KEY` 里 |
| `openai` | [自己服务器上的模型](direct.md#a-model-on-your-own-server)，例如 vLLM 或 Ollama |

如果只想测试模型，写上它的名字，由 [Lighten](https://github.com/RealtimeAgents/lighten) 使用它来做题：

```bash
uv run tide run --model openai/gpt-6.1-terra --task examples/tasks/tea
```

<a id="use-a-mac-from-linux"></a>
## 从 Linux 使用 Mac

`--env mac:HOST` 在一台能通过 SSH 免密码连接的 Mac 上运行 agent。详见[测试成品应用](direct.md#run-a-task)。

<a id="the-tasks-of-realtime-bench"></a>
## Realtime-Bench 的任务

Realtime-Bench 会自动安装所需版本的 Tide。在 Linux 上需要 x86-64 处理器和 2 GB 磁盘空间：

```bash
git clone https://github.com/RealtimeAgents/Realtime-Bench.git
cd Realtime-Bench
uv sync
uv run tide setup --env linux         # 或 mac
uv run tide list                      # 有哪些任务，哪些 agent 能做
uv run tide run --bench realtime-bench --task nibbles_level1_eat3 \
  --agent examples/waiting_agent
```

<a id="use-a-checkout-of-tide"></a>
### 使用 Tide 的源码副本

要用自己的 Tide 副本运行这些任务，把两个文件夹放在一起，在 Realtime-Bench 中运行：

```bash
uv pip install -e ../tide
export UV_NO_SYNC=1                   # 每个终端都要设置，否则 uv 会恢复指定版本
```

每次 `uv sync` 之后，需要重新运行 `uv pip install`。

<a id="folders"></a>
## 目录

| `tide/` | |
| --- | --- |
| `protocol/` | agent 与 Tide 之间的消息 |
| `interface/` | 供 agent 连接的 HTTP 和 MCP 服务，以及真人试玩页面 |
| `evaluation/` | 运行每一局，计时，写出结果 |
| `evaluation/harbor/` | `tide` 命令、作业和查看器，基于 Harbor |
| `sandbox/` | Linux 桌面：镜像、截图、鼠标、键盘和时钟 |
| `tasks/` | 从文件夹或已安装的包中加载任务 |
| `desktops/` | 任务可选用的初始桌面 |
| `plays/` | 用脚本试玩来检查任务 |
| `direct/` | 在 macOS、Windows 和 Linux 上测试成品应用 |
| `entity/` | 共用的类型和设置 |
