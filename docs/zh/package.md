<!-- translated from 1585e0fca406 -->
# 提交 agent 的结果

`tide pack` 把一个 agent 的各局测试装进一个包：里面有得分，也有重新查看和重新运行所需的一切。`tide verify` 根据包里的各局重新计算一遍得分。[成品应用](direct.md)和[你自己的 agent](connect_an_agent.md) 用法相同，适用于所有[以文件夹给出的任务](write_a_task.md)，以及已安装的 benchmark 里的任务（`--bench realtime-bench`）。`tide upload` 把包提交给我们。

```bash
uv run tide run --env mac:my-mac --agent benson --task examples/tasks/tea -k 3   # 每个任务跑三次
uv run tide pack jobs/2026-12-29__10-00-00
uv run tide verify packages/benson-1.2.4-20261229-143052-a41c09e7.tar.gz --tasks examples/tasks
```

每一局都是独立的一份：它自己写明是哪个 agent、哪个版本、用什么模型、在什么环境上跑的。所以单独一局也能打成一个包（`tide pack jobs/JOB/TRIAL`）；从别的包里拿来的一局，也能认出来。

任务跑了几次，包里就有几次运行：一个作业加 `-k 3`，或者三个作业（`tide pack JOB JOB JOB`），都是三次。一个包里的各局必须来自同一个 agent、同一个版本、同一种配置，否则 `tide pack` 会拒绝。各个任务用自己的语言运行时，可以装进同一个包；`--language zh` 的作业和 `--language en` 的作业不行。它不比较 Tide 的版本、同时运行几局，以及各局是否共用网络，这些写在 `setup` 里。

包名里的时间是第一局开始的时间，按这台电脑的时钟；最后一段是包的 `id`，由各局的 `id` 算出。换了别的局，就是另一个包；同样的几局重新打包，得到的还是同一个包。

```
benson-1.2.4-20261229-143052-a41c09e7/
  README.md            得分，写给人看
  summary.json         由各局汇总：测的是什么、在什么环境上测的，以及得分
  adapter/             Tide 用来运行它的文件：产品的文件夹，或者你的 agent 的 agent.yaml
  runs/1/TASK/         一局：任务 TASK 的第一次运行
    episode.json       谁跑的、在什么环境上跑的，以及结果
    events.jsonl       发生了什么
    usage.jsonl        模型调用，有数据时才有这个文件
    recording.mp4      屏幕录像
    trajectory.json    每一步做了什么，采用 Harbor 的轨迹格式；images/ 里是其中的图片
    agent_output/      agent 自己留下的文件，原样保存
```

**未知的数据不写。** 它不会写成 `null` 或 0：包里没有 `usage`，说明没有人统计过这个 agent 的 token，并不表示它没有用 token。

**包里没有你的代码。** 你自己的 agent 只放一个 `agent.yaml`，里面有启动它的命令。请在 `source` 里写明代码在哪里，例如 `https://github.com/me/my-agent@4f2c1e0`，方便别人重新运行。`agent_output/` 里是它打印的内容 `agent.log`；它为自己写的文件留在你的计算机上。

<a id="before-you-hand-it-in"></a>
## 提交之前

请先检查整个文件夹。里面有每一局的屏幕录像，以及 agent 写下的所有内容。

- 如果某个文件里有疑似密钥或登录凭证的内容，`tide pack` 会停下，并指出是哪个文件，但不会显示密钥本身。[账号文件](direct.md)里的密钥，在每一局运行时就已经从所有内容中去掉。
- 你的主目录路径在包里写作 `~`。
- 包里不含你的联系方式。

<a id="hand-it-in"></a>
## 提交

```bash
uv run tide upload packages/PACKAGE.tar.gz
```

在你输入这条命令之前，没有任何内容离开你的电脑。`tide upload` 收的是压缩包，不是作业，这样我们收到的就是你检查过的那一份。它会先查出我们不能收的问题，一次全部列出来：

- **这套 benchmark 的每个任务都运行过三次**，agent、版本和模型相同，任务与公开发布的一致。哪些任务还差几次，它会写明。补跑以后，把所有作业装进同一个包：`tide pack JOB JOB`。运行的是哪套 benchmark，结果里已经写着，`--bench realtime-bench` 和 `--bench path/to/Realtime-Bench/tasks` 都一样。
- **agent 写明了模型**和版本。
- **包的内容前后一致**，标准与 `tide verify` 相同。

出了故障的局会列出来，按没有通过计算；`tide resume JOB` 可以重跑这些局。请把跑过的结果全部交上来：成绩不好不是重跑的理由。

