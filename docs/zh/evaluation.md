<!-- translated from cc6eaf4d5c02 -->
# 运行评测

本页说明怎样评测一个 agent，从启动命令一直讲到查看结果。全部选项和字段见[参考](reference.md)。要编写 agent，见[接入 agent](connect_an_agent.md)。

所有命令都在任务仓库的根目录下运行，例如 [Realtime-Bench](https://github.com/RealtimeAgents/Realtime-Bench)。运行之前，先在仓库的环境里装好 Tide（见[准备电脑](get_started.md)）。`configs/` 下的文件属于任务仓库，Tide 把输出写到仓库的 `temp/`。命令里出现 `../tide` 时，任务仓库旁边要有一份 [Tide 源码](get_started.md#use-a-checkout-of-tide)。

`tide` 负责运行 agent：agent 卡片说明它是谁，启动命令说明怎样启动它。每一局开始时，agent 连接这一局的接口，然后开始操作。

本页的示例用 **Codex** 当 agent，对应的文件是 `../tide/examples/codex.yaml`：只要登录了 Codex，就能照着输入。旁边的 `claude_code.yaml` 是 Claude Code。要换成你自己的 agent，就换成它的文件；怎样制作 agent，见[接入 agent](connect_an_agent.md)。

<a id="run-an-agent"></a>
## 运行 agent

```bash
# 一个模型，由我们的开源 agent Lighten 来用它
export OPENROUTER_API_KEY=...      # 最好用设了额度的 key
uv run tide run --model openai/gpt-6.1-terra --task ./tasks

# 你自己的 agent；这里是 Codex
uv run tide run --bench realtime-bench --agent ../tide/examples/codex.yaml
```

`--agent` 指定由谁来做任务。你自己的 agent 用它的文件夹指定，也可以写文件夹里的 `agent.yaml`。这个文件就是 agent 的[卡片](#run-another-agent)，再加上 `command`，即每一局用来启动它的命令：

```yaml
name: my-agent
version: 1.0.0
models:
  - model: openai/gpt-6.1-terra
command: python {folder}/my_agent.py {address} {token} --model {model}
```

agent 使用 HTTP 还是 MCP，命令都一样：一局只有一个地址，两种方式都可以连。命令中的占位符由 Tide 填入：

| 占位符 | 值 |
| --- | --- |
| `{address}`、`{token}` | 这一局接口的地址和令牌 |
| `{folder}` | `agent.yaml` 所在的文件夹。命令本身在你运行 Tide 的目录里执行 |
| `{model}` | 使用的模型：`models` 里的主模型，或者 `--model` 指定的模型 |
| `{effort}` | 模型的思考强度：它的 `reasoning_effort`，或者 `--effort` 指定的强度；都没有写时为空 |
| `{run_dir}` | 这一局的目录 |
| `{agent_dir}` | 这一局的 `agent/` 目录，由运行器创建，供 agent 存放自己的记录。这一局结束后，运行器读取其中的 `usage.jsonl`（见[查看用量](#check-usage)） |
| `{card}` | 本次运行所记录的卡片文件 |

启动命令会和结果一起保存，所以 Tide 拒绝含有密钥的命令，例如 `env OPENAI_API_KEY=sk-... my-agent`。请把密钥设为环境变量，agent 会继承它；也可以用 `--ae OPENAI_API_KEY=sk-...` 传入，Tide 会从结果中去掉它的值。

`--model MODEL` 让 agent 改用另一个模型，前提是它的命令里有 `{model}`；`--effort high` 让它多思考一些，前提是命令里有 `{effort}`。结果里会记录这两项。单独写 `--model` 时不需要你自己的 agent，[由 Lighten 用这个模型来做](direct.md#a-model-by-its-name)。

Tide 自带的 agent 直接写名字，例如 `--agent benson`；`tide list` 会列出它们。它们是[成品应用](direct.md)，住在任务的机器里，自己看屏幕、自己操作。

结果写到 `jobs`。Tide 的作业由 [Harbor](https://github.com/harbor-framework/harbor) 执行。Tide 默认关闭 Harbor 的使用数据上报；要上报，请在 shell 中设置 `HARBOR_TELEMETRY=1`。

常见用法：

```bash
# 你的 agent；这里是已经登录的 Codex
AGENT=../tide/examples/codex.yaml

# 只跑基准中的部分任务：--task 可以重复，也接受通配符
uv run tide run --bench realtime-bench --task nibbles_level1_eat3 --task 'rt_*' \
  --agent $AGENT

# 不属于任何基准的任务，用它的文件夹指定
uv run tide run --task path/to/task --agent $AGENT

# 每个任务跑三次（见“重复测试”）
uv run tide run --bench realtime-bench --agent $AGENT -k 3

# 指定结果目录的名字
uv run tide run --bench realtime-bench --agent $AGENT --job-name first-run

# 只显示最终配置，不运行
uv run tide run --bench realtime-bench --agent $AGENT --print-config
```

<a id="choose-the-tasks"></a>
### 选择任务

`--bench` 指定一组任务，`--task` 从中选出一部分；不写 `--task` 就运行整组。两个选项至少要写一个。基准可以是：

- 已安装的任务包，用名字指定：`realtime-bench`；只要某个版本时写 `realtime-bench@1.5`。成品应用拿到的是放在完整桌面上的同一批任务，结果里叫 `realtime-bench-desktop`；它的得分不能与 `realtime-bench` 的直接比较；
- 任务文件夹，用路径指定，例如 `../Realtime-Bench/tasks`；文件夹在 `temp/` 里时，也可以只写名字。[其他基准的适配器](benchmarks/README.md)就把任务写到 `temp/`：运行 `uv run adapters/convert.py osworld --output temp/osworld` 之后，写 `--bench osworld` 即可。

任何 agent 都可以做这些任务；任务可以在本机运行，也可以在 Mac 上运行（`--env mac:HOST`）；成品应用还可以[在 Windows 上](direct.md#on-windows)运行（`--env windows`）。每个任务都写明了自己适用于哪些系统（`task.toml` 里的 `systems`）。如果一组任务分属几个系统，一个作业只运行适用于当前系统的那些，并在开头说明有多少个、略过了哪些。因此，同一个基准在每个系统上各有一个得分，只按那个系统的任务计算；每个系统各运行一次，`tide report` 可以把这些作业并排列出。用 `--task` 点名的任务不会被略过：如果它不能在当前系统上运行，就什么都不启动。

`tide run --help` 列出常用选项，[运行选项](reference.md#run-options)逐一解释。要比较多个 agent，请给每个 agent 单独建一个作业：`tide report` 要求一个作业只有一个 agent。

### 先试两个任务

```bash
uv run tide run --bench realtime-bench --task nibbles_level1_eat3 --task rt_campfinch_fernbar_cue_split_a \
  --agent $AGENT
```

两次测试都应当正常结束，没有准备环境、模型服务商或判分程序的错误。`reward` 为 0 也是有效结果，只表示任务没有完成。

单次测试的时限由两部分组成：按这一局的时钟、速度和时长，它最多需要的真实时间；再加 10 分钟（用文件夹给出的任务是 25 分钟），用于准备环境和整理记录。如果机器较慢，时间不够，请加上 `--agent-timeout-multiplier 2`。

<a id="cap-the-cost-of-a-job"></a>
### 限制作业的花费

`--max-job-cost-usd` 限制一个作业的总花费：各次测试的费用合计达到这个美元数后，不再启动新的测试。不写这个选项就没有上限：

```bash
# agent 要会报告自己的花费，Codex 不报告
uv run tide run --bench realtime-bench --agent my-agent --job-name first-run --max-job-cost-usd 20
```

运行开始时会打印上限，结束时会打印作业的实际花费。

- **正在运行的测试会跑完**，一次测试的费用在它结束时才计入。因此作业的花费可能超过上限，超出的部分最多是达到上限时正在运行的那些测试的费用；默认 `-n 1` 时，只有一次测试在运行。达到上限后，失败的测试也不再重试。
- **计入的费用**是 agent 写在[用量文件](#check-usage)里的费用，作业的每次测试都算：不论任务完成与否，也包括作废的、失败的、重试的，以及恢复作业之前已经跑过的。费用未知的决策按零计算；测试在文件复制出来之前就被终止的，也按零计算。
- **不报告费用的 agent** 不会被停下，因为 Tide 看不到它花了多少。卡片上没有这项信息，所以 Tide 在第一次出现这种测试之后发出警告。对这样的 agent，请用 `--task` 少选一些任务，或者设置 `max_actions`。
- **没有启动的测试**算缺失，不算失败。`tide report` 会说明作业因为费用上限而不完整。要补跑这些测试，请用更高的上限或 `unlimited` 恢复作业；不写这个选项，就沿用原来的上限：

  ```bash
  uv run tide resume jobs/first-run --max-job-cost-usd 50
  ```

这个上限只用来保护你的钱包，不属于实验设置：上限不同的作业可以互相比较；只要作业完整，不论上限是多少，排行榜都接受。`max_cost_usd` 是另一种限制：它会结束[一局](#limit-the-actions-or-the-cost)，因此会改变这次运行测量的内容。

<a id="run-tasks-by-their-folders"></a>
### 用文件夹运行任务

一个任务可以就是一个文件夹，里面有它需要的一切：用户说的话、桌面、网页的服务器和判分程序。这种任务不用通过软件包注册，测试 Mac 应用时用的也是同一个文件夹。[编写任务](write_a_task.md)介绍怎样制作。在 `tide run`、`tide serve`、`tide human` 和 `tide check` 中，`--task` 都可以接受这样的文件夹，或者装有多个任务文件夹的目录：

```bash
uv run tide run --agent $AGENT --task ../tide/examples/tasks/tea
```

Tide 自带两个任务，在 Tide 的源码文件夹里直接写名字即可，例如 `--task youtube`。`tide list` 会列出它们：

- [`youtube`](../../examples/tasks/youtube)：在真的 YouTube 上找到一首歌并播放，边放边按用户说的做：调音量、全屏、暂停、跳转、换歌。需要联网。
- [`tea`](../../examples/tasks/tea)：把水烧到 80 度，再把陆续出现的杯子倒满。只需要 Chrome。

**只运行你信任的任务。** 桌面在沙箱里，但任务的 `server.py` 和 `grade.py` 在这台电脑上以你的身份运行，agent 的启动命令也一样。

- **机器缺少什么**，Tide 在启动之前就会指出，每个任务一行：可能是桌面用到的某个应用；如果桌面是用 AppleScript 布置的，缺的就是 macOS。如果任务的[服务器在一个镜像里运行](write_a_task.md#a-server-in-a-linux-image)，这个镜像也在此时构建。
- **对话。** 第一句话就是[任务单](connect_an_agent.md#the-task-sheet)里的目标。之后的每句话到了该说的时候，作为[用户的消息](#tasks-whose-user-speaks)送出：流式运行中立刻送到，回合制中随下一帧送到。从说出到送到的这段时间，也计入 agent 的用时。
- **选项。** 每句话有自己的时限，所以 Tide 拒绝 `duration_minutes`。任务按真实时间运行，所以 token 时钟、暂停时钟和 `tempo` 也会被拒绝。`--language en` 让用户说英语，但只能用于[带有英语句子](write_a_task.md#a-second-language)的任务。其他[运行选项](reference.md#run-options)与别处相同。
- **可以操作的范围。** 如果桌面上只有任务的网页，agent 就只能操作这个网页，和所有网页任务一样。如果桌面上还有其他窗口，agent 可以操作整个桌面，而每一帧只有画面。
- **得分**的算法与[成品应用](direct.md#the-score)相同：`reward` 是完成的句子所占的比例，有多个目标的句子按目标逐个计算；要得到 `pass`，必须完成所有句子，并且没有犯错。如果一局因为 Tide、沙箱或任务本身出故障而中断，这一局不计入，并且会重跑一次。
- **记录**包括每次测试都有的那些文件，另外还有 `agent/benchmark/events.jsonl`：用户说了什么，以及 Tide 从屏幕上的程序读到的内容，每次有变化就记一条。

`tide report A B` 把这样的作业与做过同样任务的[产品和真人](direct.md#compare-products)的作业并排比较。一个作业要么用任务文件夹，要么用已安装基准的任务，不能混用。

<a id="on-a-mac"></a>
#### 在 Mac 上运行

加上 `--env mac:HOST`，同一条命令就会在 macOS 虚拟机里运行任务文件夹。虚拟机所在的 Mac 要用 Apple 芯片，本机要能通过 SSH 以 `HOST` 这个名字连上它。`tide serve` 也有这个选项。agent 仍在本机运行，连接方式不变，通过 HTTP 或 [MCP](#connect-an-agent-through-mcp)：

```bash
uv run tide setup --env mac:my-mac      # 在那台 Mac 上制作镜像 tide-macos，只需一次
uv run tide run --env mac:my-mac --agent $AGENT --task ../tide/examples/tasks/tea
```

如果 Tide 就在这台 Mac 上运行，两条命令都不写 `--env`（见[就在这台 Mac 上](direct.md#on-the-mac-itself)），agent 就在虚拟机旁边运行。

每一局都使用镜像的一份全新克隆。Mac 需要满足什么条件、怎样在镜像里添加应用，见[测试成品应用](direct.md#run-a-task)。与 Linux 的不同之处：

- **agent 可以操作整个桌面**，即使任务只有一个网页也是如此。它只能看到画面：卡片的 `observation` 不是 `screenshot` 时，Tide 会拒绝。
- **按键。** `meta` 是 Command 键，`alt` 是 Option 键。Mac 没有 `insert`。Mac 的快捷键大多用 `meta`，例如 `meta+c`。
- **时间。** 一台虚拟机需要一到两分钟才能就绪。每次取画面、每次点击都要在本机和 Mac 之间往返：往返需要 0.07 秒时，每次约 0.14 秒；在沙箱里是 0.01 秒。
- **网络**无法断开：带有 `no-network` 的任务会被拒绝。
- **同时运行的数量。** Apple 允许一台 Mac 同时运行两台这样的虚拟机（`-n 2`），它们共用这台 Mac 的处理器。

<a id="a-run-in-a-file"></a>
### 把一次运行写进文件

命令行上的内容也可以写在文件里。文件采用 [Harbor 作业](https://github.com/harbor-framework/harbor)的格式；Harbor 没有对应位置的内容写在 `tide:` 下面，就像在 [task.toml](write_a_task.md) 里写在 `[metadata.tide]` 下面一样：

```yaml
# configs/runs/smoke.yaml
datasets:
  - name: realtime-bench
    task_names: [nibbles_level1_eat3, rt_campfinch_fernbar_cue_split_a]
agents:
  - name: configs/agents/my-model.yaml
n_attempts: 3

tide:
  seed: 7
  duration_minutes: 5
```

```bash
uv run tide run -c configs/runs/smoke.yaml
uv run tide run -c configs/runs/smoke.yaml --seed 8   # 命令行优先于文件
```

| 命令行 | 文件里 |
| --- | --- |
| `--bench`、`--task` | `datasets`：写题集的 `name`，或者任务文件夹的 `path`，再加 `task_names`。只运行一个任务的文件夹：`tasks: [{path: examples/tasks/tea}]` |
| `--agent`、`--model` | `agents`：`name` 与 `--agent` 的写法相同，另有 `model_name`。一个文件只写一个 agent |
| `--env mac:my-mac` | `environment: {type: mac:my-mac}` |
| `-k`、`-n`、`--job-name`、`--jobs-dir` | `n_attempts`、`n_concurrent_trials`、`job_name`、`jobs_dir` |
| Tide 的其他选项 | 写在 `tide:` 下面，名字里的 `-` 换成 `_`，例如 `account`、`clock`、`simulated_user`、`max_job_cost_usd` |

Harbor 的其他字段里，还可以写 `retry`、`agent_timeout_multiplier`、`quiet` 和 `debug`；其余的对 Tide 的作业不起作用，写了会被拒绝。路径相对于运行 `tide` 的目录，与命令行相同。命令行上的 `--agent` 会取代文件里关于 agent 的全部内容。

**重新运行一个作业。** Harbor 在每个作业的结果里都保存一份这样的文件 `config.json`，其中所有内容都已填好：

```bash
uv run tide run -c jobs/first-run/config.json
```

它包含这台计算机上的路径，所以在别的计算机上请自己写一个用名字的文件。两种文件都不放密钥：密钥留在环境变量或[账号文件](direct.md)里。

<a id="run-another-agent"></a>
### 运行其他 agent

只要 agent 通过每一局的接口操作，运行方式就都一样，换上它自己的卡片和命令即可。卡片是一个 YAML 文件：

| 字段 | 值 |
| --- | --- |
| `name`、`version` | 可用字母、数字、`.`、`_` 和 `-`；`version` 还可以用 `+` |
| `models` | 列出每个 `model`，可以附带 `revision`、`reasoning_effort` 和 `role`（结果中显示 `role` 为 `main` 的模型） |
| `source` | 可选：agent 的代码在哪里 |
| `observation` | 每一帧包含什么。`screenshot`：只有画面；`som`：另加网页的控件，供在画面上标记控件的 agent 使用（set-of-mark）；`som_controls`：再加控件的状态、焦点和无障碍树 |
| `hears` | 模型是否接收声音（默认 false）。设为 true 后，每个任务的帧都会带上[桌面播放的声音](connect_an_agent.md#sound) |
| `reports_output_tokens` | 每个动作是否报告这次决策的输出 token 数（默认 false） |
| `tools` | 除鼠标和键盘外，agent 的模型还有哪些工具，例如 shell。只要列出任何一个，`tide` 就拒绝这张卡片（默认没有） |
| `settings` | 其他会改变 agent 行为的设置 |

agent 拿到地址和令牌之后要做什么，见[接入 agent](connect_an_agent.md)。要手动启动 agent，请运行 `uv run tide serve --agent my-agent --task TASK_ID`，它会打印每一局的地址和令牌。

<a id="connect-an-agent-through-mcp"></a>
### 通过 MCP 接入 agent

支持 MCP 的 agent，例如 Claude Code 或 Codex，不用安装我们的任何东西就能参加测试。每一局的地址下都有一个 MCP 服务器，路径是 `/mcp`（Streamable HTTP），用这一局的令牌作 bearer token。时钟、规则和得分与其他 agent 完全相同。

| 工具 | 作用 |
| --- | --- |
| `task` | 返回目标和规则。读取它不会启动任何东西 |
| `look` | 返回当前帧和剩余时间。当前帧是一张带编号的截图，1280 × 720 像素，JPEG 格式。第一次 `look` 启动这一局。在流式运行中，它还带回先前动作的结果；加上 `newer_than`，它会等到有新内容才返回 |
| `gui_action` | 执行一个鼠标或键盘动作，agent 用编号指明动作依据的是哪一帧。在回合制运行中，它返回结果和下一帧；在流式运行中，收到动作就立即返回 |
| `cancel` | 仅用于流式运行：撤回还没有开始的动作 |
| `finish` | 仅用于[只判一次](write_a_task.md#a-sentence-that-is-judged-once)的任务：agent 用 `done` 或 `fail` 表明自己已经做完，这一局或当前这一段工作随即结束 |
| `ask_user` | 仅用于[可以向用户提问](write_a_task.md#a-user-who-can-be-asked)的任务：用文字提一个问题。回答会随之后的 `look` 或动作结果一起到 |

卡片必须写 `observation: screenshot`：

```yaml
# claude-code/agent.yaml
name: claude-code
version: 2.1.354                 # claude --version
models:
  - model: anthropic/claude-sonnet-5-6
    role: main
observation: screenshot
```

**手动运行。** 先启动一局，再把它打印的地址加到 agent 里：

```bash
uv run tide serve --agent claude-code --task TASK_ID
# TASK_ID  Interface: http://127.0.0.1:7015 TOKEN

# Claude Code
claude mcp add --transport http tide http://127.0.0.1:7015/mcp --header "Authorization: Bearer TOKEN"

# Codex 从环境变量读取令牌
codex mcp add tide --url http://127.0.0.1:7015/mcp --bearer-token-env-var TIDE_TOKEN
export TIDE_TOKEN=TOKEN
```

然后启动 agent，让它用 Tide 的工具完成这一局。`claude mcp list` 显示它是否连上。每一局的令牌都不同，所以用完要移除这个服务器（`claude mcp remove tide`、`codex mcp remove tide`）。一局结束后，服务器随之停止。

**在作业中运行。** 文件里的 `command` 在每一局启动 agent，并填入地址和令牌。Tide 的 [`examples/`](../../examples) 为 Claude Code（`claude_code.yaml`）和 Codex（`codex.yaml`）各准备了一个文件和一个脚本。脚本让模型使用 Tide 的工具，同时禁用 shell、文件访问和上网。请在文件里写上你的版本；模型可以写在文件里，也可以用 `--model` 指定：

```bash
uv run tide run --bench realtime-bench --task TASK_ID --agent ../tide/examples/codex.yaml --model MODEL
```

如果只有 Tide 的源码，请把 `--bench realtime-bench --task TASK_ID` 换成 `--task examples/tasks/tea`，把 `../tide/examples` 换成 `examples`。

其他 agent 也要写一个这样的脚本。如果是你自己编写的 agent，可以从 [`mcp_agent.py`](../../examples/mcp_agent.py) 改起。agent 在一局结束前退出，这一局就作废。因此，当模型提前停下时，上面两个脚本会一直等到 Tide 来结束它们，这段时间里任务世界照常运行。

**做不到的事。** 遇到下面几种设置，agent 仍能连上，但每个工具都只返回原因，时钟也不会启动：

- token 时钟和费用上限（`max_cost_usd`）：agent 不报告 token 数和费用；
- `som` 和 `som_controls` 两种观察方式：帧里没有标记；
- 每次 `look` 返回多帧（`frames_per_look`）。

这样的运行也没有自己的用量数据，token 数和费用都是未知。用户说的话，以及流式运行中动作的结果，模型只有在调用工具时才能收到：MCP 不会主动向模型推送任何内容。

<a id="choose-a-clock"></a>
## 选择时钟

| 时钟 | 时间怎样推进 | 选择方式 |
| --- | --- | --- |
| 真实时间（默认） | 真实时间：观察、网络、推理和动作的延迟都计入 | `--clock wall` |
| Token | 模型服务商报告的输出 token 数 ÷ `tokens_per_frame` | `--clock token --tokens-per-frame 64` |
| 暂停 | 每个动作推进一帧；动作在 agent 观察到的那一刻生效 | `--clock token --tokens-per-frame unlimited` |
| 真实时间，另设世界速度 | 真实时间 × `tempo`：2 表示世界快一倍，0.5 表示慢一半 | `--tempo 2` |

基准的标准设置是真实时间时钟，token 时钟和暂停时钟用于对比。token 时钟按每个动作报告的输出 token 数计时，所以卡片上写着 `reports_output_tokens: false` 时，`tide` 拒绝使用它。

排名使用真实时间时钟，由维护者运行。token 时钟下的结果依赖 agent 自己报告的 token 数，因此不能用于排名。

时钟、速度、时限、帧率、每回合动作数或每次 `look` 的帧数不同，结果就不能互相比较。排行榜只接受默认设置（见[提交](https://github.com/RealtimeAgents/Realtime-Bench/blob/main/docs/submit.md)）。

`configs/runs/` 里有现成的文件，用的是 `claude-opus-5`，可以直接运行：

```bash
uv run tide run -c configs/runs/token-clock.yaml   # 暂停时钟用 paused-clock.yaml
```

<a id="change-the-worlds-speed"></a>
### 改变世界的速度

使用真实时间时钟时，`tempo` 表示每过一个真实秒，任务世界里过去多少秒。模型的思考速度不变，所以世界越快，任务中两个事件之间留给它的时间就越短；世界越慢，时间就越长。用它可以比较同一个 agent 在 0.5×、1× 和 2× 下做同一批任务的表现：

```bash
for tempo in 0.5 1 2; do
  uv run tide run --bench realtime-bench --tempo $tempo --agent $AGENT --job-name tempo-$tempo
done
```

`tide serve` 也接受 `--tempo`。把这些作业合成一份报告，就能看到 [agent 跟得上的最高速度](#several-tempos)。

- **1× 这一组**也要写 `tempo=1`。只要设置了 `tempo`，哪怕是 1，Tide 都会冻结世界，再由自己推进它；不设置时，世界自己运行，这就是原生的真实时间时钟。两者分开记录，从不放进同一份报告。所以，如果有一组不设 `tempo`，它与其他组的差别就不只是速度。
- **任务。** 世界必须能够暂停，并且能逐帧推进。所有游戏和网页任务都满足这个条件。桌面应用的任务要能[报告应用运行到哪里](#desktop-tasks-on-the-other-clocks)，才满足条件；其他测试在沙箱启动之前就会被拒绝。token 时钟和暂停时钟不接受 `tempo`：在这两种时钟下，世界跟着模型的输出走，速度由 `tokens_per_frame` 决定。流式运行可以使用 `tempo`。
- **世界秒。** 时限、帧率、等待和按住按键的时长都按世界秒计算，所以无论 `tempo` 是多少，这一局的内容都一样：5 分钟的一局，2× 时用 2.5 个真实分钟，0.5× 时用 10 个。因此，回合制的 agent 在 0.5× 时大约多做一倍决策，费用也大约多一倍；2× 时大约减半。录像按真实时间播放。
- **世界跟不上时。** 如果世界落后超过 0.25 世界秒，并且持续 2 个真实秒，这次运行就作废：结果是 `error`，原因是 `tempo_not_sustained`。这是环境的故障，不是 agent 的失败。负担重的游戏能跑多快取决于机器，请先用最高的 `tempo` 试一遍任务。用 WebGL 绘图的游戏需要 GPU 才能加速；用 CPU 绘图时，它可能连 1× 都达不到。
- **慢速世界里的长拖动。** 一个动作最多用 10 个真实秒，所以在 0.5× 时，超过 5 世界秒的拖动会提前结束。
- **agent。** agent 连接时读到的任务单写有 `tempo`，它的代码可以据此调整自己的超时和节奏。服务商对帧率的限制按真实秒计算：Gemini Live 的上限是 1 fps，所以在默认的 `model_input_fps=1` 下跑不了 2×。这时每一组都要用 `--model-input-fps 0.5` 运行。

排行榜不接受设置了 `tempo` 的运行。

<a id="delay-every-action"></a>
### 延迟每个动作

`action_delay_s` 让每个动作推迟指定的世界秒数再生效。用它不必换更慢的模型，就能看出同一个 agent 的成绩怎样随延迟增大而下降；也可以给多个 agent 加上相同的延迟，再作比较：

```bash
for delay in 0.5 1 2; do
  uv run tide run --bench realtime-bench --action-delay-s $delay --agent $AGENT --job-name delay-$delay
done
```

`tide serve` 也接受 `--action-delay-s`。没有延迟的那一组不写这个选项。

- **时钟。** 只能用于真实时间时钟，回合制和流式都可以。token 时钟和暂停时钟会拒绝它：在前者中，动作何时生效由输出 token 数决定；在后者中，动作在作出决策的那一帧生效。
- **回合制。** 是否到了时限、任务是否已经结束，都在动作生效时判断。到那时还在延迟中的动作不会执行。等待也会推迟：生效之后才开始计时。一个回合的[动作列表](#several-actions-in-one-turn)只推迟一次，其中的动作从那时起依次执行。没有产生动作的决策不推迟。
- **流式。** 每个动作各自推迟，所以生效的顺序和间隔与到达时相同。agent 在动作生效之前取消它，动作就会撤回。如果动作因为引用的帧不合要求而被拒绝，那么它在到达时就会被拒绝，不等延迟。
- **agent** 不会得知有延迟，它的模型也不会。回合制的 agent 可以察觉到：动作的答复来得更晚。
- **记录。** 回合制动作记在 `action_lifecycle.jsonl` 中，写明何时到达（`action_arrived_unix_s`）、何时生效（`action_resolved_unix_s`）。流式动作对应 `episode_trace.jsonl` 中的 `ActionResolved`，其中有 `arrived_at` 和 `landed_at`，单位是这一局开始后的秒数。`model_latency_s` 不包含这段延迟；回合制动作的 `frame_age_at_action_s` 和流式运行的 `arrival_to_start_s` 包含它。

没有单独的选项用来推迟截图。对回合制的 agent 来说，截图之后扣留一段时间再交给它，与推迟动作效果相同：模型看到的是同一帧，动作也在同一时刻生效。推迟截图的时刻则不同：决策用时不变，但模型看到的帧要新一些，新的程度正好是这段延迟。

延迟不同的结果不能互相比较。排行榜不接受设置了延迟的运行。

<a id="several-actions-in-one-turn"></a>
### 一个回合执行多个动作

在基准里，回合制的一次决策默认是一个动作；在[用文件夹指定的任务](#pace-of-task-folders)里，最多可以是 100 个。设置 `actions_per_turn` 后，agent 可以根据一张截图规划一串动作，一次提交，数量不超过设定的值。它适合模型反应比游戏慢的情况：

```bash
uv run tide run --bench realtime-bench --actions-per-turn 5 --agent $AGENT
```

`tide serve` 也接受 `--actions-per-turn`。

- **顺序和时间。** 动作一个接一个执行，每个都和单独提交时一样，世界同时继续运行。动作之间没有帧，下一次 `look` 才显示它们的效果。每个动作执行之前，都要检查时限和任务是否结束。列表里的 `wait` 会让时间先过去，再执行下一个动作；`hold_key` 不等按键松开就继续，所以 `hold_key right, wait 0.4, key space` 会在按住右方向键期间按下空格键。
- **列表何时中止。** 某个动作被拒绝时，列表就中止，因为后面的动作是以它为前提规划的。余下的动作不执行，记录为 `skipped_rejection`；如果是这一局结束了，就记录结束的原因，例如 `not_applied_time_limit`。agent 收到的是 `not_run` 和[原因](connect_an_agent.md#what-came-of-an-action)。`done` 或 `fail` 不会结束任何东西：它在原位当作一次等待执行，列表继续。只有任务单写着 `ended_by: agent` 时，它才会结束这一局；这时它不能放在列表里，否则会被拒绝，必须单独发送。
- **时钟。** 一个回合的输出 token 只计一次，计在第一个动作之前；后面的每个动作，都从前一个动作结束时的时钟位置开始。与单独提交时一样，在 token 时钟和暂停时钟下，列表里的等待和敲击按键会推进世界，点击不会。
- **结果。** `decisions` 统计回合数，`actions_executed` 和 `actions_failed` 统计所有动作。[运行摘要](reference.md#run-summary)按状态统计列表里的动作。
- **agent。** 任务单写明一个回合最多可以有多少个动作。agent [把它们作为列表提交](connect_an_agent.md)。如果列表里的动作太多，或者其中有一个无效，就一个也不执行，与无效动作的处理相同。通过 MCP 接入的 agent 用工具 `gui_actions` 提交列表。

流式运行随时接受动作，因此拒绝这个选项。排行榜不接受设置了它的运行。

<a id="pace-of-task-folders"></a>
### 任务文件夹的节奏

已安装基准的各次运行必须一致，所以一个回合只有一个动作，下一帧要等到 `fps` 的下一步才来，也就是每秒一帧。用文件夹指定的任务则让每个 agent 按最适合自己的方式去做。因此，它们在回合制下默认使用 `fps=10` 和 `actions_per_turn=100`，除非你另外指定：动作之后，最多十分之一秒就有下一帧。`--fps 1 --actions-per-turn 1` 可以恢复基准的节奏。在流式运行中，帧率默认仍是 1，除非你另外指定，因为每一帧都会送给 agent，而 agent 可能要为每一帧付费。

`tide report` 会写明这两个值，并把取值不同的运行分开。

<a id="give-several-frames-per-look"></a>
### 每次 `look` 返回多帧

回合制的一次 `look` 只返回一幅静止画面，模型无法从中看出物体移动得多快。设置 `frames_per_look=4` 后，一次 `look` 返回当前帧和它之前的最多 3 帧。这些是上一次 `look` 之后经过的最新的环境帧（`fps`），从旧到新排列，每帧都带有时间。经过的帧不够时，返回的就少；第一次 `look` 没有更早的帧。取值范围是 2 到 10。

```bash
# 每次决策让暂停的世界前进 400 毫秒，下一次 look 给出其中的 4 帧
uv run tide run --bench realtime-bench --clock token --tokens-per-frame unlimited --fps 10 \
  --model-input-fps 2.5 --frames-per-look 4 --agent $AGENT
```

`tide serve` 也接受 `--frames-per-look`。

- **间隔。** 相邻两帧相隔 1/`fps` 秒。在暂停时钟下，一次决策让世界前进一个模型输入帧，所以 `fps` 要大于 `model_input_fps`；两者相等时，只有等待或敲击按键才会留下更早的帧。在 token 时钟下，返回的是 `look` 之前的最后几帧；截取它们不会推进时钟。
- **真实时间时钟。** 模型思考和动作执行期间，Tide 在一旁同步截取屏幕。没有任何环节等待截屏：沙箱太忙、来不及给出的帧就会缺失。
- **较早的帧包含什么。** 只有一幅图像和它的时间。标记、网页结构和坐标都属于当前帧。
- **agent。** 较早的帧放在 `look` 结果的 `earlier` 里。agent 只在这一次决策中，把它们放在当前截图之前给模型看。Tide 的 MCP 服务器拒绝这个选项。

流式运行本来就逐帧发送画面，因此拒绝这个选项。取值不同的运行从不放进同一份报告。排行榜不接受设置了它的运行。

<a id="limit-the-actions-or-the-cost"></a>
### 限制动作数或费用

一局在时限到达时结束；任务提前结束时，这一局也提前结束。另外还有两种限制，默认关闭：

```bash
uv run tide run --bench realtime-bench --max-actions 100 --agent $AGENT
uv run tide run --bench realtime-bench --max-cost-usd 0.5 --agent my-agent   # 要会报告自己的花费
```

`tide serve` 也接受 `--max-actions` 和 `--max-cost-usd`。它们适用于所有时钟，可以与 `tempo` 或动作延迟一起使用，回合制和流式都可以。同一局可以同时设置两种限制。

- **怎样结束。** 使限制达到的那个动作仍会执行，它的按键和等待也会持续到规定的时长。这一局在随后的第一帧结束，也就是 agent 本来要再次 `look` 的时刻。此时冻结状态并判分，与时限到达时相同。如果在这之前任务已经结束或时间已经用完，就以那个时刻为准。
- **结果。** 如果这时任务已经完成，结果是 `pass`，否则是 `fail`，因为计分时间并没有用完。运行摘要的 `stop_reason` 是 `action_limit` 或 `cost_limit`。
- **什么算一个动作。** Tide 受理的每个动作都算：已执行的动作、被环境拒绝的动作、等待，以及 Tide 为 `done`、`fail` 或无效回复执行的等待。[列表](#several-actions-in-one-turn)里的每个动作都单独计数。用完 `max_actions` 的那个动作执行后，列表就停止：余下的不执行，记录为 `not_applied_action_limit`。流式运行中，动作在到达时计数，所以被新动作取代的和被取消的也算，但到达之前就取消的不算。不算动作的有：不采取动作的回复、超时的回合，以及引用了未知帧的动作请求。
- **什么算费用。** 以 agent 自己报告的花费为准，Tide 看不到账单。这个限制防止意外花费，但无法约束少报费用的 agent。agent 随每个动作报告累计费用，所以一局的花费最多可能超出限制一次决策的费用；在流式运行中，还可能超出 agent 在两个动作之间的全部花费。使费用达到限制的列表已经整个付过费，所以会全部执行。
- **价格未知**不等于免费。在有费用限制的运行里，只要一个动作没有带累计费用，这次运行就作废：结果是 `error`，原因是 `missing_cost`，于是运行在第一次决策后就停止。有的服务商随每次回复返回费用，例如 OpenRouter；如果 API 不返回费用，请改用 `max_actions`。通过 MCP 接入的 agent 不报告费用，不能运行这样的一局。
- **agent** 可以在任务单上读到这两个限制。

排行榜不接受设置了任何一种限制的运行。

<a id="tasks-whose-user-speaks"></a>
## 用户会说话的任务

在有些任务里，agent 工作期间用户会继续说话：更正、补充或叫停原来的要求。任务文件夹用[句子](write_a_task.md#what-the-user-says)来写这些话。如果任务来自已安装的软件包，就由任务的类声明说什么、什么时候说：可以是任务世界的某一秒，也可以是某件事发生之后：

```python
from tide.tasks.contract import UserMessage

def user_messages(self):
    return (
        UserMessage("Make it 12 seats, not 8.", at_s=20),
        UserMessage("Stop. Cancel the booking.", when=lambda: self.booking() == "submitted"),
    )
```

- **什么时候说。** 任务拿到种子并准备好环境之后，Tide 向它要一次消息列表，每条消息只说一次。`at_s` 是这一局开始后的世界秒数，在所有时钟下都一样，动作延迟也不会改变它。每次读取状态后，只要任务还没有结束，Tide 就检查 `when`：真实时间时钟下每帧一次（`fps`，默认每秒一次），token 时钟下每一步和每个动作之后一次。`when` 应当根据任务已经读到的内容作答。一局结束之后才到时间的消息不再说出。
- **agent 收到什么。** 消息的文字，标明来自用户，并附上说出的时间。回合制中，消息随下一帧送到。每次决策只有一帧，所以在模型思考时或动作执行时（包括执行动作列表时）说出的消息，要等到下一次决策。流式运行中，agent 立刻收到。任务单不会预告这些消息；只有在用户会继续说话的[任务文件夹](#run-tasks-by-their-folders)里，任务单才会写明（`user_speaks`）。
- **判分。** 传给 `evaluate_snapshot` 的快照里有 `user_messages`，按声明的顺序每条消息一项：`text`、`said_at_s`、`received_at_s` 和 `decision`；没有发生的项为 null。如果要对 agent 怎样处理消息判分，任务就必须知道消息到来时自己的状态：可以把状态变化连同时间写入日志，也可以在 `when` 里保存状态。
- **结果。** `run_summary.json` 里有同样的列表。查看器把每条消息显示在收到它的那次决策之前。

这些消息属于任务，不是运行选项。它们都是文字，agent 不能回答用户。

<a id="desktop-tasks"></a>
## 桌面任务

`category` 为 `desktop` 的任务在真实的桌面应用里进行，不在 Chrome 里。agent 只能通过截图看到屏幕，用普通的 GUI 动作操作。任务文件夹用一个文件写明[桌面](write_a_task.md#the-desktop)上有什么。来自已安装软件包的任务则要做下面这些事：

- **镜像。** 适配器的 `sandbox_image()` 指定装有应用的容器镜像；`sandbox_image_for()` 为每个任务确定镜像。
- **应用。** 任务继承 `tide.tasks.desktop_app.DesktopApp`：`app_command()` 启动应用；`window` 是一个 `WindowMatch`，按标题、程序或两者一起指定应用的主窗口。任务不打开浏览器时，屏幕由 `tide.sandbox.observation.desktop_capture.DesktopSceneCapture` 截取。
- **机器。** 任务通过 `self.machine` 访问自己所在的计算机，它是一个 `tide.sandbox.machine.Machine`：`put()` 把文件复制进去，`run()` 运行命令，`read_file()` 把文件读回来。运行器在调用 `provision()` 之前设置好它。用哪种机器由适配器的 `machine()` 选择，默认是 Linux 沙箱（`tide.sandbox.linux_machine.LinuxMachine`）。Tide 还有 Linux 上的虚拟机（`linux_vm.LinuxVm`）和 Mac 上的虚拟机（`tide.direct.mac_machine.MacMachine`）。其他操作系统要另写一个类。这个类只需要实现 `Machine` 的第一组方法；如果没有实现供 agent 使用或供应用使用的方法，它会说明这一点，Tide 就在启动之前拒绝相应的任务。
- **动作规则。** `Task.action_policy(scene_capture)` 返回一个 `tide.sandbox.action_policy.ActionPolicy`：浏览器任务用 `browser_policy()`，桌面任务用 `desktop_policy()`。两者都拒绝机器在 `escape_chords` 中列出的快捷键，前者还拒绝 Chrome 的快捷键。
- **时钟。** 使用真实时间时钟。任务也可以支持 token 时钟、暂停时钟和世界速度（见[下文](#desktop-tasks-on-the-other-clocks)）。
- **WSL2 上的 GPU。** `gpu_backend()` 选择 GPU 的配置方式。在 WSL2 上，应用的容器会挂载 `/dev/dxg` 和 `/usr/lib/wsl`，`LinuxMachine` 启动应用时会设置 `GALLIUM_DRIVER=d3d12`（`gpu_app_environment()`）。

<a id="desktop-tasks-on-the-other-clocks"></a>
### 其他时钟下的桌面任务

使用 token 时钟、暂停时钟或设置了[世界速度](#change-the-worlds-speed)时，Tide 让应用按一个单独的时钟运行。这个时钟可以停住，可以按 `tempo` 走，也可以一步一步推进。只有应用使用这个时钟；截图、agent 的输入、录像和应用周围的桌面都按真实时间运行。应用停住时收到的输入，会在它恢复运行后按顺序送达。使用原生的真实时间时钟时一切不变：应用按机器的时间运行。

任务只要实现一个方法 `app_time_s()`，就能支持这些时钟。它返回应用运行到了第几秒，按应用自己的时间计算，并且要从应用自身的状态读出，例如已经绘制的帧数除以帧率。这个方法同时也是验证手段：从起点开始，Tide 每隔几秒就把它与应用的时钟比较一次；设置了 `tempo` 的运行在结束时还会再比较一次。如果两者相差超过 0.25 秒加 1%（`tempo` 大于 1 时，0.25 秒要乘以 `tempo`），或者应用有某个进程不跟随这个时钟，这次运行就作废（`error`，原因是 `tempo_not_sustained`）。没有这个方法的任务，在沙箱启动之前就会被这些时钟拒绝。

编写任务时要注意：

- 从起点到这一局结束，不管 agent 做什么，`app_time_s()` 都要自己向前走。不要用 agent 能够暂停的播放位置，否则 agent 可以让自己的运行作废。如果应用把这个值写入文件，每秒至少要写十次。
- 应用看到的是它自己的日期。比较时间时要用 `self.app_unix_s()`，不要用宿主机的时钟；`start_episode()` 给出的 `clock_origin` 就是这种时间。
- 读取文件不需要特别处理。通过 HTTP 或 websocket 向应用本身提问时，要放在 `with self.app_answers():` 里，因为应用可能正停着：这样它会运行起来，而它的时间保持不动。如果程序靠自己的定时器作答，而不是在连接到来时作答，那么这时它不会回答；请让它把状态写入文件。
- 一局结束时，应用是停住的；如果因时限 T 结束，它正好停在 T。应用还必须完成的收尾工作，例如关闭录制文件，由 `evaluation_snapshot()` 放在 `with self.app_running():` 里执行；结束之后发生的事不要计入。
- 如果应用依靠声音服务器或其他进程来计时，就由 `app_command()` 启动那个进程，使它与应用使用同一个时钟：`["bash", "-c", "pulseaudio --start && exec player"]`。

不用 agent 也能检查任务，大约需要三分钟：

```bash
uv run tide check --clock --task TASK_ID
```

它分别在 `tempo` 为 0.5、1、2 时和暂停时钟下运行任务，打印应用按自己的计数走得多快；还会像真实运行那样，在停住的世界里调用 `episode_over()` 和 `evaluation_snapshot()`。

限制：

- **文件和屏幕上的时间。** 磁盘上的文件时间是真实时间。应用以外的东西不会变慢：桌面的工具提示、另一台机器上的服务器，都按真实时间运行。
- **速度。** 如果应用每一秒（按它自己的时间）的工作量不变，那么 2× 时它只有一半的时间来完成。它会保持计时准确，但会丢帧；如果任务要对绘制的内容判分，就要自己检查帧数。请先用最高的 `tempo` 试一遍任务。OBS Studio 在 2× 时需要 GPU：软件渲染丢失了 1.1% 到 14% 的帧，使用 GPU 时最多丢失 0.2%。
- **按真实时间走的定时器。** Linux 沙箱不会调整 `alarm`、`setitimer`、`timer_settime` 和套接字的超时。应用停住多久，它们就提前多久触发，这在暂停时钟下影响最大。运行记录中的 `real_timers` 和 `tide check --clock` 会列出设置了这类定时器的进程；运行仍然有效。
- **token 时钟下的输入。** 应用停住期间发出的点击和输入的文字，会在应用时间的同一瞬间送达。如果应用会忽略十分之一秒内的第二次点击，那么这里的第二次点击也会被忽略。敲击一次按键占 1/60 秒。按住按键时，重复输入由 Tide 发送，所以按应用的时间重复。机器不能按住的键只能敲击；能按住的键列在 `Machine.holdable_keys` 里。
- **其他操作系统。** 时钟由机器提供（`Machine.clock_problem()` 和它后面的四个方法）。Linux 沙箱有这样的时钟；其他机器类要么自己提供，要么拒绝。

<a id="play-a-task-yourself"></a>
## 自己动手做任务

想知道任务对人来说有多难，可以亲自做一遍。你做的就是 agent 要做的那次运行：起点、时钟、判分和结果文件都相同。

```bash
uv run tide human --task nibbles_level1_eat3 --player Ada
```

它找一个空闲的通道，在那里启动任务，然后打印一个地址：`Play: http://localhost:<port>`。在本机的浏览器里打开它，或者转发这个端口。页面上有任务说明，内容与 agent 的任务单相同；还有一个“开始”按钮，按下它就开始这一局，作用与 agent 的第一次 `look` 相同。开始之后，页面显示沙箱的屏幕和剩余时间；结束时显示你是否通过，以及你的得分。在终端按 `Ctrl-C` 停止运行。刷新页面，或者关掉再打开，都会从这一局的当前位置继续。中文浏览器里页面显示中文，其他浏览器里显示英文；任务自己的文字保持原样。

`--player` 给这次运行写上名字。`--bench`、`--seed`、`--duration-minutes` 和 `--tempo` 是运行自己的选项，与 `tide serve` 的相同。时钟是真实时间时钟。只对模型有意义的选项这里都没有：其他时钟、回合、帧、动作列表、延迟，以及动作数和费用的限制。

- **规则**与 agent 的相同。如果某次按键或点击在 agent 那里会被拒绝，它也不会送到沙箱，页面会用一句短话告诉你。被拒绝的有 Chrome 的快捷键和工具栏、应用周围的桌面，以及任务不接受的按键。剪贴板不共享。如果在页面外松开鼠标按键，就按在页面边缘松开处理。如果任务接受点击但不接受拖动，按下鼠标就算在按下的位置点击一次。
- **你的操作**记在 `human_input.jsonl` 里：每次按键、鼠标按键和滚轮操作，都带有位置和时间；被拒绝的操作还带有原因，用的是 agent 会读到的文字。运行摘要的 [`human_input`](reference.md#run-summary) 统计它们的数量，可以与模型的动作数对照。每按一个键都算一次，而 agent 的一次 `type` 不管文字多长都只算一个动作。鼠标指针的移动只保存在录像里。
- **结果**是一个与 agent 的运行一样的目录 `temp/<time>/human-1-<id>/<task>/`，摘要和报告里写有 `"played_by": "human"`。它不能与 agent 的运行一起进入报告：`tide report` 会拒绝它。

[用文件夹指定的任务](#run-tasks-by-their-folders)一句接一句地提出要求。页面显示当前要做的那句；屏幕显示它已经完成后，就出现下一句。每句话从出现时开始计时。时限不会拦住你：超过时限才完成的句子显示为“做到了，超时”，不算按时完成；点“跳过”可以放弃一句。只有带目标的句子会在时限到达时结束。`--language en` 让句子以英语给出，前提是任务有英语句子。这种任务不能使用 `--duration-minutes` 和 `--tempo`。加上 `--env mac:HOST`，任务会在[你面前那台 Mac 的一个窗口里](direct.md#play-a-task-yourself)进行。

页面无法约束真人的地方：

- 沙箱自己的 VNC 端口（6011 和 6012，每个通道再加 1000）在本机上一直开放。如果有人绕过页面直接打开它们，就能操作整个桌面，不受规则约束，也不留记录。
- 真人看到的是连续变化的屏幕，agent 得到的是其中的一些帧。
- 请在本机或离本机很近的地方操作。连接较慢时，画面和你的输入都会延迟，而这次运行不会测量延迟了多少。

## 测试成品应用

有些产品自己看桌面、自己操作，例如某个 Mac 应用。这类产品也用 `tide run` 测试，在 macOS 或 Windows 虚拟机里，或者在 Linux 沙箱里运行，见[测试成品应用](direct.md)。

## 用脚本试玩检查任务

`tide check` 不用模型就能检查三件事：任务可以完成；做错会失败；不看屏幕盲目操作会失败。它接受任务的 ID 或文件夹。任务的脚本试玩写在 `tests/plays.py` 里，见[编写脚本试玩](write_a_task.md#scripted-plays)。

<a id="run-jobs-in-parallel"></a>
## 并行运行作业

每次测试占用一个单独的通道，从 1 号开始取第一个空闲的。所以 `-n 2` 同时运行两次测试，几个作业也可以同时运行。各通道的浏览器、显示器和端口彼此分开，但共用服务商的配额和宿主机的资源。通道隔离的是状态，不能用来隔离不可信的代码。

`--ek lane=3` 让作业只在 3 号通道上运行。如果测试开始时这个通道正忙，结果就是 `invalid`，所以它只适合不并行测试的作业。只要本机有程序在监听某个通道的任何一个端口，这个通道就算忙。这个程序可能是另一局，包括作业已被终止的那些；可能是被终止的一局留下的桌面，用 `apptainer instance stop tide-sandbox-L3` 可以关掉它；也可能是任何其他程序。

N 号通道的服务端口等于基础端口加上 1000 × N。宿主机有一个临时端口范围（`/proc/sys/net/ipv4/ip_local_port_range`），向外的连接从中取得本地端口。如果某个通道有端口落在这个范围内，那么通道的服务启动时，端口可能已被某个连接占用。因此，Tide 在作业开始之前就拒绝这样的通道。Linux 的默认范围是 32768–60999，这时 0–23 号通道可用，更高的通道只有少数可用；报错信息会列出本机可用的通道。

<a id="a-computer-that-is-too-busy"></a>
### 计算机太忙的时候

不管计算机忙不忙，任务都按真实时间往前走，所以计算机太忙会改变成绩：agent 会变慢；画一帧才走一步的页面也会变慢，任务反而变容易。

- **作业开始前**，Tide 先观察计算机三秒。空闲的资源不够这个作业用时，命令就此结束，并说明缺什么。在 Tide 的沙箱里，一局需要 2 个处理器和 3 GB 内存；在 Mac 上，需要的是虚拟机的大小，没有改过就是 4 个处理器和 8 GB（用 `tart set IMAGE --cpu N --memory MB` 修改）；在 Windows 上需要 6 个处理器和 8 GB。用了 `-n`，就要乘以同时运行的局数。
- **运行过程中**，每秒看一次处理器和内存，每秒看一百次机器有没有停住。机器停住不动超过 5 秒的一局说明不了 agent 的水平：会重跑一次，再出现就记为 `error`。计算机只是忙，不会中止任何一局。
- **结束后**，`tide report` 在 `machine` 一栏写出三个数，例如 `11 s, 10.7 GB, 0.06 s`：所有处理器都被占满了多少秒，最少剩下多少内存，机器最长停住了多久。计算机和它的虚拟机取较差的一个，多次测试取最差的一次。先看第一个数：有这么久，有程序在等。两台机器各自的数据在 `verifier/evaluation.json` 的 `computer_load` 和 `machine_load` 里（[各字段的含义](package.md#episodejson)）。

<a id="view-results"></a>
## 查看结果

<a id="the-scores"></a>
### 成绩

`tide run` 跑完后，会按[排行榜](https://realtimeagents.org/)的规则在你的计算机上算出同样的几项成绩并显示出来：

```text
my-agent 1.0.0 · my-model (low): 15 tasks, 3 runs of each

           Passed  Pass@1  Pass^3  Time per Task  Time per Step  Tokens per Task  Cost per Task
Overall  18 of 45   40.0%   20.0%         113.2s          4.71s             367K          $0.60
Work      5 of 15   33.3%   20.0%         156.2s          5.02s             412K          $0.68
Life      6 of 15   40.0%   20.0%         110.7s          4.40s             352K          $0.57
Play      7 of 15   46.7%   20.0%          72.7s          4.55s             337K          $0.55
```

| 列 | 含义 |
| --- | --- |
| Pass@1 | 通过的局数占总局数的比例 |
| Pass^3 | 三次都通过的任务占任务总数的比例；要用 `-k 3` 运行，换成别的次数，就是那么多次都通过的比例 |
| Time per Task | 平均一局用多长时间 |
| Time per Step | 从一次操作到下一次操作平均隔多久。等待不算操作。对于成品应用，间隔不到半秒的按键算一次操作，连续滚动滚轮也算一次 |
| Tokens per Task | 平均每局的 token 数，输入和输出合在一起。由 [agent](reference.md#the-agents-usage-file) 或 [Tide](direct.md#count-its-tokens) 统计 |
| Cost per Task | 平均每局的费用，以服务商给出的为准 |

第一行下面按任务的类别分行，类别就是 `task.toml` 里 `[metadata]` 表的 `category`；只有一种类别时不分。没有通过的局也计入以上各项。如果有几局的 token 数或费用不知道，表格下面会写明。再下面是每一遍的开始时间，以及每个任务每一遍的结果和它自己的平均值。如果还有局没有跑完，就没有 Pass@1；`tide resume JOB` 会把它们补上。

作业的文件夹里有同样内容的 `scores.json`，其中包括每一局的数据；`tide report JOB` 的最后也会再显示一次。同一个 agent 的三个作业就是它的三遍：`tide report JOB1 JOB2 JOB3`。

<a id="in-the-browser"></a>
### 在浏览器里

```bash
uv run tide view jobs --port 18081
```

如果端口被占用，可以给出一个范围，例如 `--port 18081-18089`。打开一个作业，再打开一次测试：**Trajectory** 显示每次 `look` 和它返回的画面，以及每个动作和它的结果；**Recording** 播放计分区间的录像，并在画面上叠加动作。这里的画面是缩小的副本（最大 1280 x 720），每张大约 10 到 40 KB。agent 当时收到的原始帧是 JPEG，最大约半 MB，保存在运行目录的 `frames/` 里：每秒 20 帧、运行五分钟，就是 3 GB。在流式运行的一局里，只有动作引用过的 `look` 才有画面。agent 的名字后面会附上平时关闭、这次运行设置了的选项，例如 `tempo 2`；使用 token 时钟时是 `tokens_per_frame 64`。

一次测试的文件在 `jobs/<job>/<trial>/` 里：录像是 `agent/recording.mp4`，[运行摘要](reference.md#run-summary)是 `agent/benchmark/run_summary.json`，Tide 自己的输出是 `agent/runner.log`。这个日志的第一行写着运行目录 `temp/<time>`。其中这一局的目录是 `<name>-<version>-<id>/<task>/`，其余文件都在那里。最重要的有两个：`agent.log` 是 agent 打印的内容；`access_log.jsonl` 记录 agent 的每个请求何时到达、得到什么答复。

| 结果 | 含义 | 得分 |
| --- | --- | --- |
| `pass` | 任务已完成 | 1 |
| `fail` | 任务结束时没有完成；或者[动作数或费用的限制](#limit-the-actions-or-the-cost)先结束了这一局 | 0 |
| `timeout` | 计分时间用完，只用于已安装基准里的任务 | 0 |
| `error` | 服务商或基础设施故障，列在 **Errors** 下 | 0 |

[任务文件夹](#run-tasks-by-their-folders)的得分是完成的句子所占的比例，与结果是哪一种无关。在任务文件夹里，时间用完算 `fail`；至于是不是因为时间用完，要看 [`ended`](#how-a-trial-ended)。Pass@1 是通过的任务数除以全部任务数。旁边还显示 agent 在没有完成的任务上走了多远（见[进度](#progress)）。

没有结果的测试不计入；它所在的作业不完整，也就没有 Pass@1：

| 状态 | 发生了什么 |
| --- | --- |
| `invalid` | 有几种情况：测试在 agent 启动之前就失败了，例如通道正忙；agent 使用[另一个版本的协议](connect_an_agent.md#address-token-and-version)，原因里会写明要更新什么；Tide、沙箱或任务的故障中断了任务文件夹的一局，而这一局由你自己的 agent 运行（[成品应用](direct.md#what-counts-against-the-product)的按 0 分计）；测试由另一个版本的 Tide 记录，要用那个版本才能读取 |
| `interrupted` | 测试被中途停止，例如按了 Ctrl-C |
| `not finished` | 测试还在运行，或者已被强行终止 |
| `missing` | 作业里没有这个任务的测试 |

`tide report` 分别统计每种状态，并列出这些测试和原因。`uv run tide resume jobs/first-run` 会运行作业中被中断、被终止和从未启动的测试，以及文件夹任务里出故障的那几局。如果还要重跑其他作废的测试，请写出它们的错误名，例如 `-f CancelledError -f RuntimeError`。

<a id="how-a-trial-ended"></a>
### 一次测试是怎样结束的

得分说明完成了多少，旁边的 `ended` 说明这次测试因为什么结束。`tide report` 两项都会打印；如果[任务的文件夹写明了](write_a_task.md#who-made-it)，前面还有任务的版本和作者：

```text
task                  version  by        score  ended
doom-mancubus-normal                     23.5%  task over: The fight was lost
tea                   1.2      Ada, Bo   40.0%  1 time limit, 1 task over: The water boiled
tea-easy              1.0      Ada      100.0%  passed
```

| 任务文件夹的 `ended` | 因为什么结束 |
| --- | --- |
| `passed` | 全部完成 |
| `time limit` | 一句话的时间用完了 |
| `task over: ...` | 这句话已经不可能完成；冒号后面是任务自己的说明 |
| `agent finished` | agent 说自己做完了，或者产品的 `run.sh` 返回了；只出现在[要等这个信号](write_a_task.md#a-sentence-that-is-judged-once)的任务里 |
| `given up` | 真人跳过了这句话 |
| `error: ...` | 产品或它的脚本在这句话上出了故障 |
| `not said` | 用户后面要说的话，一直没有等到该说的时候 |

- **有几句话没有完成**时，写出每种原因各有几句：`2 time limit, 1 agent finished`。如果每句话都完成了，但产品做了不该做的事，这里就写那件事，例如 `Closed a window of Chrome`。
- **出错的测试**写出错的原因。被[动作数或费用的限制](#limit-the-actions-or-the-cost)停下的运行，写 `action limit` 或 `cost limit`。
- **已安装基准里的任务**，得分是 100% 或 0%，`ended` 是这次运行停止的原因，也就是[运行摘要](reference.md#run-summary)里的 `stop_reason`，例如 `time limit`。
- **空着**表示不知道，例如由较早版本的 Tide 运行的任务文件夹。

每句话因为什么结束，详情写在这次测试的[判分结果](direct.md#what-a-trial-keeps)里。

<a id="decisions-and-checkpoints"></a>
### 决策与检查点

除了得分，任务还可以报告事情发生的时间。这时，作业的 **Trials** 表格和判分程序的输出会为这次测试各显示一行：

```text
decisions: 5 correct, 1 wrong, 3 late, 2 missed
checkpoints: 3 of 5 reached
```

- **决策**是任务要求 agent 作出反应的时刻，每个时刻都有一个窗口，在窗口内行动才算对：`correct` 是在窗口内做了正确的动作，`late` 是过了窗口才做正确的动作，`wrong` 是做了别的动作，`missed` 是没有动作。这样就能区分“做对了但太晚”和“做错了”。
- **检查点**是任务的各个步骤，以及到达每一步的时间。

它们既不改变得分，也不改变结果。[报告](reference.md#decisions-and-checkpoints)会把提供了这些数据的任务加总。[任务文件夹](#run-tasks-by-their-folders)的检查点就是它的句子和目标；它不评判决策。来自已安装软件包的任务从 `evaluate_snapshot` 返回这两项，作为两个可选的键，时间以世界秒计：

```python
return {
    "resolved": False,
    "evaluation_version": 1,
    "decisions": [
        {"id": "send", "opens_at_s": 130, "closes_at_s": 240, "acted_at_s": 245.5, "grade": "late"},
    ],
    "checkpoints": [
        {"id": "sent", "reached_at_s": 245.5},
        {"id": "signed", "reached_at_s": None},
    ],
}
```

判断由任务来做。Tide 检查格式，也检查判断与时间是否一致：只有 `missed` 的 `acted_at_s` 是 `None`；`correct` 的时间必须在窗口内；`late` 的时间不能早于窗口结束。只要有一项格式不对，这次运行就作废，算判分程序的故障。如果根据任务的记录分不清某个时刻该属于哪一种，就不要把它列进来。

<a id="progress"></a>
### 进度

任务的进度表示一局走了多远：0 是起点，1 是达到目标。即使几个 agent 完成的任务都很少，进度也能分出它们的高下。`tide report` 把它印在 Pass@1 旁边，`tide view` 在单次测试和作业中显示它。它从不改变得分或结果。对任务文件夹来说，进度是完成的句子所占的比例，有多个目标的句子按目标逐个计算，也就是[得分](direct.md#the-score)。

| 任务的情况 | 它的进度 |
| --- | --- |
| `evaluate_snapshot` 返回 `progress` | 就是这个数，0 到 1；返回 `None` 时没有进度 |
| 返回 `checkpoints` | 到达的检查点所占的比例；任务完成时为 1 |
| 是浏览器游戏 | （最高分 − 初始分）÷（目标分 − 初始分） |
| 其他 | 没有进度 |

- 平均值只计算有进度的任务，并写明有多少个：`41.3% (5 of 8)`。如果一个任务没有进度，报告中它的 `progress` 是 `null`，`progress_missing` 说明原因。`tide run` 中出错的测试也没有进度，但在 Pass@1 里算作没有完成。
- 丢了一条命，或者得分后来又下降，都不会减少进度：以最高分为准。
- 没有完成的任务，进度也可能是 1：每一步都做到了，但违反了某条规则。

编写已安装软件包里的任务时：

- 如果目标是某种结局，没有可以逐步提高的分数，例如赢得一场比赛，就返回 `"progress": None`；任务完成时也要这样返回。否则，只有完成了的测试会计入进度。
- 把 agent 必须做的事设为检查点。“没有改动其他东西”不算步骤：什么都不做的 agent 也能满足它。

<a id="repeats"></a>
## 重复测试

实时运行每次都不一样：同一个 agent 可能这次完成了任务，下次却没有。`-k N` 让作业中的每个任务运行 N 次，`tide report` 再按这 N 次测试报告每个任务。

一个任务的 N 次测试使用同一个[任务种子](reference.md#task-seed)，也就是作业的 `--seed`，所以起始内容相同。各次测试的差别来自 agent 的采样和时间因素，即模型和网络的延迟、机器的负载。重复测试衡量的是 agent 完成这些任务实例的稳定程度，不能说明它在其他实例上表现如何；要了解后者，请[每个种子运行一个作业](#several-seeds)。

命令会打印摘要。报告中有这些字段：

| 范围 | 字段 |
| --- | --- |
| 一个任务 | 各次测试，以及每次的结果和[结束的原因](#how-a-trial-ended)；`solved_trials`、`solve_rate`、`solved_every_trial` 和 `progress`；`progress` 是有进度的各次测试的平均值 |
| 一个类别，以及整个基准 | `success_rate`：就是 Pass@1；`solved_every_trial_rate`：就是 Pass^N，即 N 次测试全部完成的任务所占的比例；以及 `success_rate_spread` |

`success_rate_spread` 是按任务计算的平均值的标准误：各任务自己的 Pass@1 的样本标准差，除以任务数的平方根。它表示换一批同类任务时，平均值会变动多少。因此，任务越多，它越小；如果任务总是成功或总是失败，增加测试次数不会让它变小。只有一个任务时没有这个值（`null`）。

- `error` 算作没有完成的测试。各种结果的计数，以及用量和费用，都包括所有测试。
- 只要有一个任务的有效测试少于 N 次，作业就不完整，没有 Pass@1。报告会列出不计入的测试各是什么情况。
- `tide view` 把一个任务的各次测试并排显示，每次一个方块。
- 排行榜要求每个任务测三次：`-k 3`（见[提交](https://github.com/RealtimeAgents/Realtime-Bench/blob/main/docs/submit.md)）。

<a id="several-seeds"></a>
## 多个种子

换一个[任务种子](reference.md#task-seed)，就得到任务的另一批实例。请为每个种子运行一个作业，再合成一份报告：

```bash
for seed in 1 2 3; do
  uv run tide run --bench realtime-bench --agent $AGENT -k 3 --seed $seed --job-name seed-$seed
done
uv run tide report jobs/seed-1 jobs/seed-2 \
  jobs/seed-3 --output seeds.json
```

报告显示每个任务在每个种子下完成了几次测试；对类别和基准，还显示每个种子的 Pass@1、它们的平均值，以及两种离散程度：

| 字段 | 单个种子的 Pass@1 的标准差 |
| --- | --- |
| `seed_spread` | 实际测得的、种子之间的标准差 |
| `repeat_spread` | 假设所有种子难度相同，仅由每个任务 N 次测试的随机性造成的标准差 |

两者接近时，不能说明种子之间有差别。如果每个任务在每个种子下只测一次，就没有 `repeat_spread`，而 `seed_spread` 会包含各次运行之间的变化。

- 这些作业只能有种子不同。如果两个作业的种子相同，或者 agent 卡片、基准、Tide 版本、`-k` 或运行设置不同，Tide 会拒绝，并指出差别在哪里。
- 标有 `*` 的任务（`takes_seed: false`）不使用作业的种子：它每次的内容都相同，所以换种子只相当于重复测试。Tide 从任务得知这一点：它的 `applied_seed` 是 `None`，或者是它固定使用的种子。如果任务声称用了种子，实际上没有用，Tide 无法发现。

<a id="several-tempos"></a>
## 多种速度

如果几个作业只有[速度](#change-the-worlds-speed)不同，`tide report` 会说明 agent 能跟上多快的世界。请为每种速度运行一个作业，都加上 `-k 3`，再合成一份报告：

```bash
uv run tide report jobs/tempo-0.5 jobs/tempo-1 \
  jobs/tempo-2 --output tempos.json
```

- **可持续速度。** 一个任务的可持续速度，是 agent 每次测试都能完成它的最高速度，而且在所有更低的速度下也必须每次都完成。在 2× 时完成、在 1× 时没有完成的任务，可持续速度不是 2×。`none` 表示在最低速度下也没有做到每次都完成。
- **世界跟不上时。** 以 `tempo_not_sustained` 结束的测试，测出的是机器的能力，所以不计入。如果某个速度因此没有其他测试，就显示 `not measured`。如果某个速度因此缺少测试，可持续速度就停在它之前，即使更高的速度已经完成：`>= 1` 表示 1 可以持续，而下一个速度的测量不足以下结论；`unknown` 表示最低的速度就是这样。作业自己的报告仍把这样的测试算作没有完成。
- **Pass@1。** 类别和基准的 Pass@1 只计算在每种速度下都测过的任务，这样各种速度的 Pass@1 针对的是同一批任务；`measured` 写明有多少个。
- **哪些会被拒绝。** 每个作业的速度都必须设置，并且互不相同。没有设置 `tempo` 的作业使用原生的真实时间时钟，不等于 `tempo` 为 1 的作业。如果作业还有任何其他不同，包括种子，也会被拒绝。

<a id="check-usage"></a>
## 查看用量

- 只计算 agent 报告的输出 token 数。没有报告的数量一直是未知，绝不会当作 0。

回合制测试的 `run_summary.json` 保存 agent 所报告的输出 token 的两个合计：`token_accounting` 统计这一局已经结算的结果；`spend_accounting` 还包括 agent 迟交的结果，也就是 Tide 已经放弃的那些决策的结果。

agent 还可以把用量写入这一局目录下的 `agent/usage.jsonl`：每次调用模型写一行，包含输出和输入 token 数，以及以美元计的费用。一局结束后，运行器读取这个文件，写入摘要的 `usage` 部分；报告再按组加总。这个文件不影响运行本身：没有它，用量就是未知；文件损坏时，只有 `usage` 部分作废。[费用限制](#limit-the-actions-or-the-cost)读取的不是它，而是随每个动作报告的累计费用。Claude Code 不写这个文件。

如果用量文件提供了完整的数据，`tide view` 就显示这次测试的输出 token 数和费用。用量字段见[用量字段](reference.md#usage-fields)；运行为排行榜和其他读取者写下的字段，见[结果字段](reference.md#result-fields)。

<a id="streaming-runs"></a>
## 流式运行

流式运行（`--interaction-mode streaming`）使用真实时间时钟，agent 的动作一到就接受。它要求 agent 按接口的[流式规则](connect_an_agent.md#streaming)操作。[通过 MCP 接入的 agent](#connect-an-agent-through-mcp) 可以做流式运行，例如 Claude Code：

```bash
uv run tide run --bench realtime-bench --interaction-mode streaming --agent ../tide/examples/claude_code.yaml --model MODEL
```

流式运行与回合制运行分开报告。排行榜接受哪些运行，见[提交](https://github.com/RealtimeAgents/Realtime-Bench/blob/main/docs/submit.md)。

流式测试的 `run_summary.json`，以及 `report.json` 中每个流式分组，都有一个 `streaming` 部分，内容包括：

- 截取的帧数、推送到接口的 agent 一侧的帧数、丢弃的帧数和原因；另外还有 agent 用 `look` 取走的帧：共多少帧、每秒多少帧，以及每帧交出时已经过去多久
- 收到的动作数、每个动作所引用的帧当时已经过去多久，以及每个动作的结果
- 开始的回复数和放弃的回复数

这一局的轨迹单独记录每一帧和每个动作：同一帧的截取和推送记在它的观察 ID 下。

有差别的字段见[流式字段](reference.md#streaming-fields)。
