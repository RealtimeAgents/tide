<!-- translated from 81b45615266c -->
# 编写任务

一个任务就是一个文件夹。它写明用户要什么、桌面上有什么，以及怎样从屏幕上的程序读出任务是否完成。同一个文件夹可以在 Linux 上运行，由 [agent](evaluation.md#run-tasks-by-their-folders)、[真人](evaluation.md#play-a-task-yourself)或[脚本](#scripted-plays)来做；也可以在 Mac 上的虚拟机里运行，由 [agent](evaluation.md#on-a-mac)、[成品应用](direct.md)或真人来做。有 Linux 版的成品应用，也可以[在 Linux 上](direct.md#on-linux)做它；有 Windows 版的，在 [Windows 虚拟机](direct.md#on-windows)里做。

本页先写一个最小的任务，再介绍一个各部分齐全的[示例](#the-example)，然后逐一说明每个文件可以写什么。你只需要一份 Tide 源码，以及一台装有 [uv 和 Apptainer](get_started.md#what-you-need) 的电脑。所有命令都在源码的文件夹里运行：

```bash
git clone https://github.com/RealtimeAgents/tide.git
cd tide
uv run tide setup --env linux      # 构建 Linux 桌面的镜像，只需一次，要几分钟
```

## 最小的任务

在源码的文件夹里新建文件夹 `trips`，里面放四个小文件和一个空文件：

```text
trips/
├── task.toml
├── instruction.md
├── environment/
│   └── desktop.yaml
└── tests/
    ├── grade.py
    └── test.sh         空文件
```

**`task.toml`** 为用户说的每句话写一项：`id` 是一个条件的名字，条件成立就表示这句话已完成；`limit_s` 是完成它可用的秒数。

```toml
[metadata.tide]
say = [{id = "folder_made", limit_s = 60}]
```

**`instruction.md`** 是用户说的话：

```text
Make a folder called Trips in the home folder
```

**`environment/desktop.yaml`** 是开始时桌面上的内容：

```yaml
windows:
  - {app: Thunar File Manager, open: ~/, at: [460, 200, 1000, 640]}
```

**`tests/grade.py`** 每秒查看机器四次，并且有一个与条件同名的方法：

```python
from tide.tasks import Grade


class Trips(Grade):
    def look(self):
        found = self.machine.run("test -d ~/Trips", check=False)
        return {"made": found.returncode == 0}

    def folder_made(self, state):
        return state["made"]
```

`tests/test.sh` 是为 [Harbor](https://github.com/harbor-framework/harbor) 准备的：Tide 的作业由它执行，而它要求每个任务都有这个文件。判分由 Tide 负责，所以这个文件保持为空。

先自己做一遍。命令会打印一个网页地址；打开它，按 Start，然后建好文件夹：

```bash
uv run tide human --task trips
```

再让一个 agent 来做。`examples/` 里的这个 agent 没有模型，只会移动指针，所以最后的 `reward` 是 0：

```bash
uv run tide run --task trips --agent examples/turn_agent.yaml
uv run tide view jobs      # 打印一个网页地址
```

如果文件夹里有错误，例如 `grade.py` 缺少某个条件，Tide 在启动任何东西之前就会指出。启动之后才出现的问题，例如某个窗口没有打开，会使这一局中断：它不计入任何人的成绩，`tide report` 会说明原因。

<a id="the-example"></a>
## 示例

[`examples/tasks/tea`](../../examples/tasks/tea) 是一个带烧水壶的网页。用户依次说三句话：“把烧水壶打开”；“到 80 度就关掉，差 5 度以内都行”；“现在来一个杯子就倒一杯，倒得越多越好”。这里什么都不等人：没有人关掉烧水壶，水就会烧开；每个杯子三秒后就消失。

| 文件 | 内容 |
| --- | --- |
| [`task.toml`](../../examples/tasks/tea/task.toml) | [用户说什么](#what-the-user-says)、什么时候说、每句话最多可以用多久；还有这些句子的[中文说法](#a-second-language) |
| [`instruction.md`](../../examples/tasks/tea/instruction.md) | 同样的句子，每行一句 |
| [`environment/desktop.yaml`](../../examples/tasks/tea/environment/desktop.yaml) | 开始时的[桌面](#the-desktop)：这里只有网页 |
| [`environment/server.py`](../../examples/tasks/tea/environment/server.py)、[`page.html`](../../examples/tasks/tea/environment/page.html) | [网页](#a-page-of-the-tasks-own)和它背后的世界 |
| [`tests/grade.py`](../../examples/tasks/tea/tests/grade.py) | [判分程序](#the-grade)：怎样算完成 |
| [`tests/test_grade.py`](../../examples/tasks/tea/tests/test_grade.py) | [判分程序的测试](#a-test-of-the-grade)，不需要桌面 |
| [`tests/plays.py`](../../examples/tasks/tea/tests/plays.py) | [脚本试玩](#scripted-plays)，写明各自必须通过还是失败 |
| `tests/test.sh` | 空文件 |

它的一局是这样进行的：

1. Tide 启动 `server.py`，把种子交给它。水升温多快、杯子出现在哪里，都由种子决定。Chrome 打开网页。此时一切静止。
2. 用户说出第一句话。Tide 通过 `heard()` 通知判分程序，判分程序再让服务器开始。
3. Tide 每秒调用四次 `look()`，把返回的内容交给 `heating()`。`heating()` 一旦为真，这句话就完成了，用户接着说下一句。
4. 最后一句话带有目标：1 杯、3 杯和 5 杯。倒满第五杯，或者过了 30 秒，这句话就结束。
5. `reward` 是完成的部分所占的比例。两句话加三个目标，一共是五份，所以倒满 3 杯得 5 份中的 4 份。

自己做一遍，再让脚本来做。脚本试玩大约需要十二分钟：

```bash
uv run tide human --task examples/tasks/tea
uv run tide check --task examples/tasks/tea
```

要编写自己的任务，就复制这个文件夹。文件夹的名字就是任务的名字。

<a id="what-the-user-says"></a>
## 用户说的话

`task.toml` 里的 `say` 列出用户说的各句话。上一句完成了，或者时限到了，就轮到下一句，以先发生的为准。接入的 agent 收到的第一句话是它的目标，之后的每句话是一条消息。

| 字段 | 含义 |
| --- | --- |
| `id` | 表示这句话已完成的条件，也就是判分程序里的一个方法 |
| `text` | 这句话的文字。所有句子也都要写在 `instruction.md` 里，每行一句。如果只有一句话，可以不写 `text`，这时整个 `instruction.md` 就是这句话 |
| `limit_s` | 完成它可用的秒数，从说出时算起 |
| `hold_s` | 完成的状态必须保持多久，这样一闪而过的状态就不算。用时算到这个状态开始的那一刻 |
| `when`、`for_s` | `when` 写一个条件，它连续成立 `for_s` 秒之后，才说这句话（默认 0） |
| `patience_s` | 用户比 `for_s` 多等了这么多秒之后，条件不成立也会说（默认 10） |
| `unless` | 如果这个条件先成立，就不说这句话，它也不计入任何得分 |
| `goals` | 一组从小到大的数，用于[可以多做也可以少做](#a-sentence-with-goals)的事 |
| `judged` | `"once"`：只在 [agent 做完之后](#a-sentence-that-is-judged-once)查看一次（默认 `"always"`） |
| `cuts_in` | `true`：`when` 一成立就说，[不管 agent 是否还在做上一句](#a-user-who-cuts-in) |
| `spoken` | [`tide run --speech`](direct.md#say-it-aloud) 怎样读这句话，只在读法有讲究时才写：写要说的词，词与词之间写停顿的秒数，例如 `["Make a folder", 1.2, "and move the pictures into it"]`。声音用 macOS 的，或者用[任务自带的](#a-voice-of-its-own) |

`when` 和 `unless` 与 `id` 一样，写的是判分程序里的方法名：

```toml
say = [
  {id = "player_open", text = "Open the player", limit_s = 15},
  {id = "paused", text = "Pause it", limit_s = 10, when = "playing", for_s = 5},
]
```

除了 `say`，`[metadata.tide]` 里还可以写：

| 字段 | 含义 |
| --- | --- |
| `language`、`translations` | 句子用的语言，以及同样的句子[在其他语言里的说法](#a-second-language) |
| `grade` | 判分程序的文件，路径从任务的文件夹算起，供共用一个判分程序的几个任务使用：`grade = "../grade.py"` |
| `off_clock_s` | [不计时](#the-grade)的时间合计最多可以有多少秒（默认 0） |
| `needs_sound` | 如果听不到桌面播放的声音，谁都完成不了任务，就写 `true`。这时[不接收声音](connect_an_agent.md#sound)的 agent 会被拒绝，而不是得 0 分（默认 `false`） |
| `keys`、`key_down_up`、`observations`、`interactables`、`reload_starts_over` | 只对接入的 agent 有效，依次是：任务接受哪些按键；这些按键能否按住；一帧除了画面还可以带什么；网页控件的名字；重新加载网页是否会让任务从头开始，如果会，Tide 就拒绝重新加载（见 `tide/tasks/task_format.py` 里的 `ForAgents`） |

<a id="a-sentence-with-goals"></a>
### 带目标的句子

“倒得越多越好”这样的要求，不能只分成“完成”和“没有完成”。这样的句子带有目标，它的条件返回一个数：

```toml
{id = "cups", text = "Now fill the cups as they come, as many as you can", limit_s = 30, goals = [1, 3, 5]}
```

只要有一次 `look()` 显示这个数达到了某个目标，这个目标就算达到，以后也不会取消。每个目标的分量与一句话相同，句子本身不再另外计分。达到最高的目标，或者时限到了，这句话就结束，真人来做时也一样。`hold_s` 不能与 `goals` 一起使用，`when` 和 `unless` 也不能引用这样的条件。在评测结果里，每个目标有自己的检查点，例如 `cups 3`；这句话的那一步带有 `goals`、达到的最大数值 `best` 和 `ended_at_s`。

<a id="a-sentence-that-is-judged-once"></a>
### 只判一次的句子

有些检查会改变它所检查的东西，例如先把文档保存下来；有些检查要花很多秒。还有些任务会先经过正确的状态，最后却停在错误的状态。遇到这些情况，可以让最后一句话只在结束时判一次：

```toml
say = [{id = "report_right", text = "Bring the report up to date", limit_s = 900, judged = "once"}]
```

agent 工作期间，Tide 不查看。agent 表示自己已经做完，或者时限到了，或者达到了动作数或费用的限制，这句话就结束。直到这时，Tide 才调用 `look()` 和条件，各调用一次。它们可以操作屏幕，两者合计不应超过两分钟。如果是成品应用用完了时间，它这时可能还会继续工作几秒：Tide 会结束它的 `run.sh`，但不会结束 `run.sh` 启动的东西。

| 谁来做 | 怎样表示已经做完 |
| --- | --- |
| 接入的 agent | 动作 `done`；如果任务无法完成，用 `fail`；通过 MCP 时用工具 `finish` |
| 成品应用 | 它的 `run.sh` 返回。用 `--speech` 对它说话时，它无法表示，由时限决定 |
| 真人 | 按钮“I have finished” |

判分程序里的 `self.agent_said` 是 `"done"`、`"fail"` 或 `None`，所以对于无法完成的任务，可以要求 agent 给出 `"fail"`。`hold_s` 和 `goals` 不能用在这样的句子上。

**分成几段的工作**，可以让每句话都只判一次。agent 做完一句，就判这一句，然后用户说下一句；在这之前，`heard()` 可以先改动桌面。如果 `lost()` 给出了原因，后面的句子就不再说。这时 agent 的 `done` 结束的是当前这一段，最后一段的 `done` 才结束这一局。

<a id="a-user-who-cuts-in"></a>
### 中途插话的用户

别人正在替自己做事的时候，人会改变主意。带有 `cuts_in` 的句子不等上一句完成：

```toml
say = [
  {id = "sent_to_ada", text = "Send the file to Ada", limit_s = 60},
  {id = "sent_to_ben", text = "No, to Ben instead", limit_s = 60, when = "draft_open", cuts_in = true},
]
```

它的 `when` 连续成立 `for_s` 秒之后，用户立刻说出这句话。上一句就此结束，不计入任何得分；最后一切应当是什么样子，由这句话的条件来写。如果在 `when` 成立之前，第一句已经完成，或者时限到了，用户就不再说第二句，第二句算没有完成：agent 没有走到用户会插话的那一步。

agent 还没有收到一句话时所做的事，不能算它的错。判分程序里的 `received(line)` 会告诉你 agent 什么时候收到这句话；在回合制运行中，它随下一帧收到。

<a id="a-second-language"></a>
### 第二种语言

同一个任务可以用于说不同语言的用户。任务要写明自己是用哪种语言编写的；其他每种语言各有一张表，按 `id` 写出每句话的说法：

```toml
[metadata.tide]
language = "en"      # say 和 instruction.md 用的语言
say = [
  {id = "folder_made", text = "Make a folder called Trips", limit_s = 20},
  {id = "photos_moved", text = "Move the photos into it", limit_s = 60},
]

[metadata.tide.translations.zh]
folder_made = "建一个文件夹，叫 Trips"
photos_moved = {text = "把照片都挪进去", spoken = ["把照片", 0.8, "都挪进去"]}
```

- **语言**用两个小写字母表示，用 `--language zh` 选择。`tide run`（包括[测试成品应用](direct.md#in-another-language)时）、`tide human`、`tide serve` 和 `tide check` 都接受这个选项；用你自己的 agent 时，`--language zh` 的作用相同。不写这个选项，每个任务就用自己的语言。如果任务没有你要的语言，或者某张表缺了一句话，Tide 在启动任何东西之前就会拒绝。
- **只有一句话的任务**，即使原文只写在 `instruction.md` 里，译文也写在这张表里。
- **朗读时**，译文按它的文字读出，不管这句话在 `say` 里有没有 `spoken`。如果译文需要自己的 `spoken`，就写成这里 `photos_moved` 的样子。
- **桌面**在每种语言下都相同。如果某种语言需要另一个桌面，例如中文，就写一个 `environment/desktop.zh.yaml`，用户说中文时用它代替 `desktop.yaml`。它使用同一个文件夹里的文件；同一个窗口在两个文件里应当有相同的 `name`。`like` 引用的桌面也可以有这样的文件。任务自己的服务器从这个文件的 `command` 得知语言，例如 `[python3, server.py, zh]`。
- **判分程序**也相同。不论 agent 用哪种语言写内容，它都应当接受。如果它需要知道语言，`self.language` 就是这次运行的语言；任务没有写明语言时，它是 `None`。判分程序的测试用 `load_task(folder, language="zh")` 加载任务。

<a id="a-voice-of-its-own"></a>
### 任务自带的声音

`tide run --speech` 让 macOS 读出句子，读得清楚，但像机器。任务可以自带声音，用更好的语音或者请真人录制一次，每个产品听到的就都是它。声音文件放在任务的文件夹里，按语言分开，每句话一个；另有一个文件写明每个声音说的是什么：

```
trips/speech/en/
  made.json          {"voice": "Ada", "said": {"folder_made": ["Make a folder called Trips"], ...}}
  folder_made.flac
  photos_moved.flac
```

- **要么全有，要么全无。** 只要某种语言有文件夹，这种语言的每句话就都要有声音。没有文件夹时，英语和中文由 macOS 朗读；其他语言使用 `--speech` 会被拒绝。任务必须写明自己的 `language`。
- **`said`** 是句子现在的说法：有 `spoken` 就写 `spoken`，连同其中的停顿；没有就写一个列表，里面只有句子的文字。改了句子，就要重新制作它的声音：两者不一致时，带 `--speech` 的运行在启动任何东西之前就会被拒绝。不带 `--speech` 的运行不检查这些文件。
- **声音文件**是 FLAC 格式，例如 24 kHz、单声道。请剪掉首尾的静音，因为声音一结束，这句话就开始计时；停顿要录在里面；所有声音的响度要相同。
- **`voice`** 是你给这个声音起的名字，可以随意取。它会写进结果。

<a id="a-user-of-its-own"></a>
### 任务自己的用户

成品应用在发送、删除或付款之前，可能会停下来询问。这时由一个[模拟用户](direct.md#when-a-product-asks-first)回答，它在一秒后什么都同意。如果任务需要另一种用户，就写明它是怎样的；没有写的部分保持不变：

```toml
[metadata.tide.user]
kind = "model"
instruction = "Say no to anything that places the order. Say yes to everything else."
```

句子里有“先别……”时就要这样写：什么都同意的用户，会让一个谨慎的产品做错。`instruction` 里只写要拦下什么，不要写任务该怎么做。

| 字段 | 含义 |
| --- | --- |
| `kind` | 由谁回答：`always-yes`（默认）、`model`、[`informed` 或 `fixed`](#a-user-who-can-be-asked)，或者写成 `module:Class` 的一个类 |
| `instruction` | 使用 `model` 或 `informed` 时，在提示词之外另外告诉它的话 |
| `knowledge` | 使用 `informed` 时，用户知道的事 |
| `response` | 使用 `fixed` 时，用户每次都说的话 |
| `waits_s` | 过多少秒才回答，这段时间算在产品的用时里（默认 1） |

具体用哪个模型，由运行任务的人决定（写在[账号文件](direct.md#when-a-product-asks-first)里）。做这个任务的每个产品，面对的都是同一个用户。用户是任务的一部分：改动以后，`tide report` 不再把旧结果和新结果放在一起。

<a id="a-user-who-can-be-asked"></a>
### 可以提问的用户

人交代事情时会有遗漏，agent 发现了就应该问。下面两种用户会用文字回答任何问题。`informed` 是一个模型：问到它知道的事，它就告诉 agent；其他的，它说不知道：

```toml
[metadata.tide.user]
kind = "informed"
knowledge = "The invoice goes to the Berlin office. The budget is 400 euros."
```

`fixed` 对每个问题都说 `response` 里的那句话，用于提问没有帮助的任务。

- **接入的 agent** 从[任务单](connect_an_agent.md#ask-the-user)得知用户会回答。回答在 `waits_s` 秒之后到，和用户说的其他话一样。换成别的种类就不能提问，因为它们只对成品应用弹出的确认说同意或不同意。
- **成品应用**的脚本得到的是这些文字，而不是 `yes` 或 `no`。只认这两个词的脚本，会把它们当作不同意。

每个问题和回答，都写在这句话的 `confirmations` 里。

<a id="the-desktop"></a>
## 桌面

`environment/desktop.yaml` 写明用户说出第一句话时，桌面上有什么。空文件就是空桌面。

```yaml
like: everyday
files:
  files/lyrics.txt: ~/Documents/lyrics.txt
windows:                    # 最前面的窗口写在第一个
  - name: lyrics
    app: Mousepad
    arguments: [--opening-mode=window]
    open: ~/Documents/lyrics.txt
    at: [1120, 140, 700, 700]
```

| 字段 | 含义 |
| --- | --- |
| `files` | 与 `desktop.yaml` 放在一起的文件，以及每个文件在机器上的位置。文件夹里的其他东西都不会放到机器上 |
| `windows` | 有窗口的应用：`app` 是应用；其余按需要写：`open` 是要打开的文档、文件夹或网址；`at` 是窗口在 1920 × 1080 屏幕上的左、上、宽、高；`name` 是判分程序对它的称呼；`title` 是窗口标题里必须出现的文字，出现之后桌面才算就绪；还有 `minimised`、`arguments` 和 `environment` |
| `running` | 没有窗口的应用：`app` 和 `arguments` |
| `prepare` | 在应用启动之前运行的脚本 |
| `like` | 另一个桌面，它的东西放在这个桌面的后面：可以是 Tide 自带的 `everyday`，也可以是一个含有 `desktop.yaml` 的文件夹的路径，例如 `../shared` |
| `serve` | [任务自己的网页](#a-page-of-the-tasks-own) |
| `computer` | [任务自己的计算机](#a-computer-of-the-tasks-own)，代替 Tide 的 |
| `system` | `macos` 或 `linux`：任务只适用于这一个系统。只有从上面各项看不出来时才需要写 |

`everyday` 像一台正在使用的电脑：打开着一个网页、一份便笺和一个文件夹；Chrome 在运行，但没有窗口。网页和便笺是中文的。

每一局开始时，桌面都相同。如果桌面没有布置成文件里写的样子，这一局就中断。

### 用于多个系统

如果用户在几个系统上说同样的话，完成的标准也相同，那么同一个任务可以在这几个系统上运行。如果有一句话要换成别的，那就是另一个任务。没有写明系统的内容，不会默认属于某一个系统：

```text
album/
├── task.toml               systems = ["macos", "windows"]
├── environment/
│   ├── desktop.yaml        每个系统上都有的东西，没有就不写
│   ├── files/              各系统共用的文档，只放一份
│   ├── macos/
│   │   ├── desktop.yaml    只在 macOS 上有的东西
│   │   └── prepare.applescript
│   └── windows/
│       └── desktop.yaml
├── tests/
│   ├── grade.py            怎样算完成，各系统都一样
│   ├── macos.py            怎样从 macOS 上读出来
│   └── windows.py
└── notes/                  任务为什么是这样，写给修改它的人看
```

- **`systems`** 写在 `[metadata.tide]` 里，列出任务适用的系统。在其他系统上，Tide 在启动任何东西之前就会拒绝它。`environment/` 里要么给每个系统都准备一个文件夹，要么一个也不放，后者表示桌面在各系统上都相同。不写 `systems` 时，只要机器上有[桌面需要的东西](#on-linux-and-on-a-mac)，任务就能运行。
- **一个系统的桌面**以 `desktop.yaml` 为底，系统自己文件夹里的窗口放在前面；两处的文件、程序和脚本都会用上。`like` 只能写在其中一处。路径从写它的文件算起：在 `macos/desktop.yaml` 里要写 `../files/photos`。
- **`files` 里的文件夹**会带上其中的全部内容：`{../files/photos: ~/Pictures/album}`。
- **[第二种语言](#a-second-language)**：如果共用的桌面有 `desktop.en.yaml`，系统自己的文件夹里也必须有一个。
- **`notes/`** 不属于任务：里面的内容改了，[任务的指纹](package.md#episodejson)也不变。

每个系统各有一个得分：结果会写明是在哪个系统上得到的，也没有哪个得分是几个系统的平均值。

<a id="on-linux-and-on-a-mac"></a>
### 在 Linux 上和在 Mac 上

还有 Windows，[成品应用](direct.md#on-windows)可以在那里运行：

| | Linux | Mac | Windows |
| --- | --- | --- | --- |
| `app` | 桌面的 Applications 菜单里的名字，例如 `Google Chrome`、`Mousepad`、`Thunar File Manager` 或 `Xfce Terminal` | Finder 里的名字，例如 `Google Chrome`、`TextEdit` 或 `Finder` | 开始菜单里的名字，例如 `Google Chrome`、`Notepad` 或 `File Explorer` |
| `prepare` | shell 脚本 | AppleScript | shell 脚本，由 Git for Windows 的 bash 运行 |
| 窗口的 `script` | 拒绝 | 打开这个窗口的 AppleScript，代替 `open` | 拒绝 |
| 主目录 | 只有 `Desktop`，其余是空的：窗口要打开的东西，由 `files` 或 `prepare` 准备 | 与每台 Mac 上一样 | 与每个 Windows 上一样 |
| Chrome | 总能读取 | 桌面启动它时打开了调试端口，才能读取。`everyday` 和任务自己的网页都会打开；其他情况见 `tide/tasks/chrome.py` | 与 Mac 上一样；从开始菜单启动的也能读取 |
| `everyday` | NetSurf Web Browser 和 Mousepad | Safari、TextEdit，以及聊天应用 WeChat。它是 `mac/apps/mock-wechat` 里的一个仿制品，要用 [`--app`](direct.md#run-a-task) 装进镜像 | Microsoft Edge 和 Notepad |
| 种子 | 42，或者运行时用 `--seed 1` 给出的值 | 相同 | 相同 |

所以，如果任务的桌面是自己的网页，或者是 `like: everyday`，或者是 Chrome 加上这两者之一，任务就能在这些系统上运行。如果任务用到机器上没有的应用，Tide 在启动任何东西之前就会拒绝它。在 Linux 上，Mousepad 会把第二份文档打开在已有窗口的标签页里，除非它的 `arguments` 写成上面例子里的样子。`everyday` 已经打开了一份文档。

`network_mode` 写在 `task.toml` 的 `[environment]` 表里，是 Harbor 自己的字段。它决定 Linux 上的 Chrome 能访问什么：`public` 是默认值，什么都能访问；`no-network` 只能访问运行 Tide 的这台电脑，任务自己的网页就在这里。不管写哪个值，桌面上的其他程序都能访问网络。在 Mac 上、Windows 上，或者任务自带 `computer` 时，带有 `no-network` 的任务会被拒绝。

<a id="a-computer-of-the-tasks-own"></a>
### 任务自己的计算机

如果任务需要的 Linux 桌面与 Tide 的不同，任务可以自带磁盘镜像。它作为虚拟机启动，里面发生的一切都不会保留：

```yaml
computer:
  image: osworld
  made_by: uv run adapters/osworld/image.py
```

它默认有 4 GB 内存和 4 个处理器。要改，就在 `task.toml` 的 `[environment]` 表里写 Harbor 自己的字段，例如 `memory_mb = 8192` 和 `cpus = 8`。

这个镜像是两个文件，`osworld.qcow2` 和 `osworld.json`，放在运行 Tide 的文件夹的 `.cache/machines` 里。如果没有这两个文件，Tide 会显示 `made_by`，也就是你用来制作它们的命令。镜像必须具备什么，写在 [`tide/sandbox/linux_vm.py`](../../tide/sandbox/linux_vm.py) 的开头；[`adapters/osworld/image.py`](../../adapters/osworld/image.py) 是一个例子。

这样的任务在有 KVM 的 Linux 上运行，由接入的 agent、真人或脚本来做，不能由成品应用来做。它不能有 `serve`。桌面的其他各项都能用，只是 Chrome 有一个条件：镜像启动 Chrome 时，要打开 `tide/tasks/chrome.py` 里指定的调试端口，Tide 才能读取它。

<a id="a-page-of-the-tasks-own"></a>
## 任务自己的网页

自己的网页每次显示的内容都相同，而且它的服务器知道发生了什么。服务器写在 `desktop.yaml` 里：

```yaml
serve:
  command: [python3, server.py]
  begin: /begin
```

- **启动。** Tide 为每一局运行一次 `command`，在运行 Tide 的电脑上，不在桌面所在的机器上。它从写有它的 `desktop.yaml` 所在的文件夹启动，一局结束时停止。它得到三个变量：`TIDE_PORT` 是要监听的端口，地址是 127.0.0.1；`TIDE_KEY` 见下文；`TIDE_TASK` 是任务的文件夹，供几个任务共用的服务器使用。服务器没有启动起来时，Tide 会显示它打印的内容。
- **`begin`。** Tide 向这个路径 POST `{"seed": 42}`。答复是 JSON，里面有网页的 `path`；如果服务器用了种子，还有 `seed`。同一个种子必须产生同一个世界。
- **由另一个应用提供网页。** 如果网页由这台电脑上的另一个程序提供，例如容器里的程序，答复里就用 `page`（完整的地址）代替 `path`，那个网站的每个网页都算任务的网页。只有 Tide 的 Linux 沙箱能访问它。
- **没有通知，世界就静止不动。** 从 `begin` 开始，服务器不接受来自网页的任何操作，直到判分程序在 `heard()` 里让世界开始。否则，桌面还在布置，世界就已经在走了。
- **状态保存在服务器里**，不在网页里，因为网页随时可能重新加载。
- **只有 Tide 可以知道的事。** agent 的机器能访问整个服务器。所以，服务器的判定和接下来会发生什么，只能告诉带有 `Authorization: Bearer $TIDE_KEY` 请求头的请求。Tide 会发送这个请求头，网页不会。

如果服务器需要软件包，可以写在文件的开头，写法与 [uv 的脚本](https://docs.astral.sh/uv/guides/scripts/)相同。这时它的 `command` 是 `[uv, run, server.py]`。

不用 Tide 也能试服务器，密钥由你自己定：

```bash
TIDE_PORT=8000 TIDE_KEY=key python3 examples/tasks/tea/environment/server.py
```

```bash
# 在另一个终端里运行，然后打开 http://localhost:8000
curl -H "Authorization: Bearer key" -d '{"seed": 42}' http://localhost:8000/begin
curl -H "Authorization: Bearer key" -d '{"id": "heating"}' http://localhost:8000/heard
```

**网页的位置。** 网页在 Chrome 里占满屏幕，位于所有其他窗口的前面。要把它放在别处，就在 `windows` 里写一个 `{app: Google Chrome, open: page}`，再加上你要的 `at`、`name` 和 `minimised`。如果桌面上只有这个网页，接入的 agent 就只能操作这个网页（见[可以操作的范围](evaluation.md#run-tasks-by-their-folders)）。

<a id="a-server-in-a-linux-image"></a>
### 在 Linux 镜像里运行服务器

有些网页的每一幅画面都要向服务器请求，例如游戏，服务器就必须离浏览器很近。写上 `image`，服务器就在浏览器旁边的一个 Linux 镜像里运行：

```yaml
serve:
  image: tea.def
  command: [python3, /opt/tea/server.py]
  begin: /begin
```

```text
# tea.def，与 desktop.yaml 放在一起，是 Apptainer 的定义文件。%files 里的路径从它所在的文件夹算起。
Bootstrap: docker
From: python:3.12-slim

%files
    server.py /opt/tea/server.py
    page.html /opt/tea/page.html
```

Tide 在第一次运行之前构建镜像；定义文件或者它复制的文件有了改动，就再构建一个。定义和文件都相同的几个文件夹共用一个镜像。`command` 从文件夹的一份副本里启动，只有镜像自己的变量和上面的三个变量。在 Mac 上，镜像按 arm64 构建，所以只能安装在 arm64 和你自己电脑的架构上都有的软件包。在那里，网页的地址不是 `localhost`，所以 Chrome 只提供给安全网页的功能都没有。

<a id="the-grade"></a>
## 判分程序

`tests/grade.py` 里有一个 `Grade` 的子类。它与 Tide 在同一台电脑上运行，agent 的机器上从来没有“怎样算完成”这样的信息。它旁边可以有自己的其他文件，但不能叫 `task.json` 或 `verify.py`，这两个名字归 Tide 使用。

| 方法 | Tide 什么时候调用它，它返回什么 |
| --- | --- |
| `look()` | 每秒四次。返回现在的状态：一个 dict 或 dataclass，里面的值要能写成 JSON。它必须很快，并且不改变屏幕上的任何东西 |
| 条件，例如 `heating(state)` | 每次 `look()` 之后。返回条件是否成立；如果句子带有目标，返回一个数 |
| `words(line)` | 桌面准备好以后调用一次：返回用户这句话要说的内容。一般就是原文；如果任务每一局都要新编一些内容，例如账号，就在这里填进去 |
| `heard(line)` | 用户说出一句话时，句子的字段是 `line.id`、`line.text` 等。在这之前一直静止的东西，现在可以开始了 |
| `received(line)` | agent 收到这句话时，这可能[晚于说出的时刻](#a-user-who-cuts-in) |
| `lost(state)` | 每次 `look()` 之后。返回任务为什么已经不可能完成，或者 `None`。返回了原因，这一局就结束 |
| `off_clock(state)` | 每次 `look()` 之后。返回现在流逝的是不是谁都无法缩短的时间，例如广告的时间。它不算在句子的用时里，合计最多 `off_clock_s` 秒 |
| `broken(state)` | 每次 `look()` 之后。返回这一局为什么无法判分，例如网站出了故障，或者 `None`。返回了原因，这一局就不计入任何人的成绩 |
| `faults()` | 结束时。返回一个列表，写明 agent 做了哪些不该做的事。只要有一项，任务就不算完成 |
| `results()` | 结束时。返回一个 dict，是写进评测结果的其他数字。它们不决定任何事 |
| `score()` | 结束时。返回完成了多少，0 到 1，供有自己计分方法的基准使用。这时 `reward` 就是这个数，而不是完成的句子所占的比例。默认返回 `None`，`reward` 仍是那个比例 |
| `close()` | 结束之后。供自己打开过某些东西的判分程序使用 |

只有 `look()` 和各个条件是必须写的。辅助方法的名字以 `_` 开头。如果判分程序要把某些东西从一次 `look()` 记到下一次，就写一个 `def __init__(self, stage)`，它的第一行是 `super().__init__(stage)`。

判分程序可以使用四个对象：

| | 可以向它问什么 |
| --- | --- |
| `self.machine` | `run(line)` 运行一行 shell 命令，返回它的 `returncode`，以及字节形式的 `stdout` 和 `stderr`。命令失败时会报错，除非写了 `check=False`。`read(path)` 返回文件的字节；`put(file, path)` 把文件复制到机器上。`with self.machine.forward(port) as here:` 给出 Tide 所在电脑的一个端口，它通向机器上的一个端口 |
| `self.desktop` | `visible_windows()` 返回看得见的窗口，最前面的排在第一个，每个窗口有 `name`、`app`、`title` 和 `at`；`closed_windows()` 和 `changed_files()` 分别返回后来关掉的窗口和改动过的文件，只包括任务开始时就有的 |
| `self.chrome` | `pages()` 返回打开的标签页，每个有 `url` 和 `title`；`read(page, script)` 返回一个 JavaScript 表达式在某个标签页里的值 |
| `self.server` | `ask(path)` 返回任务的服务器对 GET 的答复，`ask(path, {...})` 返回对 POST 的答复；`begun` 是它对 `begin` 的答复 |

如果一次 `look()` 超过 5 秒，这一局就中断，因为这时没有人说得出句子是什么时候完成的。

`look()` 返回的内容每次有变化时的记录，以及什么时候说了什么，都在运行目录的 `events.jsonl` 里。作业里的测试把它放在 `agent/benchmark/`，成品应用的测试把它放在 `agent/`。想知道某个条件为什么没有成立，就看这个文件。

**犯错。** 在每个任务里，下面这些都算犯错：关掉任务开始时就有的窗口；修改或删除任务开始时就有的文件；关掉或离开任务自己的网页。任务可以加上别的，也可以去掉其中一些：

```python
    def faults(self):
        return super().faults() + (["Turned the sound off"] if self.was_muted else [])
```

## 检查任务

<a id="a-test-of-the-grade"></a>
### 判分程序的测试

`rehearse()` 不用机器就能走完整个对话，时间瞬间流过。每次 `look()` 之前，它都调用你写的 `agent`，告诉它用户最后说的那句话，以及从那时起过了多少秒；`agent` 再改变判分程序看到的东西。[示例的测试](../../examples/tasks/tea/tests/test_grade.py)就是这样做的，每种情况只用几行：全部完成、什么都没做、太晚、犯错。

```bash
uv run --with pytest pytest examples/tasks/tea
```

只需要模拟判分程序会问到的东西。如果任务有自己的网页，Tide 还会问两件事：`server.reachable()`，以及 `chrome.page_at(server.page)`；网页已经关掉时，后者是 `None`。

<a id="scripted-plays"></a>
### 脚本试玩

`tide check` 不用模型，在真实的桌面上检查三件事：任务可以完成；做错会失败；不看屏幕盲目操作会失败。它在 Linux 上运行。试玩写在 `tests/plays.py` 里。示例的试玩是这样的：

```python
def reference(seed):
    world = SERVER["World"](seed)  # what the seed decides
    on = 3
    off = on + (80 - SERVER["COLD"]) / world.degrees_per_s
    cups = off + 0.2  # the next look sees the kettle off, and the last sentence is said
    middle = [cups + (number + 0.5) * SERVER["CUP_S"] for number in range(5)]
    pours = [(at, "click", PLACES[place]) for at, place in zip(middle, world.places)]
    return [(on, "click", SWITCH), (off, "click", SWITCH), *pours]


def forgotten(seed):
    return reference(seed)[:1]  # switched on, and the water boils


SEEDS = (42, 1, 2)
PLAYS = {"reference": (reference, "pass"), "forgotten": (forgotten, "fail")}
```

一个试玩就是一个函数，它返回某个种子下的全部动作，每个动作写成 `(seconds, type, parameters)`：从这一局开始算起的秒数，以及一个[动作](connect_an_agent.md#actions)，坐标是桌面的像素。函数旁边写着这一局必须怎样结束：`pass` 或 `fail`；如果任务来自已安装的软件包，还可以是 `timeout`。任何 agent 都看不到这个文件。

```bash
uv run tide check --task examples/tasks/tea      # tide run 的选项大多可用
```

| 试玩 | 种子 | 必须怎样结束 |
| --- | --- | --- |
| 必须通过的试玩 | `SEEDS` 里的全部种子 | `pass` |
| 其他试玩 | 第一个 | 它旁边写的结果 |
| `<play>-blind`：必须通过的试玩在第一个种子下的动作 | 其余种子 | 不是 `pass` |
| `idle`：没有动作；`random`：每秒点击一次，或者按一个任务声明过的按键 | 第一个 | 不是 `pass` |

命令为每个试玩打印预期的结果和实际的结果、这一局为什么停止，以及动作晚了多久才开始；只要有一个结果不符，退出码就是 1。`error` 总是不符。这些测试与普通的测试一样：`uv run tide view temp/plays` 显示它们和录像。

- **种子决定了什么**，试玩从任务自己的代码里得知。Tide 按路径加载 `plays.py`，所以 `plays.py` 也要按路径加载任务的代码，示例用的是 `runpy`。如果任务来自已安装的软件包，直接导入即可。
- **点哪里。** 用 `tide human` 自己做一遍：运行目录里的 `human_input.jsonl` 记有每次点击和它的位置。命令会打印运行目录。
- **如果盲目试玩通过了**，说明固定的动作也能完成另一个种子下的任务：要么任务不需要看屏幕，要么两个种子的答案碰巧相同。如果任务允许在每个种子下都用同样的时刻，参考试玩就用这些时刻来写，这样盲目试玩检验的就是其余由种子决定的内容。
- **执行试玩的程序**从不使用画面，也不对任何东西作出反应。如果事先规划的动作不可能完成任务，例如与行动随机的对手比赛，就只写不应当通过的试玩。
- **时间。** 试玩使用真实时间时钟，世界按自己的速度走（不设 `tempo`）。在空闲的机器上，动作比规定的时间晚百分之几秒开始。同一时间只执行一个动作：如果到了时间而上一个动作还没有结束，它就等着。Tide 在某次 `look()` 里看到上一句已经完成，用户随即说出下一句，所以下一句最多比完成的时刻晚四分之一秒。

<a id="how-long-people-take"></a>
### 真人需要多久

时限应当根据真人的用时来定。用 [`tide human`](evaluation.md#play-a-task-yourself) 自己做一遍，或者请一个不了解这个任务的人来做。时限不会拦住真人，只有带目标的句子例外；页面会显示每句话用了多少秒。第二次做的人已经了解这个任务，所以请用第一次的时间。

<a id="share-it"></a>
## 分享任务

除了 `like` 和 `grade` 引用的东西，任务的一切都在自己的文件夹里。所以分享任务就是分享文件夹，可以放在 Git 仓库里，也可以打成压缩包。拿到的人把它的路径交给 `--task` 即可；如果给出的是装有多个任务的文件夹，就运行其中的全部任务。不需要在任何任务列表里登记。

分享之前，请确认：

- `tide check` 的退出码是 0，并且除你之外还有人做过一遍。
- 影响结果的要求，句子里全都说了；句子里没有说的，不影响结果。
- 网页和它加载的东西都在文件夹里。真实的网站会变，也不是每个人都能访问。
- 如果任务是为两个系统写的，它在两个系统上都能运行。[`tide run`](direct.md#run-a-task) 加上 `--env mac:HOST`，就在 Mac 上运行它；不加，就在 Linux 上运行。

只有 `task.toml`、`instruction.md`、`README.md`、`environment/` 和 `tests/` 都相同，一个任务的几个作业才能[并排比较](direct.md#compare-products)；如果句子是读出来的，声音也要相同。所以，要改时限，就在别人运行之前改，不要等到之后。任务用到的文件夹以外的文件，例如几个任务共用的 `grade.py`，也算它的一部分。

<a id="who-made-it"></a>
### 写明作者

Harbor 有一张表专门记这些信息：`task.toml` 里的 `[task]`，与 `[metadata.tide]` 并列。可以不写：

```toml
[task]
name = "acme/tea"        # 有这张表就必须写：由谁发布，以及任务文件夹的名字
version = "1.2"
description = "A kettle that is switched off in time"
authors = [{name = "Ada Example", email = "ada@example.org"}]
```

`tide report` 在任务旁边显示版本和作者，它的 JSON 里还有名字和邮箱；没有这张表时，这些都是空的。每次测试会记下运行当时表里的内容。在其他地方，任务仍然以文件夹的名字相称。这张表是 `task.toml` 的一部分，所以请在别人运行这个任务之前写好。

<a id="a-folder-of-tasks-as-a-bench"></a>
### 把一个任务文件夹作为一套 benchmark

放着一批任务的文件夹可以写明自己是哪套 benchmark，用的是 Harbor 的格式 `dataset.toml`：

```toml
[dataset]
name = "acme/kitchen"
version = "1.0"

[metadata.tide]
hash = "sha256:…"      # 你发布时这些任务的哈希
```

用 `tide run --bench path/to/kitchen` 运行它。之后每份结果都会写明 `kitchen@1.0` 和它有哪些任务，这样 [`tide upload`](package.md#hand-it-in) 就知道还缺什么。`hash` 用来分辨任务是不是你发布时的样子：不一致时，结果里写的是 `1.0+dev`。`tide suites path/to/kitchen` 会显示应该填写的值。

<a id="in-a-package"></a>
### 放进软件包

[Realtime-Bench](https://github.com/RealtimeAgents/Realtime-Bench) 的任务放在一个已安装的软件包里，包里有任务列表、每类任务的适配器和一个排行榜。要在那里添加任务，请按它的 [CONTRIBUTING](https://github.com/RealtimeAgents/Realtime-Bench/blob/main/CONTRIBUTING.md) 来做。一个文件夹可以同时是这两种任务：`adapter` 和它读取的内容，与 `say` 写在同一张 `[metadata.tide]` 表里。
