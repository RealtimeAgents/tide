<!-- translated from ea21cc4f7640 -->
# 接入 agent

agent 是一个独立的程序，用什么语言编写都可以。每一局开始时，Tide 启动桌面并放好任务，在本机打开一个小型 HTTP 服务器，把地址交给 agent。agent 请求画面，发送鼠标和键盘动作，并得知这一局何时结束。Tide 负责计时、执行动作和判分。

支持 MCP 的 agent 不需要下面的任何代码，见[通过 MCP 接入](#over-mcp)。

<a id="start-from-an-example"></a>
## 从示例开始

[`examples/turn_agent.py`](../../examples/turn_agent.py) 是一个完整的回合制 agent，用标准 Python 写成，约 60 行。复制它，把你的模型放进 `decide` 就行。[`examples/streaming_agent.py`](../../examples/streaming_agent.py) 是[流式规则](#streaming)下的同类示例：agent 思考时，画面仍不断送来。

先[装好 Tide](get_started.md#install)，再在它的源码目录里运行[示例任务](write_a_task.md#the-example)：

```bash
uv run tide run --task examples/tasks/tea \
  --agent examples/turn_agent.yaml
```

要运行 [Realtime-Bench](get_started.md#the-tasks-of-realtime-bench) 的任务，请在它旁边放一份 [Tide 源码](get_started.md#use-a-checkout-of-tide)，然后在 Realtime-Bench 的文件夹里运行同一条命令，把 `--task examples/tasks/tea` 换成 `--bench realtime-bench --task nibbles_level1_eat3`，把 `examples` 换成 `../tide/examples`。

卡片是一个很小的 YAML 文件，说明 agent 是谁；字段见[运行其他 agent](evaluation.md#run-another-agent)。

如果要自己启动 agent，例如在调试器里启动，就让 Tide 只提供这一局的接口：

```bash
uv run tide serve --task examples/tasks/tea --agent examples/turn_agent.yaml
# tea  Interface: http://127.0.0.1:7015 TOKEN
python examples/turn_agent.py http://127.0.0.1:7015 TOKEN
```

<a id="address-token-and-version"></a>
## 地址、令牌和版本

Tide 用你给出的命令启动 agent，工作目录是运行 `tide` 的目录。Tide 会填入 `{address}` 和 `{token}`；如果命令里写了 `{run_dir}`、`{agent_dir}` 和 `{card}`，也会填入（[它们的含义](evaluation.md#run-an-agent)）。地址和令牌只对这一局有效。服务器只监听 127.0.0.1。

每个请求都要带两个请求头：

```text
Authorization: Bearer TOKEN
Realtime-Protocol-Version: 0.1.0
```

这里的版本是你编写 agent 时所依据的协议版本。只要前两个数字相同（这里是 0.1），Tide 就能配合。在这个范围内，消息可能会增加字段，所以**请忽略不认识的字段**。如果前两个数字不同，每个请求都会得到状态码 400，`detail` 会说明该更新 agent 还是 Tide，这次运行也不计入。

| 调用 | 请求体 | 答复 |
| --- | --- | --- |
| `GET /sheet` | | 任务单：目标和规则 |
| `POST /look` | `{}`，或者你已经收到哪里 | 一帧，或者结束 |
| `POST /act` | 一个动作 | 动作的结果，或者已收到的确认 |
| `POST /cancel` | 仅用于流式 | 取消了哪些动作 |
| `WS /notices` | | 一局结束时立即推送；可选 |

请求体和答复都是 JSON。不适用的字段直接省略，从不写成 `null`。`look` 和 `act` 的答复用 `kind` 说明自己是哪一种。

`look` 和回合制的 `act` 会一直等到有事情发生才答复，所以请给 HTTP 客户端设置较长的超时，或者不设超时。

每种消息的确切格式在 [`tide/protocol`](../../tide/protocol) 里。下面的命令把它们打印成 JSON Schema：

```bash
uv run python -c \
  "import json; from tide.protocol.schema import json_schema; print(json.dumps(json_schema(), indent=2))"
```

<a id="the-task-sheet"></a>
## 任务单

先读取 `/sheet`。读取它不会启动任何东西：第一次 `look` 才启动时钟。下面是示例任务的任务单：

```json
{
  "protocol_version": "0.1.0",
  "seat_id": "seat-0",
  "task": {"goal": "Switch the kettle on", "category": "realtime", "user_speaks": true},
  "rules": {"mode": "turn_based", "clock": "wall", "env_fps": 10, "ended_by": "referee"},
  "screen": {"width": 1920, "height": 1080},
  "frames": {"input_fps": 10, "observation": "screenshot"},
  "actions": {"types": ["click", "key", "..."], "per_turn": 100},
  "limits": {"time_s": 90},
  "timeouts": {"first_look_s": 120, "next_look_s": 300, "exit_s": 10}
}
```

各个分组总是存在，组内的字段只在适用时才有。

| 字段 | 含义 |
| --- | --- |
| `task.goal` | 要做什么，用文字说明 |
| `task.category` | [任务的类别](reference.md#task-categories) |
| `task.user_speaks` | 如果用户在这一局中会继续说话，值为 `true`：这时 `goal` 是用户的第一个要求，其余的通过 [`user_messages`](#a-frame) 送来 |
| `task.user_answers` | 值为 `true` 时，用户还知道一些没有说出来的事，[可以提问](#ask-the-user) |
| `rules.mode` | `turn_based` 或 `streaming` |
| `rules.clock` | `wall`：你思考时世界照常运行。`token`：世界按你报告的输出 token 数推进。`paused`：你思考时世界停住 |
| `rules.tempo` | 每个真实秒里世界过去多少秒，只在运行[设置了世界速度](evaluation.md#change-the-worlds-speed)时才有 |
| `rules.tokens_per_frame` | 在 [token 时钟](evaluation.md#choose-a-clock)下，一帧持续多少个输出 token |
| `rules.env_fps`、`rules.ended_by` | Tide 多久读取一次任务的状态，以及由谁结束这一局：由 Tide 结束时是 `referee`；agent 也能[通过表明自己已经做完](#actions)来结束时是 `agent` |
| `screen` | 桌面的 `width` 和 `height` |
| `frames.input_fps` | 每秒有多少帧供 agent 使用（默认 1；[任务文件夹](evaluation.md#pace-of-task-folders)在回合制下是 10） |
| `frames.observation` | 除画面外，每一帧还包含什么，由你的卡片决定 |
| `frames.per_look` | [一次 `look` 最多返回几帧](evaluation.md#give-several-frames-per-look)，较早的帧放在当前帧的 `earlier` 里；只返回一帧时没有这个字段 |
| `actions.types` | 任务提供哪些[动作](#actions) |
| `actions.keys` | 任务使用哪些按键；任何按键都可以时没有这个字段 |
| `actions.per_turn` | 一个回合[最多可以列出](evaluation.md#several-actions-in-one-turn)几个动作；只接受一个动作时没有这个字段 |
| `limits` | 使这一局正常结束的限制：`time_s` 是这个任务可用的时间，按世界秒计；`actions` 和 `cost_usd` 只在运行[设置了它们](evaluation.md#limit-the-actions-or-the-cost)时才有 |
| `timeouts` | 你最多可以用多久，按真实秒计：`first_look_s` 是到第一次 `look` 为止，`decision_s` 是一次决策的用时，`next_look_s` 是从收到结果到下一次 `look`，`exit_s` 是[一局结束后](#at-the-end)退出的用时。超过前三项中的任何一项，[这次运行就作废](#what-ends-an-episode) |
| `seat_id` | 你是哪个参与者。目前只有一个，也没有任何地方需要它 |

如果你的 agent 不能按任务单的要求操作，例如不支持任务单上的 `mode`，请让它在第一次 `look` 之前打印原因并退出。

<a id="a-frame"></a>
## 一帧的内容

```json
{
  "kind": "frame",
  "frame_id": "...",
  "cursor": "1",
  "captured_at": {"seconds": 0.21, "domain": "episode"},
  "remaining_s": 89.8,
  "screenshot": {"encoding": "jpeg", "data": "...", "sha256": "...", "source": "inline"},
  "geometry": {"image_size": [1920, 1080], "screen_size": [1920, 1080], "capture_bbox_screen": [0, 0, 1920, 1080]}
}
```

- `screenshot.data` 是 base64，使用 URL 安全的字母表（`-` 和 `_`）。画面是整个桌面，保持原始尺寸，格式是高质量的 **JPEG**（质量 95，保留完整的色彩分辨率，所以彩色小字也很清晰），最大约半 MB。交给模型时，请把类型写成 `image/jpeg`。如果你缩小了画面，就要把模型给出的坐标换算回来：**动作使用桌面像素**。
- `captured_at.seconds` 从这一局开始时算起；`remaining_s` 是截取画面时剩余的时间。
- `frame_id` 说明这是哪一幅画面，动作要写明它。
- `cursor` 说明你已经收到哪里。`look` 带回的每一帧都有新的 `cursor`，即使画面与上次相同。下一次 `look` 要写明它。
- `user_messages` 是用户在这期间说的话，每条都有 `text` 和 `message_id`。请把它当作目标的一部分，或者当作下一个目标。如果任务是一段对话，任务单上会写明 `user_speaks`；另有少数任务，用户也会在中途开口。
- `geometry` 说明画面显示的是屏幕的哪一部分，`sha256` 是画面字节的哈希。操作时这两项都用不到。有时还会有 `tick`，它是 Tide 自己的计时。
- 卡片写着 `observation: som` 或 `som_controls` 时，`page` 列出网页的控件。这时 Tide 在每次截图前后各读取一次控件，如果两次不同就重新截图，所以帧会比 `observation: screenshot` 时来得慢。

<a id="sound"></a>
## 声音

如果 agent 的[卡片](evaluation.md#run-another-agent)写着 `hears: true`，那么在每个任务里，它都能听到桌面播放的声音，就像坐在计算机前的人一样。它的任务单上写有 `"channels": ["hear"]`，每一帧带来上一帧之后播放的声音：

```json
"sound": {
  "encoding": "wav", "started_at": {"seconds": 5.6, "domain": "episode"}, "seconds": 3.1,
  "source": "inline", "sha256": "...", "data": "..."
}
```

- 它是一段 WAV：16 kHz，单声道，16 位，与画面一样使用 URL 安全的 base64。它从第一个声音开始，到最后一个声音结束，截止到生成这一帧的时刻。没有 `sound` 就表示这段时间没有声音。
- **你思考时不会漏掉任何声音。** 如果过了半分钟，下一帧就带来这半分钟的全部声音，约 1 MB。一句话可能被切成两段，后半段在下一帧里。
- 在流式运行中，每次 `look` 都带来它所写的 `cursor` 之后的声音，即使画面没有变化。
- [通过 MCP 接入](#over-mcp)时，声音是一个 `audio/wav` 块，与画面放在一起。

有几个任务不听声音就做不了：语音留言、播客、会议。这些任务会[写明这一点](write_a_task.md)；对不能听声音的 agent，Tide 在启动之前就会拒绝。

声音目前可以在 Linux 上使用，条件是任务在 Tide 自己的沙箱里运行，使用真实时间时钟，并且没有设置 `tempo`。在 Mac 上、在任务自带的虚拟机里，以及在真人操作的页面上，目前还没有声音：任务单上没有 `channels`，需要听声音的任务会被拒绝。如果运行有声音，录像里也有声音，`sound.wav` 放在这次运行的文件夹 `{run_dir}` 里。

<a id="look-act-look"></a>
## `look`、`act`、再 `look`

两种规则使用同样的调用，区别只在于何时答复。

- **第一次 `look`** 是 `POST /look`，请求体为 `{}`。它启动时钟。
- **之后的每次 `look`** 都写明你手上最后一帧的 `cursor`：`{"after": "1"}`。意思是“到这里为止的内容我都收到了”，然后等待后面的内容。
- **动作**要写明你是根据哪一帧决定的：

  ```json
  {
    "action_id": "a-0",
    "action": {"type": "click", "parameters": {"x": 640, "y": 400}},
    "frame_id": "THE FRAME'S frame_id"
  }
  ```

  `action_id` 由你决定，但同一局里每个动作都必须用新的。
- **动作的结果**是这样的：

  ```json
  {"kind": "settled", "action_id": "a-0", "execution": {"status": "applied"}}
  ```

- **结束**是 `{"kind": "ended"}`，任何一次 `look` 或 `act` 都可能得到这个答复。

动作还可以带上这些字段，都是可选的：

| 字段 | 含义 |
| --- | --- |
| `usage` | agent 的用量。`output_tokens`：这个动作的输出 token 数，token 时钟需要它；`spent_usd`：这一局到目前为止花费的美元数，费用限制需要它 |
| `status`、`status_reason` | 你的模型表现如何。`normal`：正常；`format_broken`：模型的回复不是有效的动作，在回合制中，Tide 会用一次等待代替它；`fault`：agent 自己出了故障，这次运行随即结束并作废，原因就是 `status_reason`。使用后两种时，请发送 `no_action` |
| `reply_id` | 仅用于流式：动作属于模型的哪一次回复，这样就可以取消整个回复 |

### 连接中断时

- **`look`：** 用**同一个 `cursor`** 重新发送。丢失的答复中的内容会重新送来，包括动作的结果和用户说的话。不要发送 `{}`：它表示你已经收到了此前发送的一切，丢失的内容就找不回来了。
- **`act`：** 用同一个 `action_id` 重新发送同一个动作。它只会执行一次，你会得到它的状态或结果，一局结束之后也是如此。
- **始终没有答复：** 在几秒内重试几次，然后退出。Tide 在一局结束 10 秒后关闭服务器，所以你没有收到的答复可能就是结束。

### 请求有误时

如果 Tide 无法使用某个请求，就返回状态码 400，并且什么都没有发生。你可以改正后重新发送，`act` 也可以沿用同一个 `action_id`；或者改做别的事：

```json
{"kind": "request_invalid", "reason": "malformed", "detail": "..."}
```

| `reason` | 问题 |
| --- | --- |
| `malformed` | 缺少字段、有不认识的字段，或者字段类型不对；`detail` 说明是哪个字段 |
| `unknown_frame` | 动作写明的帧没有任何一次 `look` 给过你，或者它是某一帧的 `earlier` 里的帧 |
| `unknown_cursor` | `look` 写明的 `cursor` 没有在任何答复中出现过 |
| `not_acted_yet` | 回合制：你还没有对某一帧作出动作，就请求它后面的内容 |
| `already_acted` | 回合制：这一帧已经有动作了，`detail` 是那个动作的 ID |
| `action_id_conflict` | 这个 `action_id` 已经用于别的内容 |
| `one_action_per_turn`、`too_many_actions` | 任务单不允许动作列表，或者不允许这么长的列表 |
| `end_in_a_list` | 会结束这一局的 `done` 或 `fail` 必须单独发送 |
| `cancel_not_turn_based` | 回合制里没有可以取消的内容 |
| `protocol_version` | 需要[更新](#address-token-and-version) agent 或 Tide |

遇到不认识的 `reason`，也按同样的方式处理：什么都没有发生。令牌错误时状态码是 401；调用不在上面的表里时是 404 或 405；Tide 自己无法答复时是 504（`environment_fault`），这次运行随即作废。

任务规则不允许的动作不算有误的请求。它的状态码是 200，结果是 [`rejected`](#what-came-of-an-action)。

## 回合制

一帧，一个动作，一个答复：

1. `look`：发送 `POST /look`，请求体为 `{}`。它带回一帧，假设 `cursor` 是 `1`。
2. 作出决策，对这一帧发送动作。动作执行完，并且 `input_fps` 的下一步到来后，调用才返回动作的结果；每秒 1 帧时，这可能需要一秒。
3. 用 `{"after": "1"}` 再次 `look`。它带回下一帧，这一帧是在你的动作之后截取的。
4. 从第 2 步继续，直到某次 `look` 或 `act` 得到 `{"kind": "ended"}`。

作出动作之前，再用 `{}` 发送 `look`，得到的是同一帧。要跳过一个回合，请发送动作 `{"type": "no_action"}`；要让时间过去，请用 `wait`。如果任务单上有 `actions.per_turn`，`action` 就可以是 `{"type": "list", "actions": [...]}`。这时答复中还有 `executions`，每个动作一个结果；`execution` 是列表停下时那个动作的结果。

如果 `act` 得到 400，这一帧仍在等待动作。请改正后重新发送，或者发送 `no_action` 来取得下一帧。

<a id="streaming"></a>
## 流式

`mode: streaming` 时，世界、帧和你的动作同时进行。

- **`look`** 要写明最后一个 `cursor`。有了更新的帧、动作结果、用户消息，或者这一局结束时，它就返回，并带回当前最新的帧；如果不是因为有新帧而返回，带回的就是同一帧。它还带回 `results`，列出这期间完成的动作的结果，每项的格式见[`look`、`act`、再 `look`](#look-act-look)；列表可能为空。用 `{}` 时它立即返回。同一时间只保持一个 `look`；等待期间，`act` 和 `cancel` 照常可用。
- **`act`** 可以随时发送，依据 `look` 给过你的某一帧。它立即得到答复 `{"kind": "received", "action_id": "..."}`，结果由之后的 `look` 带回。每次只能发送一个动作，没有列表。有些内容不需要排队执行，结果会立即返回，之后的 `look` 也不再带回：`no_action`，以及属于已取消回复的动作。
- 同一时间有一个动作在执行，后面最多有一个在等待。**新动作会取代正在等待的动作**，被取代的动作不再执行，原因是 `superseded`。`wait` 在这里没有作用：时间本来就在过去。
- **取消**用 `POST /cancel`，请求体为 `{"action_ids": ["a-7"]}`。答复中的 `cancelled` 列出已取消的动作，`started` 列出来不及取消的动作，即正在执行或已经执行完的动作。尚未发送的 ID 也可以取消，之后收到这个动作时就不会执行。如果你给动作加了 `reply_id`，`{"reply_id": "..."}` 就会取消这次回复的全部动作，包括之后才到达的；对这些动作的答复是 `not_run`、`cancelled`。
- **一局结束时**，`look` 不再带回结果。要知道最后几个动作的结果，请重新发送它们。

<a id="actions"></a>
## 动作

| `type` | `parameters`（`?` 表示可选） |
| --- | --- |
| `click` | `x?` `y?` `button?` `modifier?` |
| `right_click`、`double_click`、`triple_click` | `x?` `y?` `modifier?` |
| `move` | `x` `y` `duration?` |
| `drag` | `x1?` `y1?` `x2` `y2` `duration?` `button?` `modifier?` |
| `mouse_down`、`mouse_up` | `x?` `y?` `button?` `duration?` |
| `scroll` | `dx` `dy` `x?` `y?` `modifier?` |
| `type` | `text` |
| `key` | `key` 或 `keys`，`repeat?`（1 到 100） |
| `hold_key` | `key` 或 `keys`，`duration?`（默认 1） |
| `key_down`、`key_up` | `key` 或 `keys` |
| `wait` | `duration?`（默认 0） |
| `no_action` | 没有参数，也不能写 `parameters`。它总是可用，任务单上不会列出 |

- **坐标**是桌面像素，从左上角算起。不写坐标时，动作在鼠标指针所在的位置进行。
- **`button`** 是 `left`、`middle` 或 `right`。**`modifier`** 在动作期间一直按住：`shift`、`ctrl`、`alt`、`super`，或者用 `+` 连接的几个键。
- **`duration`** 以秒计，最多 10 秒。对鼠标来说，它是指针移动到目标所用的时间。
- **`scroll`** 按滚轮的格数计，使用整数，最多 5,000 格。`dy` 为正时**向上**滚动，为负时向下；`dx` 为正时向右滚动。
- **`text`** 按 UTF-8 计最多 131,071 字节。打完需要超过 110 秒的文字也会被拒绝：大约超过 40,000 个字母，或者 5,000 个汉字。
- **按键**是单个字符或键名：`enter`、`escape`、`tab`、`space`、`backspace`、`delete`、`insert`、`home`、`end`、`pageup`、`pagedown`、`arrowleft`、`arrowright`、`arrowup`、`arrowdown`、`f1` 到 `f12`、`ctrl`、`shift`、`alt`、`meta`。不区分大小写。`esc`、`return`、`left` 等常用简写也可以，X11 的键名也可以，例如 `comma`、`minus`、`plus` 和 `Page_Up`。[在 Mac 上](evaluation.md#on-a-mac)，`meta` 是 Command 键，`alt` 是 Option 键。组合键用 `+` 连接（`ctrl+a`），或者列在 `keys` 里（`["ctrl", "a"]`）。`+` 这个字符本身要用 `type` 输入，或者按 `plus` 键。
- **`hold_key` 不等待。** 按键按下后，调用就返回；到了 `duration`，按键自动松开。这期间你可以做别的动作。按住的键会像真实键盘那样，在半秒后开始重复。`key_down` 接受字母、数字和上面的键名，不接受标点符号。

任何动作都不会结束这一局，`done` 和 `fail` 会当作 `wait` 执行；只有任务单上写着 `rules.ended_by: agent` 时例外。这时，agent 做完之后才判分：做完时发送 `done`，无法完成时发送 `fail`。它必须单独发送，不能放在列表里。在流式运行中，前面的动作执行完之后，它才生效。发送之后请再看一次屏幕：用户可能会接着说下一段工作。

<a id="ask-the-user"></a>
### 向用户提问

任务单上写着 `task.user_answers: true` 时，用户知道一些没有说出来的事。可以用文字提问，它代替一个动作，不能放在列表里：

```json
{"action_id": "a7", "frame_id": "f12", "action": {"type": "ask", "parameters": {"text": "Which office is the invoice for?"}}}
```

它当作 `wait` 执行，也算一个动作。几秒后回答会到，和用户说的其他话一样，在某一帧的 `user_messages` 里，或者作为通知发来。在其他任务里，`ask` 只是一次 `wait`，没有人听到。

<a id="what-came-of-an-action"></a>
### 动作的结果

`status` 有三种取值：

| `status` | 含义 |
| --- | --- |
| `applied` | 动作已执行。如果有 `ran_instead`，它就是代替 `done`、`fail` 或无效回复执行的那次等待，写成一个带 `type` 和 `parameters` 的动作 |
| `rejected` | 任务规则不允许这个动作，`detail` 说明原因：浏览器快捷键、点击网页之外的地方、任务不接受的按键。任何桌面都做不到的动作也一样，例如坐标超出 ±32,767。它算一个动作 |
| `not_run` | 什么都没有执行，`reason` 说明原因 |

| `reason` | 含义 |
| --- | --- |
| `superseded` | 流式：等待期间，新动作取代了它 |
| `cancelled` | 你取消了它，或者取消了它所属的回复 |
| `after_rejected` | 它在列表中，排在一个被拒绝的动作之后 |
| `no_action` | 你发送了 `no_action`；在流式运行中，也可能是回复中没有有效的动作 |
| `task_ended`、`time_limit`、`tick_limit`、`action_limit`、`cost_limit` | 这一局已经先结束了 |
| `invalid_run` | 这次运行已经作废 |

`status` 始终只有这三种。**`reason` 以后可能会增加**，这里和一局结束时的都是如此。遇到不认识的 `reason`，请按它所附带的状态理解：动作没有执行，或者这一局已经结束。

<a id="what-ends-an-episode"></a>
## 一局怎样结束

下面是正常的结束。判分依据的是任务在那一刻的状态：

| `cause` | `reason` | |
| --- | --- | --- |
| `task` | | 任务结束：已完成、已失败，或者任务自己的时间用完 |
| `limit` | `time_limit`、`tick_limit` | `limits.time_s` 已经用完；token 时钟和暂停时钟下是 `tick_limit` |
| `limit` | `action_limit`、`cost_limit` | `limits.actions` 或 `limits.cost_usd` 已经用完 |

下面的情况使这一局作废（`cause` 是 `invalid_run`）。它不判分，报告把它算作错误，并写明原因：

| 发生了什么 | 限制 | 原因 |
| --- | --- | --- |
| `tide run` 启动 agent 之后，一直没有第一次 `look`；只读取任务单不算 | `first_look_s`：120 秒 | `agent_start_timeout` |
| agent 在一局结束前退出，不论退出码是多少 | | `agent_exited` |
| 启动命令里的程序不存在，或者无法运行 | | `agent_not_started` |
| 在 token 时钟或暂停时钟下，回合制的一次决策用时太长 | `decision_s` | `generation_watchdog_timeout` |
| 回合制的结果返回之后，一直没有 `look`，任何时钟下都是如此 | `next_look_s`：300 秒 | `feedback_confirm_timeout` |
| 运行有 `limits.cost_usd`，而 `act` 没有 `usage.spent_usd` | | `missing_cost` |
| 运行使用 token 时钟，而 `act` 没有 `usage.output_tokens` | | `missing_output_token_usage` |
| agent 报告自己出了故障：带有 `"status": "fault"` 的 `no_action` | | agent 给出的 `status_reason` |

这里的秒数都是真实秒。使用真实时间时钟时，决策再慢也不违反规则，只是消耗时间。如果一次测试的总用时太长，`tide run` 也会结束它：上限是 10 分钟（用文件夹给出的任务是 25 分钟），加上操作可能需要的时间，并且不低于 15 分钟。在另外两种时钟下，操作时间按 `limits.time_s` 的每一秒对应 36 秒计算。`tide serve` 没有这个上限，等待第一次 `look` 的时间也不限。

<a id="at-the-end"></a>
## 一局结束后

第一个 `{"kind": "ended", "cause": "..."}` 就是结束，不论它来自 `look`、`act` 还是 `/notices`。这时请停止调用模型，写完自己的文件，然后退出。Tide 给 agent 的退出时间是 `exit_s`，即 10 秒。之后它关闭服务器，向 agent 的进程和它启动的所有进程发送 SIGTERM；再过 10 秒，强行终止仍在运行的进程。此时 agent 怎样退出，都不再影响结果。

- **不要提前退出**，即使你的模型认为已经做完：一局由 Tide 来结束。
- **`/notices`** 是一个 WebSocket（`ws://` 加同一个地址），使用同样的两个请求头。它推送结束的消息，这样正在思考的 agent 不必等到下一次调用才知道。在流式运行中，用户说话时它也立即推送：`{"kind": "user_message", "message_id": "1", "text": "..."}`。下一次 `look` 会再次带来这条消息；`message_id` 相同就是同一条消息。只有打算读取时才需要打开它。
- **你的输出**写入[这一局的目录](evaluation.md#view-results)中的 `agent.log`。旁边的 `access_log.jsonl` 记录每个请求的时间和答复，但不包括格式有误的请求，以及没有有效令牌或版本的请求。
- **token 数和费用**：如果想让它们出现在报告里，请写入 `{agent_dir}/usage.jsonl`，每次调用模型写一行，见 [agent 的用量文件](reference.md#the-agents-usage-file)。

<a id="over-mcp"></a>
## 通过 MCP 接入

在同一个地址后面加上 `/mcp`，就是一个 MCP 服务器（Streamable HTTP）。它使用同一个令牌，不需要版本请求头。它给模型提供 `task`、`look` 和 `gui_action` 三个工具。在回合制中，如果任务单上有 `actions.per_turn`，还有 `gui_actions`，可以一次提交几个动作；在流式运行中，还有 `cancel`；由 agent 结束这一局时，还有 `finish`；用户会回答问题时，还有 `ask_user`。Tide 负责给帧编号、换算坐标，并在每个动作或列表之后再次 `look`。

[`examples/mcp_agent.py`](../../examples/mcp_agent.py) 是一个完整的这类 agent，约 50 行：复制它，把你的模型放进 `decide`。如果用现成的 agent，`examples/` 为 Claude Code 和 Codex 各准备了一个脚本和一张卡片。怎样设置，以及这类 agent 有哪些局限，见[通过 MCP 接入 agent](evaluation.md#connect-an-agent-through-mcp)。