压缩包传完后，会打开一个网页，请你说明自己是谁：姓名、邮箱、X 或领英（方便我们提到你），以及备注；单位可以不填。填完才算提交。我们会看录像，然后写信给你。上传中断时，再输入一次同样的命令，就会从断开的地方继续。

服务器的地址写在 [GitHub 上的一个文件](https://raw.githubusercontent.com/RealtimeAgents/tide/main/config.json)里，`TIDE_UPLOAD_URL` 可以换成另一个；服务器要求令牌时，用 `TIDE_UPLOAD_TOKEN` 给出。

<a id="episodejson"></a>
## `episode.json`

| 字段 | 含义 |
| --- | --- |
| `schema_version` | 这个文件夹中各文件的格式版本，现在是 `0.1.0`。新增内容，不论是字段还是一种 `kind`，都只改变最后一个数字：遇到不认识的，请跳过。前两个数字不同，就是另一种格式，`tide verify` 会拒绝 |
| `id` | 这一局自己的编号，开始时生成。任何两局都不相同 |
| `agent` | 谁跑的：它的 `name`、`version` 和 `source`；设定的模型 `models`，各带 `effort`；以及它的 `settings` |
| `setup` | `tide` 的版本，以及不同时会使两个得分难以比较的各项：`sentences`（句子怎样传给产品：`text` 或 `speech`）、`language`（用 `--language` 指定时才有）、`bench`（运行的是哪套 benchmark 和它的版本，例如 `realtime-bench@1.5`；成品应用在完整的桌面上运行同样的任务，叫 `realtime-bench-desktop@1.5`；任务[没有写明](write_a_task.md#a-folder-of-tasks-as-a-bench)属于哪套时，没有这一项）、`bench_tasks`（这套 benchmark 的全部任务）、`system`、`computer`、`user`（除了任务写明的以外，你对[由谁确认](direct.md#when-a-product-asks-first)做了哪些设置）、`connection`、`rules`、`episodes_at_once`（同时运行多少局）和 `shared_network` |
| `task` | 任务的 `id`；用户说的语言 `language`；生成任务所用的 `seed`，有种子时才有；以及 `fingerprint`，即任务全部内容的指纹，用来判断两个结果是否来自同一个任务 |
| `started_at`、`duration_s` | 从第一句话到结束 |
| `actions`、`time_per_step_s` | agent 做了多少个动作（按[排行榜的规则](evaluation.md#the-scores)计数），以及相邻两个动作平均隔多久。一个动作也没看到时就没有这两项：直接操作 Chrome 内部的产品不经过系统的鼠标和键盘，数不到 |
| `passed` | 是否完成了每句话，并且没有犯错 |
| `progress` | 完成的句子和目标所占的比例，0 到 1 |
| `scored_by_task` | 只在任务用自己的方法计算 `progress` 时才有，值为 `true` |
| `steps` | 用户说了什么，每句话的结果如何（见下文） |
| `faults` | agent 做了哪些不该做的事，例如关掉一个窗口 |
| `details` | 任务提供的其他信息，措辞由任务决定 |
| `problems` | 途中出了什么问题，例如产品的某个脚本失败 |
| `computer_load` | 运行期间计算机的状况：处理器数 `processors`；所有处理器都被占满的秒数 `full_s`；空闲内存最少时还剩多少 `least_memory_gb`；最长一次停住不动的时间 `longest_stop_s`。计算机繁忙会使 agent 变慢，也会使一些任务变慢 |
| `machine_load` | 在虚拟机里运行时，虚拟机自己的同样几项。虚拟机所在的 Mac 没有 `longest_stop_s` |
| `error` | 这一局为什么中断，而且不是 agent 造成的。中断的一局算没有通过，也没有 `steps`：请看看是否应该重跑 |
| `agent_failed` | agent 自己怎么失败的，例如 `agent_exited`（自己退出了）。这一局算没有通过，进度是 0，和 `tide report` 一样；`tide resume` 不会重跑它 |

`connection` 表示 agent 怎样操作：`none` 是成品应用，它住在机器里，自己看屏幕、自己点击；`http` 或 `mcp` 是连接到 Tide 的 agent。后一种还有 `rules`，即运行时用的[选项](reference.md)，例如 `interaction_mode`，以及名片里的 `observation`。如果时间限制由运行的人选择，例如用 `--bench realtime-bench` 时，它也在其中。

已安装的 benchmark 里的任务只有一步，叫 `task`，内容就是交给 agent 的要求。它的评分不说明什么时候完成；评分里的其他内容在 `details` 里。

每一步有 `id` 和 `text`，另外还有：

| 字段 | 含义 |
| --- | --- |
| `result` | `done`：完成；`partly`：达到了部分目标；`missed`：没有按时完成，不论什么原因；`not_counted`：不计入得分，因为用户没有等它完成就说了下一句，或者这句话已经不需要。产品和真人使用同样的取值 |
| `ended` | 说了但没有完成的话，因为什么结束：`time_limit`，时间用完；`task_over`，已经不可能完成；`agent_finished`，产品的脚本已经返回，只出现在要等这个信号的任务里；`error`，产品或它的脚本在这句话上出了故障；真人操作时还有 `given_up`，表示放弃。由较早版本的 Tide 运行的没有这个字段，因为当时没有记录 |
| `why` | 用文字说明同一件事，或者还观察到什么，例如 `its time was up`、`The water boiled`、`run.sh ended with 1`、`its time was up before the agent took it`、`the agent had finished` 或 `it was not said any more`。它只说明发生了什么，不说明是谁的责任，因为适配器和产品都可能出错。完成了的话没有这个字段 |
| `said_at_s`、`said_until_s` | 这句话什么时候说出，按这一局的秒数计；第二个字段只在朗读句子时才有 |
| `handed_over_at_s` | agent 什么时候收到这句话 |
| `first_action_s` | 这句话说出之后，过了多久才有第一次点击、按键或滚轮操作。不靠这些方式操作的产品没有这个字段，例如通过应用的无障碍接口操作的产品 |
| `done_at_s`、`took_s` | 什么时候完成，用了多久。真人可以在超时之后才完成，这时 `result` 是 `missed`，但也有这两个字段 |
| `ended_at_s` | 这句话什么时候结束，不论是否完成。如果要求完成的状态保持一段时间，就是保持够了的时候 |
| `cut_off_at_s` | 下一句话什么时候取代了它 |
| `off_clock_s` | 有多少时间不计入，例如广告的时间 |
| `best`、`goals` | 用于带目标的句子：达到的最大数值，以及每个目标何时达到 |
| `confirmations` | 说下一句之前，产品让[用户确认](direct.md#when-a-product-asks-first)了什么：问题 `question`、回答 `answer`，以及提问的时间 `asked_at_s` 和回答的时间 `answered_at_s` |

<a id="eventsjsonl"></a>
## `events.jsonl`

记录发生了什么，每个事件一行，按时间排列。结果只写在 `episode.json` 里。每行都有 `at_s`（这一局开始后的秒数）和 `kind`：

| `kind` | 事件 | 其他字段 |
| --- | --- | --- |
| `said` | 用户说了一句话 | `id`、`text`；朗读时还有 `until_s` |
| `input` | 按下了鼠标按键或键盘按键，或者转动了滚轮。对于听用户说话的产品，Tide 替用户按住的说话键不算。对于连接到 Tide 的 agent，它的每个操作算一次，例如一次双击或输入一段文字 | `type`：`click`、`key` 或 `wheel` |
| `state` | 任务从屏幕上的程序读到的内容，与上次不同时才记录 | `state`，措辞由任务决定 |
| `finished` | agent 结束了工作，或者真人按下了表示做完的按钮；只在任务要等这个信号时才有 | 句子的 `id`；`said`，表示怎样结束：`done` 或 `fail`，只在它自己说了时才有。对于产品，只知道它的脚本返回了 |
| `asked` | Tide 得知产品停了下来，要用户确认一件事。产品提问的时间见 `confirmations` | `text`，产品的原话 |
| `answered` | 用户回答了这个问题 | `text`，以及 `answer`：`yes` 或 `no` |
| `problem` | 产品或它的脚本出了故障 | 句子的 `id`、`text` |

遇到不认识的 `kind`，请跳过：以后的 Tide 可能会写入更多种类。

<a id="usagejsonl"></a>
## `usage.jsonl`

每次模型调用一行：

```json
{"at_s": 2.31, "model": "openai/gpt-6.1-terra", "effort": "none", "input_tokens": 7908, "cached_input_tokens": 0, "output_tokens": 42, "cost_usd": 0.0031}
```

`at_s` 是这次调用开始的时间，与 `events.jsonl` 用同一个时钟：在第一句话之前就是负数；没有人记下来，就没有这个字段。`model` 是产品要求的模型；如果答复的模型自称另一个名字，那个名字写在 `model_answered` 里。`input_tokens` 包含缓存的 token，`output_tokens` 包含推理的 token。`cost_usd` 是服务商给出的费用，OpenRouter 会给出；ChatGPT 套餐没有这一项，自己服务器上的模型也没有。`status` 是模型服务拒绝这次调用时的 HTTP 状态码，例如 key 无效时的 401、额度用完时的 429；只有经过 Tide 转发的调用才有。如果一行只有 `cost_usd`，它就是所有调用的总费用，说明产品只知道这么多。

没有这个文件，说明不知道有哪些调用：可能没有调用过，也可能没有人看到。这些行从哪里来，见[统计产品的 token](direct.md#count-its-tokens)。连接到 Tide 的 agent 把调用写在[它的用量文件](reference.md#the-agents-usage-file)里，字段相同；另外还有 `action_id`，即这次调用产生的动作。它写了时间，才有 `at_s`。

## `summary.json`

| 字段 | 含义 |
| --- | --- |
| `id` | 包的编号，也是包名的最后一段 |
| `agent`、`setup` | 与每一局里写的相同。其中 `setup` 的 `tide` 列出出现过的各个版本，`episodes_at_once` 取最大的一个，只要有一局共用网络，就有 `shared_network` |
| `score` | 共有多少局（`episodes`），通过了多少局（`passed`），有多少局因出错而中断（`errors`），以及平均 `progress` |
| `leaderboard` | 排行榜上显示的各项，算法也和排行榜相同：`pass@1`、`pass^3`、`time_per_task_s`（每题用时）、`time_per_step_s`（每步用时）、`tokens_per_task` 和 `cost_per_task_usd`。它们就是 `tide run` 结束时那张表里的数，由同一段代码算出，这里算的是包里的全部各局。`tokens_known_of` 和 `cost_known_of` 说明其中多少局知道 token 和花费 |
| `time` | `took_s`：完成一句话平均用多久，只计算已完成的句子 |
| `usage` | 各次调用的合计，以及实际调用到的模型 `models`，各带 `effort`：如果产品设定的是套餐里的一个选项，例如 `sd-fast`，实际调用到的模型是另一个名字。`counted_by` 说明由谁统计：`tide` 或 `agent`。`uncounted_calls` 是没有给出用量的调用数，例如一局结束时还没有返回的调用；`uncounted_episodes` 是完全不知道有哪些调用的局数。只要有其中一项，合计值就是实际用量的下限。中途出错的那几局已经用掉的，也算在内。每次有统计的调用都给出费用时才有 `cost_usd` |
| `episodes` | 每局一行：它的 `run`、`task` 和 `id`，以及上述各项中最重要的几项 |

## `tide verify` 能查出什么

它根据各局重新计算得分、排行榜上的各项、时间和用量，与 `summary.json` 比较；检查有没有哪一局是另一个 agent、另一个版本、另一个模型或者在另一种环境上跑的，有没有自相矛盾的一局，有没有重复的一局；加上 `--tasks` 时，还检查任务是否就是指定的那些，以及每次运行是否包含适用于这个系统的全部任务。如果某一局整个是编造的，它查不出来：只有用包里的 `adapter/` 重跑其中几局，才能发现。

如果各局做过登记，它还会查包里的是不是当时运行的那几局：登记之后改动过，就算有问题；从来没有登记过的，会列出来，但不算问题。

<a id="what-is-registered-when-an-episode-ends"></a>
## 一局结束时登记什么

Realtime-Bench 的一局，只要能装进包，不论怎样结束，Tide 都会把它的一条记录发给维护排行榜的人，以后就能拿包来核对。其他任务，包括你自己写的，什么都不发。记录里只有哈希，没有内容本身，也不提是哪个 agent、哪个模型、屏幕上有什么、是谁的计算机：

```json
{"id": "44328b28-275b-41f7-a65d-95d92ee1a38f", "result_hash": "sha256:…", "task_fingerprint": "sha256:…", "adapter_hash": "sha256:…", "tide_version": "0.1.0", "machine_id": "6c0f…", "finished_at": "2026-12-30T00:35:58Z"}
```

`result_hash` 由 `episode.json`、`events.jsonl`、`usage.jsonl` 和 `recording.mp4` 算出；`machine_id` 是 Tide 在这台计算机上随机生成的编号。中断的一局没有 `task_fingerprint`。

- **发到哪里、哪些基准要发**，写在 [GitHub 上的一个文件](https://raw.githubusercontent.com/RealtimeAgents/tide/main/config.json)里。运行某个基准的作业开始时，Tide 会读取它；任务不属于任何基准时不读。文件里还没有地址时，什么都不发。要发送的作业会在开头说明。
- **关闭**：设置 `TIDE_REGISTER=0`，这时 Tide 连那个文件也不读取。关闭以后照样可以提交包。`TIDE_REGISTER=URL` 可以换成你自己的地址，所有基准的各局都会发到那里。
- **没有网络**时，这一局照常进行。记录先存在 `~/.cache/tide/register` 里，和下一条一起发送。

这个地址上的服务器用 `POST` 接收记录；在地址后面加上 `/ID`，用 `GET` 取回记录，没有就返回 404。同一个 `id` 只保留第一条：再收到相同的记录，返回 200；收到不同的，返回 409。
