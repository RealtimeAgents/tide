<!-- translated from 96da1f12e63b -->
# 参考

本页列出运行和报告类命令的选项，以及运行结果的每个字段。各个命令自己的选项用 `--help` 查看。操作步骤见[运行评测](evaluation.md)。

<a id="run-options"></a>
## 运行选项

| 选项 | 用途 |
| --- | --- |
| `--bench NAME` | [一组任务](evaluation.md#choose-the-tasks)：可以是已安装的基准，例如 `realtime-bench`；也可以是任务文件夹，用路径指定，或者用它在 `temp/` 里的名字指定。写 `realtime-bench@1.5` 时，只有装着这个版本才会运行。 |
| `--task TASK` | 基准中的一个任务，或者一个通配符，例如 `'rt_*'`（默认：全部任务）。不写 `--bench` 时，是[任务的文件夹，或者装有多个任务文件夹的目录](evaluation.md#run-tasks-by-their-folders)；Tide 自带的任务写名字即可：`youtube`、`tea`。需要多个时重复这个选项。`tide serve`、`tide human` 和 `tide check` 接受任务的名字或文件夹。 |
| `--language en` | 用文件夹指定的任务里，用户说什么语言，写两个小写字母（默认：各任务自己的语言）。如果任务[没有这种语言](write_a_task.md#a-second-language)，启动之前就会被拒绝。 |
| `--agent AGENT`、`-a` | 由谁来做：[你自己的 agent](evaluation.md#run-an-agent)，写它的文件夹或里面的 `agent.yaml`；或者一个[成品应用](direct.md)，写名字或文件夹，它有[自己的选项](#options-of-a-product)。`tide list` 列出 Tide 自带的。最多写一次。 |
| `--model MODEL`、`-m` | 让它改用这个模型。单独写这个选项时，[由 Lighten 来用它](direct.md#a-model-by-its-name)。 |
| `--effort high` | 模型的思考强度，只用于接入的 agent，并且它的命令里要有 `{effort}`（默认用它自己的）。 |
| `-c FILE` | [写在文件里的运行](evaluation.md#a-run-in-a-file)：Harbor 的格式，Harbor 没有对应位置的选项写在 `tide:` 下面。命令行优先于文件。作业结果里的 `config.json` 可以用来重新运行那个作业。 |
| `-k N` | 每个任务运行 N 次（默认 1），都用同一个任务种子；见[重复测试](evaluation.md#repeats)。 |
| `--duration-minutes 5` | 每个任务的计分时限，单位是分钟（默认 5）。 |
| `--fps 1` / `--seed 42` | 环境帧率和[任务种子](#task-seed)（这里写的就是默认值；[任务文件夹](evaluation.md#pace-of-task-folders)在回合制下的默认帧率是 10）。 |
| `--model-input-fps 1` | 每秒交给 agent 的帧数，不能超过 `fps`；`tokens_per_frame` 按这些帧计算（默认等于 `fps`）。 |
| `--interaction-mode turn_based` | `turn_based`（默认）：一次一个决策。`streaming`：随时接受动作，使用真实时间时钟，要求 agent 按流式规则操作；结果单独报告（见[流式运行](evaluation.md#streaming-runs)）。 |
| `--clock wall` | `wall`（默认）或 `token`；见[选择时钟](evaluation.md#choose-a-clock)。 |
| `--tokens-per-frame 64` | 仅用于 token 时钟：一帧持续多少个输出 token；也可以写 `unlimited`（token 时钟下的默认值），这时世界在 agent 思考期间暂停。 |
| `--tempo 2` | 每个真实秒里世界过去多少秒，仅用于真实时间时钟（默认不设，世界自己运行）；见[改变世界的速度](evaluation.md#change-the-worlds-speed)。 |
| `--action-delay-s 1` | 每个动作推迟多少世界秒生效，仅用于真实时间时钟（默认不推迟）；见[延迟每个动作](evaluation.md#delay-every-action)。 |
| `--actions-per-turn 5` | 回合制的一次决策最多有几个动作（默认不设，即一个；[任务文件夹是 100 个](evaluation.md#pace-of-task-folders)）；见[一个回合执行多个动作](evaluation.md#several-actions-in-one-turn)。 |
| `--frames-per-look 4` | 回合制的一次 `look` 最多返回几帧，2 到 10：当前帧，加上它之前的环境帧（默认不设，只返回当前帧）；见[每次 `look` 返回多帧](evaluation.md#give-several-frames-per-look)。 |
| `--max-actions 100` / `--max-cost-usd 0.5` | 达到这个动作数，或者 agent 报告的花费达到这个美元数时，结束这一局（默认不限制）；见[限制动作数或费用](evaluation.md#limit-the-actions-or-the-cost)。 |
| `--max-job-cost-usd 20` | 作业中各次测试的费用合计达到这个美元数后，不再启动新的测试；也可以写 `unlimited`（默认没有上限；恢复作业时沿用作业原来的上限）。`tide resume` 也有这个选项；见[限制作业的花费](evaluation.md#cap-the-cost-of-a-job)。 |
| `--ae NAME=VALUE` | 传给 agent 的环境变量，例如它的密钥；结果中不显示变量的值。需要多个时重复这个选项。 |
| `--ek lane=2` | 只在这个[通道](evaluation.md#run-jobs-in-parallel)上运行，不使用其他空闲通道。 |
| `--env mac:HOST`、`-e` | 桌面在哪台计算机上：HOST 这台 Mac 的 [macOS 虚拟机](evaluation.md#on-a-mac)，HOST 是它在 SSH 中的名字；或者 `linux`（默认是本机，用它自己的系统）。[在 Mac 上](direct.md#on-the-mac-itself)，只写 `mac` 就是这台 Mac，`linux` 会被拒绝；在 Linux 上，只写 `mac` 是环境变量 `TIDE_MAC=HOST` 指定的那一台，`windows` 是本机的一台 [Windows 虚拟机](direct.md#on-windows)，用于成品应用。[适用于其他系统的任务](evaluation.md#choose-the-tasks)会被略过。所有运行任务或制作镜像的命令都有这个选项。 |
| `-n N` | 同时运行 N 次测试（默认 1）。 |
| `--job-name NAME` | 作业结果目录的名字（默认是时间）。 |
| `--jobs-dir DIR` | 把作业的目录放在 DIR 里（默认 `jobs`）。 |
| `--print-config` | 只显示最终的 Harbor 配置，不运行。 |
| `--max-retries N`、`-r` | 一次测试不是因为 agent 而中断时，最多重跑几次（默认 1 次） |
| `--agent-timeout-multiplier 2` | 一次测试卡住时，等到平时的几倍时间才终止 |
| `--env-file FILE` | 每行写一个 `NAME=value` 的文件，用来设置环境变量，例如密钥 |
| `--plugin module:Class`、`--pk` | 你自己的 Harbor 插件，以及它的选项，每个写成 `module:Class.NAME=VALUE` |
| `--quiet`、`-q` / `--debug` | 不显示进度 / 在 `job.log` 里记录更多内容 |

表里没有的选项会被拒绝。作业由 [Harbor](https://github.com/harbor-framework/harbor) 执行，它把最终配置记录在作业目录的 `config.json` 里。作业的费用上限不在这个文件里，而在 `job_cost.json` 里，那里还有作业已经花了多少，以及有多少次测试没有启动。

模型是什么、agent 怎样使用它，都写在[卡片](evaluation.md#run-another-agent)里。

## `tide human` 的选项

`tide human` 运行一局，由真人来操作（见[自己动手做任务](evaluation.md#play-a-task-yourself)）。

| 选项 | 含义 |
| --- | --- |
| `--task TASK` | 任务的名字（`tide list` 或它的基准里的名字）或文件夹；必填 |
| `--env mac:HOST` | [在你面前的 Mac 上](direct.md#play-a-task-yourself)运行任务文件夹（默认是本机） |
| `--player NAME` | 操作者的名字，记在这次运行的卡片里，字段是 `settings.player`。在 Mac 上，下面这些选项里只有它和 `--language` 可用 |
| `--bench NAME` | 任务所属的基准，写法与 `tide run` 相同 |
| `--duration-minutes N` | 计分时限，单位是分钟（默认 5） |
| `--seed N` | [任务种子](#task-seed)（默认 42） |
| `--language en` | 任务文件夹里的[句子用什么语言](write_a_task.md#a-second-language)（默认是任务自己的语言） |
| `--tempo N` | 每个真实秒里世界过去多少秒（默认不设，世界自己运行） |

## `tide serve` 的选项

`tide serve` 为每个任务运行一局，并打印这一局的地址和令牌，供你自己启动的 agent 使用（见[接入 agent](connect_an_agent.md#start-from-an-example)）。每一局占用一个单独的通道。

| 选项 | 含义 |
| --- | --- |
| `--task TASK` | 任务的名字、任务文件夹，或者装有多个任务文件夹的目录；必填。要运行多局，请重复这个选项 |
| `--agent AGENT` | 你的 agent，写它的文件夹或 `agent.yaml`；必填。其中的 `command` 不起作用 |
| `--bench NAME` | 任务所属的基准，写法与 `tide run` 相同 |
| `--fps N`、`--duration-minutes N`、`--tempo N` 等 | `tide run` 接受的每个[运行选项](#run-options)，默认值相同 |

<a id="options-of-a-product"></a>
## 成品应用的选项

[成品应用](direct.md)在 Mac 上的虚拟机、Windows 虚拟机或 Linux 沙箱里运行。在[运行选项](#run-options)中，它接受 `--bench`、`--task`、`--language`、`--env`、`--seed`、`-k`、`-n`、`--job-name`、`--jobs-dir`、`--print-config` 和 Harbor 的选项。此外还有：

| 选项 | 含义 |
| --- | --- |
| `--account NAME` | 账号文件里的一个账号（默认是文件中 `default` 指定的那个） |
| `--accounts FILE` | 账号文件（默认是运行 Tide 的目录里的 `accounts.yaml`） |
| `--model MODEL` | 模型，写它在这个账号中的名字（默认是产品为这类账号指定的模型；[自己的服务器](direct.md#a-model-on-your-own-server)没有默认模型）。不写 `--agent` 时，[由 Lighten 来用它](direct.md#a-model-by-its-name) |
| `--simulated-user KIND` | [产品要求确认时](direct.md#when-a-product-asks-first)，由谁代替用户回答：`always-yes`、`model`、[`informed`、`fixed`](write_a_task.md#a-user-who-can-be-asked)，或者写成 `module:Class` 的你自己的类（默认按任务自己的设置） |
| `--image NAME` | 用于 Mac 和 Windows：不用产品自己的镜像，改用另一个（默认是 `tide-` 加产品名）。它必须由同一个产品制作 |
| `--speech` | 仅用于 Mac：[把句子朗读出来](direct.md#say-it-aloud) |
| `--vnc` | 用于 Mac 和 Windows：允许从虚拟机所在的电脑上观看屏幕；地址会打印出来 |
| `--shared-network` | 仅用于 Linux：使用本机的网络，而不是[单独的网络](direct.md#on-linux) |

## `tide setup` 的选项

只写 `tide setup` 不会下载任何东西，只列出这台电脑上 `--env` 可以写什么、各有多大。`--env linux` 制作已安装任务的镜像；以后每次运行都会自动更新它们。写 Mac 或 Windows 时，在相应的电脑上制作所有产品共用的基础镜像；已经有了就不再制作。

| 选项 | 含义 |
| --- | --- |
| `--agent PRODUCT` | 同时制作这个产品的镜像。写产品的文件夹；如果是 Tide 自带的产品，写名字即可 |
| `--env NAME` | 必须写。要装哪种桌面：`linux` 和 [`windows`](direct.md#on-windows) 在本机上，`mac` 是这台 Mac，`mac:HOST` 是另一台 Mac，写它在 SSH 中的名字 |
| `--app FOLDER` | 用于 Mac 和 Windows：除 Tide 自带的应用外，再把这个[应用](direct.md#add-an-application)装进共用的镜像。需要多个时重复这个选项 |
| `--rebuild` | 重新制作产品的镜像。不写时保留已有的镜像：在 Mac 和 Windows 上，命令随即报错结束；在 Linux 上，只有制作镜像所用的内容变了，才会重新制作 |
| `--rebuild-base` | 用于 Mac 和 Windows：重新制作共用的镜像，装入 Tide 自带的应用和 `--app` 指定的应用 |

## `tide view` 的选项

`tide view FOLDER` [在浏览器里](evaluation.md#view-results)显示一个文件夹中的作业（默认是 `jobs`）。

| 选项 | 含义 |
| --- | --- |
| `--port PORT`、`-p PORT` | 一个端口；也可以是一个范围，从中取一个空闲端口（默认 `8080-8089`） |
| `--host ADDRESS` | 监听的地址（默认 `127.0.0.1`）；`0.0.0.0` 允许其他计算机访问。它没有密码，能连上的人都能看到这些作业；这时不能从网页启动或删除作业 |

## `tide resume` 的选项

`tide resume JOB` 补上一个作业里缺少的测试：[没有运行的](evaluation.md#view-results)、被中断的，以及不是因为 agent 而中断的。重跑的结果会取代原来的。JOB 是作业的目录。

| 选项 | 含义 |
| --- | --- |
| `--filter-error-type ERROR`、`-f ERROR` | 在以错误结束的测试中，只重跑这一种，例如 `RuntimeError`。需要多个时重复这个选项（默认是 `CancelledError`，即被中断的测试的错误，以及 `EpisodeBroken` 和 `GuestError`） |
| `--max-job-cost-usd 20` | 为整个作业换一个[费用上限](evaluation.md#cap-the-cost-of-a-job)，或者写 `unlimited`（默认沿用原来的上限） |

## `tide pack`、`tide verify` 和 `tide upload` 的选项

`tide pack JOB` 把一个 agent 的各局测试装进一个[可以提交的包](package.md)。如果同一个 agent 有多次运行，可以写多个作业。`tide verify PACKAGE` 重新加总一个包，PACKAGE 是压缩包或文件夹；只要有内容对不上，命令的退出码就是 1。`tide upload PACKAGE` 把压缩包[提交给我们](package.md#hand-it-in)。

| 选项 | 含义 |
| --- | --- |
| `--output DIR` | `tide pack`：包和它的压缩包写到哪个文件夹（默认 `packages`） |
| `--tasks DIR` | `tide verify`：应当运行过的任务所在的文件夹；每次运行都必须包含其中的全部任务。 |

<a id="environment-variables"></a>
## 环境变量

在 shell 里设置，都可以不设。

| 变量 | 作用 |
| --- | --- |
| `TIDE_MAC` | 在不是 Mac 的电脑上，`--env mac` 指的是哪台 Mac |
| `TIDE_REGISTER`、`TIDE_UPLOAD_URL`、`TIDE_UPLOAD_TOKEN` | [各局的登记记录](package.md#what-is-registered-when-an-episode-ends)和[提交的包](package.md#hand-it-in)发到哪里 |
| `HARBOR_TELEMETRY` | 设为 `1` 时，Harbor 发送它的使用统计 |
| `SANDBOX_GRAPHICS_MODE` | 设为 `gpu` 时，Linux 沙箱用电脑的 NVIDIA 显卡绘图，WebGL 游戏需要它（默认 `cpu`） |
| `SCREEN_RECORDING_ENCODER` | 设为 `gpu` 时，录像也由这块显卡编码（默认 `cpu`） |
| `MESA_D3D12_DEFAULT_ADAPTER_NAME` | 在 WSL2 里用哪块显卡绘图，写名字的一部分（默认 `NVIDIA`） |
| `SANDBOX_IMAGE` | 用另一个 Linux 沙箱镜像，代替 `tide setup` 制作的那个 |
| `TIDE_CHROME_DEB_URL` | 制作沙箱镜像时，从另一个地址下载 Chrome |
| `STREAM_ABANDONED_DRAIN_S` | 一局结束时，对放弃的决策再等多少秒（默认 30） |
| `STREAM_OBSERVATION_FREEZE_N` | 连续多少帧相同，就算画面停住（默认 3） |
| `STREAM_PROVIDER_WATCHDOG_S` | 使用 token 时钟时，agent 多少秒没有回应就结束；0 表示不限（默认 300） |

<a id="task-categories"></a>
## 任务类别

`task.toml` 中的 `category` 有三种取值：`browser_game`（在 Chrome 里玩的游戏）、`realtime`（Chrome 里的网页任务）和 `desktop`（真实桌面上的应用；见[桌面任务](evaluation.md#desktop-tasks)）。agent 可以在[任务单](connect_an_agent.md#the-task-sheet)上读到它。任务文件夹不写类别。如果桌面上只有任务自己的网页，类别就是 `realtime`，写了 `keys` 时是 `browser_game`；其他任务文件夹都是 `desktop`。

<a id="task-seed"></a>
## 任务种子

`--seed 123` 设定任务的随机种子（无符号 32 位整数，默认 42）。它决定任务的内容，不决定时间因素，也不决定服务商的采样；它是运行时哈希的一部分。要合成多个种子的报告，见[多个种子](evaluation.md#several-seeds)。

<a id="result-fields"></a>
## 结果字段

这一节说明一次运行为读取结果的一方写下什么。读取结果的有排行榜、结果网站和其他工具。每一局的目录（`temp/<time>/<name>-<version>-<id>/<task>/`，Harbor 把其中的结果复制到这次测试的 `agent/benchmark/`）里有 `run_summary.json`。`tide report` 把一个作业的各局合成一份报告。

每次测试的 `verifier/evaluation.json` 开头是 `schema_version`，现在是 `1`。它是 Tide 为一次测试保存的所有文件的版本，包括这个文件、`events.jsonl` 和 `usage.jsonl`；没有这个字段，说明文件来自 Tide 第一次发布之前。旧的 Tide 遇到版本更高的文件不会猜测内容，而是说明需要更新的 Tide。

<a id="run-summary"></a>
### 运行摘要

| 字段 | 含义 |
| --- | --- |
| `agent_card` | agent 的[卡片](evaluation.md#run-another-agent)全文，即这次运行所记录的内容 |
| `agent_id` | `sha256:` 加整张卡片的哈希：只有卡片的每个字段都相同，两次运行的这个值才相同 |
| `agent_name` | 卡片上的名字和版本，以及主模型和它的推理强度。主模型是 `role: main` 的那个；没有时取第一个 |
| `task_id`、`public_category` | 任务，以及它在基准里的类别 |
| `bench`、`bench_version`、`bench_hash`、`harness_version`、`harness_hash` | 这次运行使用的基准（与 `--bench` 的写法相同）和 Tide 发行版；以 `+dev` 结尾的版本不是发行版。任务文件夹没有基准，前三个字段是 `null` |
| `options` | 全部[运行选项](#run-options)，每个都用它的名字，`-` 换成 `_`，没有启用的是 `null`。比较两次运行时以它为准 |
| `clock_mode`、`tokens_per_frame`、`fps`、`model_input_fps`、`interaction_mode`、`max_minutes`、`seed` | 同样的选项，逐个列出，其中时钟和时限用了别的名字；使用真实时间时钟时，以及取值为 `unlimited` 时，`tokens_per_frame` 是 `null` |
| `language`、`tempo`、`action_delay_s`、`actions_per_turn`、`frames_per_look`、`max_actions`、`max_cost_usd` | 同上，但只有设置了该选项的运行才有。设置了 [`tempo`](evaluation.md#change-the-worlds-speed) 时，运行中的帧、动作和结束时间按世界秒计；`active_wall_time_s`、`total_run_time_s`、模型延迟和所有 `*_unix_s` 仍按真实时间计。[每次 `look` 返回多帧](evaluation.md#give-several-frames-per-look)时，较早的帧是 `frames/frame_N_earlier_K.jpeg`，与这次决策自己的 `frame_N.jpeg` 放在一起 |
| `pacer` | 世界怎样保持 `tempo`，只有设置了 `tempo` 的运行才有。`measured_tempo`：世界走过的秒数除以所用的真实秒数；`lag_s`：世界落后多少；`steps` 和 `step_cost_s`：世界推进了几步，每步用了多少真实秒。桌面应用不是一步步推进的，所以用 `app` 代替后三项，内容与下面的 `app_clock` 相同 |
| `app_clock` | [桌面应用](evaluation.md#desktop-tasks-on-the-other-clocks)与自己的时钟保持得怎样，只有在 token 时钟和暂停时钟下运行时才有。`world_s`：到最后一次检查为止，应用的时钟走过的秒数；`app_s`：这段时间里，应用按自己的计数走了多远；`app_s_per_world_s`：两者之比；`apart_s`：各次检查（`checks`）时两者相差多少；`real_timers`：应用的哪些进程设置过操作系统的定时器，[这些定时器按真实时间触发](evaluation.md#desktop-tasks-on-the-other-clocks) |
| `action_lists` | agent 提交的动作列表，只有提交过列表的运行才有：`decisions`、`actions`、`actions_per_list` 和 `by_status`；`by_status` 说明以各种状态结束的动作各有多少 |
| `user_messages` | 用户在任务中途说的话，只有[用户会说话的任务](evaluation.md#tasks-whose-user-speaks)才有：每条消息的 `text`、说出和首次收到的时间（`said_at_s`、`received_at_s`，按世界秒计），以及带来这条消息的那一帧属于哪次决策（`decision`）。没有发生的项是 `null`；流式运行中 `decision` 总是 `null` |
| `played_by` | 值为 `human`，只有[真人操作的运行](evaluation.md#play-a-task-yourself)才有。这时 `agent_name` 是 `human 1`，`agent_card.settings.player` 是操作者填写的名字 |
| `human_input` | 真人做了什么，只有真人操作的运行才有。`actions`：按下按键、按下鼠标按键和转动滚轮的次数（`key_down`、`mouse_down`、`scroll`）；`refused`：被任务规则拦下的操作，不计入前者；`first_action_at_s`：第一个操作的时间，按世界秒计；`artifact`：记录全部操作的文件，每行一个，包含 `at_s`、`type`、`parameters`，被拦下的还有 `refused` 和原因 |
| `run_status`、`invalid_run` | `scored`；或者 `invalid`，并附上使这次运行作废的故障 |
| `solved`、`outcome`、`error_reason` | 任务是否完成，以及 `pass`、`fail`、`error`，或者已安装基准的任务才有的 `timeout`（见[查看结果](evaluation.md#view-results)） |
| `stop_reason` | 这一局怎样停止：任务自己给出的原因、`time_limit`（在 token 时钟和暂停时钟下是 `tick_limit`）、`action_limit`、`cost_limit` 或 `invalid_run` |
| `decisions`、`actions_executed`、`actions_failed` | agent 作了多少次决策，有多少动作已执行，有多少失败 |
| `world_time_s`、`total_run_time_s` | 这一局结束时的世界时间，以及这次运行用了多少真实秒，包括准备环境的时间 |
| `verification` | 任务对冻结后的最终状态的判分。游戏的判分里有 `score_best` 和 `target`；任何任务都可能有 [`progress`](evaluation.md#progress)，以及 [`decisions` 和 `checkpoints`](#decisions-and-checkpoints)。任务文件夹的判分里有 `reward`，即完成的句子所占的比例，以及[每句话的结果](direct.md#what-a-trial-keeps) |
| `applied_seed` | 任务报告自己使用的种子；如果任务不接受种子，它是 `null`，或者与 `seed` 不同 |
| `usage` | agent 的用量文件，在这一局结束后读取（见[用量字段](#usage-fields)） |
| `streaming` | 只有流式运行才有（见[流式字段](#streaming-fields)） |

### 报告

`tide report JOB` 显示一个作业的结果，最后是它的[成绩](evaluation.md#the-scores)；`--output FILE` 把报告写入文件。写多个作业时，合成一份报告：[多个种子的报告](#report-over-seeds)或[多种速度的报告](#report-over-tempos)；如果是任务文件夹的作业，就是[多个产品的报告](#report-over-products)。

| 字段 | 含义 |
| --- | --- |
| `schema` | `tide-report-v1` |
| `evaluation` | `self_reported`；维护者的正式报告是 `maintainer_private` |
| `bench`、`bench_version`、`bench_hash`、`harness_version`、`harness_hash` | 与运行摘要相同；作业的每次测试都一样 |
| `options` | 每次测试的运行选项，与运行摘要相同：一个作业里，同一选项不会有两种取值 |
| `fps`、`model_input_fps`、`interaction_mode`、`duration_minutes`、`clock`、`tokens_per_frame`、`seed` | 同样的选项，逐个列出；`tokens_per_frame` 只在使用 token 时钟时才有 |
| `tempo`、`action_delay_s`、`actions_per_turn`、`frames_per_look`、`max_actions`、`max_cost_usd` | 同上，但只有设置了该选项的作业才有。`tempo` 为 1 不等于原生的真实时间时钟，后者没有 `tempo` |
| `agent_id`、`agent_name`、`agent_card` | 每次测试所记录的 agent；一个作业只有一个 agent |
| `mode` | 总是 `default` |
| `integration_hash`、`system_configuration_sha256` | agent 的哈希和它的卡片的哈希；一次提交中的所有运行，这两个值必须相同 |
| `runtime_config_hashes` | 各局运行时设置的哈希 |
| `complete`、`expected`、`scored` | 是否基准的每个任务都有一次计入的测试；一共有多少个任务；其中多少个有计入的测试 |
| `not_counted` | 有多少次测试不计入，按[原因](evaluation.md#view-results)分列：`invalid`、`interrupted`、`not_finished`、`missing` |
| `broke` | 只用于成品应用和 `tide human`，有这种情况时才有：[不是因为产品或真人而中断](direct.md#what-counts-against-the-product)的测试，按 0 分计，每次写明名字和原因 |
| `job_cost_cap` | 作业的[费用上限](evaluation.md#cap-the-cost-of-a-job)使一些测试没有启动时，说明它们为什么缺失：`max_job_cost_usd`、`spent_usd` 和 `trials_not_started`；只有这种情况才有这个字段 |
| `outcomes`、`success_rate` | 计入的测试中，每种结果各有多少；以及 Pass@1，即通过数除以全部任务数，只有作业完整时才有值 |
| `progress` | [agent 走了多远](evaluation.md#progress)：`of_tasks` 是任务总数，`tasks` 是其中有进度的任务数，`mean` 是后者的平均进度；只有作业完整时 `mean` 才有值 |
| `categories` | 同样的内容，按类别分列 |
| `usage` | 每次测试的用量合计，不论测试是否计入（见[用量字段](#usage-fields)） |
| `graded_decisions` | 各种决策判断的合计，只有任务给出判断时才有（见[决策与检查点](#decisions-and-checkpoints)） |
| `diagnostics` | 每次不计入的测试一行，写明它的名字和原因；维护者的报告里没有 |
| `tasks` | 每个任务的 `task_id`；[任务文件夹写明的](write_a_task.md#who-made-it) `task_name`、`task_version` 和 `task_authors`，没有写明的是 `null`；以及它的 `trial`（测试目录的名字）、`status`（`scored`、`error`，或者 `not_counted` 中的一种状态）、`solved` 和 `outcome`（测试不计入时，两者都是 `null`）、`ended`（[怎样结束的](evaluation.md#how-a-trial-ended)；不知道或测试不计入时是 `null`）、`error_reason` 和 `progress`；没有进度时，`progress_missing` 说明原因；以及 `machine`，[机器的状况](evaluation.md#a-computer-that-is-too-busy)，Tide 看到了才有。维护者的报告里没有 |

任务文件夹的作业来自[成品应用](direct.md)或[接入的 agent](evaluation.md#run-tasks-by-their-folders)，它的报告使用格式 `tide-folders-report-v1`。产品或 agent 写在 `agent_name` 和 `agent_card` 里。报告里还有 `input`（真人操作时是 `played_by`）、指定的 `language`（`null` 表示各任务自己的语言），以及上表中从 `complete` 到 `progress` 的字段、`diagnostics` 和 `tasks`。其中的任务就是命令里写的那些任务，`progress` 就是它们的[得分](direct.md#the-score)。`tide run` 的报告另外还有 `options`、`harness_version`、`harness_hash` 和 `usage`；这里的 `options` 不含 `duration_minutes`，因为时限由各个任务决定。

如果作业把每个任务运行了 N > 1 次（见[重复测试](evaluation.md#repeats)），那么报告中的 `complete`、`expected`、`scored`、`outcomes`、`passed`、`success_rate`、`usage` 和 `graded_decisions` 的 `tasks` 都按测试次数计算；`usage` 里名为 `..._tasks` 的字段也是如此。此外还有这些不同：

| 字段 | 含义 |
| --- | --- |
| `trials_per_task` | N，取自作业的配置；只有这种报告才有 |
| `task_count` | 基准有多少个任务；在 `categories` 的每一项里，是这个类别有多少个任务 |
| `solved_every_trial_rate` | Pass^N，即 N 次测试全部完成的任务所占的比例，基准和每个类别各有一个；只要有测试缺失或不计入，就是 `null` |
| `success_rate_spread`、`spread_method` | `success_rate` 在任务间的标准误，基准和每个类别各有一个，以及计算方法的文字说明；只有一个任务时，或者有测试缺失或不计入时，是 `null` |
| `tasks` | 每个任务的名字、版本和作者，同上；它的 `solved_trials`、`solve_rate` 和 `solved_every_trial`（有测试缺失或不计入时，后两者是 `null`）；它的 `progress`，即有进度的各次测试的平均值；以及它的 `trials`，列出每次测试的目录名（`trial`；缺失的测试是 `null`）、`status`、`solved`、`outcome`、`ended`、`error_reason` 和 `progress` |

<a id="report-over-seeds"></a>
### 多个种子的报告

几个作业只有任务种子不同时的报告（见[多个种子](evaluation.md#several-seeds)）：

| 字段 | 含义 |
| --- | --- |
| `schema` | `tide-seeds-report-v1` |
| `over` | `seed`，即各作业之间不同的那项设置 |
| `seeds`、`trials_per_task` | 各作业的种子，从小到大排列；以及它们的 `-k` |
| `jobs` | 每个作业的目录名（`job`）和它的整份报告，顺序与 `seeds` 相同 |
| `success_rates`、`success_rate` | 每个种子的 Pass@1，以及它们的平均值，基准和 `categories` 的每一项各有一组；有测试缺失或不计入时是 `null` |
| `seed_spread`、`repeat_spread`、`spread_method` | 两种离散程度，基准、每个类别和每个任务各有一组，以及计算方法的文字说明；每个任务只测一次时，`repeat_spread` 是 `null` |
| `progress` | 与单个作业的报告相同；一个任务的进度是有进度的各个种子的平均值 |
| `tasks` | 每个任务在每个种子下的 `solved_trials` 和 `solve_rates`、它的 `solve_rate`，以及 `takes_seed`：计分的各次测试是否都报告使用了作业的种子；没有计分的测试时是 `null` |

<a id="report-over-tempos"></a>
### 多种速度的报告

几个作业只有世界速度不同时的报告（见[多种速度](evaluation.md#several-tempos)）。`trials_per_task` 和 `jobs` 与多个种子的报告相同，其他字段是：

| 字段 | 含义 |
| --- | --- |
| `schema`、`over` | `tide-tempos-report-v1`；`tempo` |
| `tempos` | 各作业的速度，从小到大排列 |
| `success_rates`、`measured_tasks` | 每种速度下的 Pass@1，以及它们基于多少个任务，基准和 `categories` 的每一项各有一组。只计算这样的任务：在每种速度下，每次测试都测到了 agent 的表现。有测试缺失或不计入时，Pass@1 是 `null` |
| `tasks` | 每个任务在每种速度下的 `measured_trials`（有效测量次数）和其中的 `solved_trials`、相应的 `solve_rates`、它的 `sustained_tempo`，以及 `undecided_tempo`。可持续速度停在 `undecided_tempo` 之前，因为在这个速度下，有的测试没有测到 agent 的表现，但也没有一次失败。如果这两个字段都是 `null`，说明在最低的速度下就没有做到每次都完成 |

<a id="report-over-products"></a>
### 多个产品的报告

几个作业运行相同的任务文件夹时的报告。这些作业可以来自成品应用、接入的 agent，或者真人在 Mac 上的操作（见[比较产品](direct.md#compare-products)）：

| 字段 | 含义 |
| --- | --- |
| `schema` | `tide-products-report-v1` |
| `complete` | 各作业的每次测试是否都计入。各项比例只计算计入的测试 |
| `products` | 每个产品一行：取自卡片的 `name`、`version`、`model`、`settings` 和 `agent_id`；它的 `input`，在 Linux 或 Windows 上运行的还有 `system`。如果是 `tide run` 的 agent，则是运行的 `options`；机器不是 Linux 沙箱时，还有 `machine`（`mac`）。如果是真人，则是 `played_by`。另外还有指定的 `language`（`null` 表示各任务自己的语言），以及合并在这一行里的 `jobs`。排列顺序是：先是以文字接收句子的产品，然后是听朗读的产品，再是 `tide run` 的 agent，最后是真人；每一组里，使用任务自己语言的排在前面 |
| | `expected`、`scored` 和 `progress`，与单个作业的报告相同；如果产品缺少某个任务，`progress.mean` 是 `null`。`solved_every_trial`：有多少个任务每次测试都完成 |
| | `used`：平均每次测试的 `input_tokens`、`output_tokens` 和 `cost_usd`；某一项只有在所有测试中都已知时才有 |
| `tasks` | 每个任务有若干列表，列表中每个产品一项，顺序与 `products` 相同。`progress`：完成的句子所占比例的平均值；`trials`：每次测试的这个比例；`ended`：[每种结束方式](evaluation.md#how-a-trial-ended)各有多少，不含任务自己的说明，例如 `{"time limit": 2, "task over": 1}`；`clicks` 和 `keys`：按下鼠标按键和键盘按键的次数，取中位数；`first_action_s`：从句子说出到第一次这样的操作隔了多少秒，取所有测试中所有句子的中位数。对 `tide run` 的 agent，后三项都是 `null`。另外还有 `steps` |
| 任务的 `steps` | 每句话（`id`、`text`），或者句子的每个目标，有同样的列表。`trials`：有多少次测试需要做到它；`done`：其中多少次做到了；`took_s`：做到它用了多少秒，取中位数 |
| `jobs` | 每个作业的目录名（`job`）和它的整份报告，报告里列出了不计入的测试 |

如果一个作业里，某个产品没有一次测试进行到第一句话，那么这个作业单独占一行，并且没有版本，因为没有任何记录写下它的版本。

<a id="decisions-and-checkpoints"></a>
### 决策与检查点

任务的判分可以评判那些要求作出反应的时刻，也可以记录各个步骤的时间（[含义见这里](evaluation.md#decisions-and-checkpoints)）。时间按世界秒计。如果任务没有给出这些内容，下面的字段都不会出现。

| 位置 | 字段 | 含义 |
| --- | --- | --- |
| 运行摘要的 `verification`、`evaluation.json` | `decisions` | 任务给出的内容：`id`、`opens_at_s`、`closes_at_s`、`acted_at_s`（没有动作时是 `null`）和 `grade`（`correct`、`wrong`、`late` 或 `missed`） |
| | `checkpoints` | 任务给出的内容，按任务的顺序：`id` 和 `reached_at_s`（没有到达时是 `null`） |
| 运行根目录的 `report.json` 中，任务的那一行 | `graded_decisions` | `grades`：每种判断各有多少；`reaction_s`：对每个有动作的决策，是 `acted_at_s` − `opens_at_s`。同一行的 `decisions` 是 agent 作出的决策数 |
| | `checkpoints` | `reached`、`total` 和 `reached_at_s`；最后一项是到达各个检查点的时间 |
| `report.json` 中的分组，以及作业的报告 | `graded_decisions` | `tasks`：有多少个计分的任务评判了决策；`grades`：它们的判断合计 |
| 单次测试的 `verifier/evaluation.json` | `timed_results` | `tide view` 显示的那几行 |

<a id="usage-fields"></a>
## 用量字段

Tide 能看到的，是 agent 随每个结果报告的输出 token 数，也就是这次决策的所有模型请求的合计，包括推理的 token。回合制测试的 `run_summary.json` 保存两个合计：

| 合计 | 字段 | 统计范围 |
| --- | --- | --- |
| 已结算的结果 | `token_usage`、`token_accounting` | 这一局结算过的每个结果，以及 Tide 在收到结果之前就放弃的每次决策。放弃的原因是到了时限，或者到了单次决策的时限。后一类没有 token 数，所以合计会不完整。 |
| 所有结果 | `spend_accounting` | 同上，但对已放弃的决策，如果 agent 后来仍交回了结果，就计入这个迟交的结果。 |

如果放弃决策是因为任务已经结束，或者因为运行已经作废，那么它不在已结算的合计里。`spend_accounting` 只有在 agent 仍交回了结果时才计入它。无论哪种情况，agent 都可能已经为它花费了 token。如果 agent 为这次决策写了一行用量，就能在它的用量文件（见下文）里查到。

`spend_accounting` 包含：

| 字段 | 含义 |
| --- | --- |
| `responses` | 计入的结果数；其中 `given_up_responses` 个是迟交的结果 |
| `tokens` | agent 报告的输出 token 数，包含 `total`、`known_total` 和 `complete` |

<a id="the-agents-usage-file"></a>
### agent 的用量文件

agent 如果想让 token 数和费用出现在结果里，就写 `agent/usage.jsonl`：每次调用模型写一行。字段与[测试里记录的调用](package.md#usagejsonl)相同，不论是谁统计的：

```json
{"action_id": "a7", "at": "2026-12-29T13:00:02Z", "model": "openai/gpt-6.1-terra", "input_tokens": 7908, "output_tokens": 42, "cost_usd": 0.0031}
```

| 字段 | 含义 |
| --- | --- |
| `action_id` | 这次调用产生的动作的 ID，与 agent 提交时的相同。几次调用可以产生同一个动作，也可以不产生动作 |
| `at` | 调用开始的时间，ISO 8601 格式，带时区 |
| `model`、`model_answered`、`effort` | 要求的模型；答复的模型自称的名字；思考强度。不写 `model` 时，就是卡片里的主模型 |
| `input_tokens`、`cached_input_tokens`、`output_tokens` | 输入 token 数，包括缓存的；其中缓存的；输出 token 数，包括推理的 |
| `cost_usd` | 服务商给出的费用，以美元计。如果一行只有这一项，它就是所有调用的总费用 |
| `status` | 服务商拒绝这次调用时的 HTTP 状态码 |

不知道的就不写，或者写 `null`，不要写 0。中途断掉的调用写成没有 `output_tokens` 的一行，这样合计就会标明不完整。如果某一行有其他名字的字段，或者值的类型不对，整个文件就作废。如果最后一行没有写完，例如 agent 在写入时被停止，就略去这一行。

Tide 读取这个文件，写入 `run_summary.json` 的 `usage`：

| 字段 | 含义 |
| --- | --- |
| `status` | `reported`、`not_reported`（没有文件）或 `invalid`；作废时附上 `reason` |
| `rows`、`truncated_last_line` | 读取了多少行，以及是否略去了没有写完的最后一行 |
| `decisions_without_row` | 这一局结算过、但文件里没有对应行的决策；agent 报告为 0 个 token 的除外 |
| `output_tokens`、`input_tokens`、`cost_usd` | 每项都有 `total`、`known_total`、`rows_with_count` 和 `complete`。只有每次决策都有对应的行，每一行都有 `output_tokens`，并且每一行都有这个数，`total` 才有值。费用按十进制小数相加。 |
| `output_tokens_mismatches` | 文件中的输出 token 数与 agent 随动作报告的数不一致的决策。这里只是列出它们，运行照常计分。 |

`tide report` 的作业报告里，`usage` 是所有测试的 `usage` 部分的合计；运行根目录的 `report.json` 里，每个分组的 `usage` 是组内计分测试的合计。字段有 `reported_tasks`、`known_output_tokens`、`known_input_tokens`、`known_cost_usd`、`mean_cost_usd`（对费用完整的 `cost_tasks` 个任务求平均）、`cost_incomplete_tasks` 和 `output_tokens_mismatch_tasks`。作业报告也包括出错的和被中断的测试：中途停止的测试按用量文件里已有的内容计入，并算作不完整。

只有用量文件提供了完整的数据，`tide view` 才显示一次测试的输出 token 数和费用。它从不显示输入 token 数：agent 不一定说明其中有多少是缓存的，如果显示，它们会被当成没有缓存的 token。

<a id="streaming-fields"></a>
## 流式字段

流式运行的一局没有回合，所以有些字段没有意义：

| 字段 | 在流式运行中的值 |
| --- | --- |
| `decisions`、`avg_delta_ticks`、`dropped_intermediate_frames`、`avg_frame_age_at_action_s`、`max_frame_age_at_action_s`、`token_usage`，以及根据决策生命周期算出的指标；流式运行不写决策生命周期 | 0 或空 |

请改看 `streaming` 部分。只有当流式运行的 `streaming` 部分与从这一局轨迹算出的一致时，报告才为它计分。
