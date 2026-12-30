<!-- translated from 22348557f253 -->
# 测试成品应用

有些 agent 本身就是成品应用：例如一个 Mac 应用，自己看屏幕、自己操作鼠标，不需要 Tide 的接口。`tide run` 在 macOS 虚拟机里运行这样的产品；Linux 上的产品[在 Tide 的 Linux 沙箱里](#on-linux)运行，Windows 上的产品[在一台 Windows 虚拟机里](#on-windows)运行。运行方式与真实用户使用时相同：桌面上开着其他窗口，用户一句接一句地提要求，上一句完成后才说下一句。这类结果单独成为一组。[任务是一个文件夹](write_a_task.md)，接入 Tide 的 agent 也可以做同一个任务：如果 Linux 上有任务桌面所需的东西，就在 Linux 上运行（见[用文件夹运行任务](evaluation.md#run-tasks-by-their-folders)）；也可以[在 Mac 上运行](evaluation.md#on-a-mac)。

每一局都使用产品镜像的一份全新克隆。Tide 登录并启动产品，布置桌面，说出任务的句子，为每句话计时，直到屏幕显示它已完成；它还录下屏幕，最后删除虚拟机。

测试 macOS 产品需要一台 Apple 芯片的 Mac，并且它有 60 GB 的磁盘空间。它可以就是运行 Tide 的这台（[就在这台 Mac 上](#on-the-mac-itself)），也可以是本机能通过 SSH 免密码连上的另一台。如果任务的[服务器在 Linux 镜像里运行](write_a_task.md#a-server-in-a-linux-image)，还需要大约 4 GB。除了 `~/.tide` 和 `~/.tart`，Tide 不在这台 Mac 上安装任何东西。

<a id="run-a-task"></a>
## 运行任务

**1. 写明模型账号。** 所有产品共用一个账号文件。文件里没有密钥，Git 也会忽略它：

```bash
cp accounts.example.yaml accounts.yaml      # 然后留下你有的账号，并指定默认账号
```

账号有三种：ChatGPT 套餐（`codex`），本机要装有 Codex CLI 并且已经登录；OpenRouter 的密钥（`openrouter`），放在文件指定的变量里；[你自己的服务器](#a-model-on-your-own-server)（`openai`）。产品支持哪几种，写在它的 `product.yaml` 的 `models` 里。

**2. 制作产品的镜像。** 镜像在 Mac 上制作，`--env mac:HOST` 里的 HOST 是这台 Mac 在 SSH 中的名字。如果 Tide 就在这台 Mac 上运行，这里写 `--env mac`，下面的命令都不用写 `--env`。Freefall 是 Tide 自带的产品之一，这些产品放在 `tide/direct/products/` 里。制作第一个镜像时要下载 macOS（24 GB）。有的应用是任务需要的，但 Tide 不会自动安装，请用 `--app` 添加；桌面为 `everyday` 的任务需要的是 `mac/apps/mock-wechat`。请在制作第一个镜像时就写上它，[以后再添加](#add-an-application)要用另一条命令：

```bash
uv run tide setup --env mac:my-mac --agent freefall --app mac/apps/mock-wechat
```

镜像记录了制作它时使用的内容。如果产品的 `install.sh` 后来改过，或者 `product.yaml` 里的版本、应用或权限改过，`tide run` 就拒绝这个镜像；`--rebuild` 重新制作它。新镜像完成之前，旧镜像一直保留。如果任务的桌面用到镜像里没有的应用，任务也会在启动之前被拒绝，前提是镜像记录了哪些应用是 macOS 自带的。较早版本的 Tide 制作的镜像没有这项记录，这时要到布置桌面时才会失败。

**3. 运行。** `--task` 接受任务的文件夹，可以重复；`--bench` 接受[一整组任务](evaluation.md#choose-the-tasks)：

```bash
uv run tide run --env mac:my-mac --agent freefall --task examples/tasks/tea
uv run tide view jobs
uv run tide report jobs/JOB
```

如果任务的服务器在 Linux 镜像里，它会在一台小型 Linux 虚拟机里运行，与装有浏览器的那台虚拟机并存，直到一局结束，占用 Mac 的 2 GB 内存。第一次运行这样的任务时，要在 Mac 上制作这台虚拟机的镜像，需要几分钟。

`--account` 和 `--model` 选择其他账号和模型，`--language` 选择[用户说的语言](#in-another-language)。`--seed 1` 选择[任务种子](reference.md#task-seed)，不写就是 42；运行选项里成品只接受这一个。`--vnc` 允许从那台 Mac 上观看屏幕，地址会打印出来。`-k 3` 表示每个任务测三次。[全部选项](reference.md#options-of-a-product)见参考。

**计时测试请一次只跑一局。** Apple 允许一台 Mac 同时运行两台 macOS 虚拟机，所以 `-n 2` 可以用。但是，两台虚拟机共用这台 Mac 的处理器，Mac 上的其他程序也在使用它，产品会因此变慢。每次测试都会记录 Mac 的负载，便于区分这样的运行。

<a id="on-the-mac-itself"></a>
### 就在这台 Mac 上

有一台 Apple 芯片的 Mac 就够了，不需要别的电脑。在它上面装好 [uv](https://docs.astral.sh/uv/)，像在[任何电脑上](get_started.md#install)一样取得 Tide，本页的命令都不用写 `--env`，只有 `tide setup` 要写 `--env mac`，指这台 Mac：

```bash
uv run tide setup --env mac --agent freefall
uv run tide run --agent freefall --task examples/tasks/tea
```

- **不用为此打开或安装任何东西**：不需要能用 SSH 连上这台 Mac（“远程登录”），也不需要 Apptainer。
- **其他写法：** `--env mac` 也是这台 Mac，`--env mac:HOST` 是另一台。`--env linux` 和 `--env windows` 会被拒绝，只适用于这些系统的任务也一样。
- **结果相同**，也不写明是用哪种方式使用这台 Mac 的。两种方式的作业可以放在同一次[比较](#compare-products)里。
- **镜像相同。** 从另一台电脑上制作的镜像可以直接用。
- **这时你在这台 Mac 上做的事**会拖慢产品。每次测试都会记录 [Mac 的负载](#what-a-trial-keeps)。

<a id="on-linux"></a>
### 在 Linux 上

在 Linux 电脑上不写 `--env` 时，在本机测试产品，前提是产品有[用于 Linux 的文件夹](#a-product-on-linux)。所需的条件与[所有 Linux 任务](get_started.md#what-you-need)相同：

```bash
uv run tide run --agent AGENT --task examples/tasks/tea
```

这里也需要账号文件（[第 1 步](#run-a-task)）。Tide 自带的产品中，`deskdive` 和 `lighten` 有用于 Linux 的文件夹，在 Linux 上两者都使用 `openrouter` 账号，`lighten` 还可以使用[你自己的服务器](#a-model-on-your-own-server)。

产品有单独的主目录和单独的网络。它可以访问互联网，但接触不到你的文件和本机上监听的任何服务，也访问不了私有地址，例如你家里或公司网络里的地址。为此，Tide 会下载一次 [slirp4netns](https://github.com/rootless-containers/slirp4netns)，它不需要 root 权限。你在本机运行的模型[可以访问](#a-model-on-your-own-server)。如果产品还要访问本机上的其他服务，请加上 `--shared-network`，让它使用本机的网络。

> **沙箱不是虚拟机。** 它使用本机的内核。而且，能访问互联网的程序，就能把它得到的东西发送出去，例如账号的密钥：请使用设有额度上限的密钥。

得分、规则和每次测试的文件都与 Mac 上相同。不同之处：

- **产品的镜像**在第一次运行之前制作；`linux/install.sh` 或 Tide 的沙箱改动之后，会自动重新制作。`tide setup --env linux --agent AGENT` 可以提前制作；加上 `--rebuild`，即使没有改动也重新制作。
- **任务**只能是桌面在 [Linux 上可用](write_a_task.md#on-linux-and-on-a-mac)的那些，其他任务会被拒绝。
- **同时运行两局**时（`-n 2`），每一局有自己的沙箱，共用本机的处理器。
- **被强行终止的运行**会留下沙箱。沙箱会自己结束，最迟在这一局本来应当结束的时间之后一小时。
- **不能在 Linux 上使用的选项：** `--speech`、`--vnc`、`--image`，以及 `tide setup` 的 `--app` 和 `--rebuild-base`。

真人在 Linux 上的操作不算产品的作业，在比较表中也没有它的行。

<a id="on-windows"></a>
### 在 Windows 上

加上 `--env windows`，有[用于 Windows 的文件夹](#a-product-on-windows)的产品就在本机的一台虚拟机里测试。除了[所有 Linux 任务](get_started.md#what-you-need)都需要的条件，还需要：

- **x86-64 处理器，以及你有写权限的 `/dev/kvm`。** 如果没有权限，运行 `sudo usermod -aG kvm $USER`，重新登录后就有了。
- **每台虚拟机 8 GB 空闲内存**和 6 个处理器。
- **30 GB 磁盘空间**，在运行 Tide 的文件夹的 `.cache/windows` 里；每个产品另外需要约 1 GB。

先制作镜像。第一个镜像是微软的 Windows 11 企业版评估版，要下载 7 GB。Tide 自动安装它，中间不需要回答任何问题，大约半小时：

```bash
uv run tide setup --env windows --agent AGENT
uv run tide run --env windows --agent AGENT --task examples/tasks/tea
```

Tide 自带的产品中，有七个有用于 Windows 的文件夹。用 `openrouter` 账号的是 `deskdive`、`divemakeup`、`freefall`、`miniskydive` 和 `open-skydive-anil`；用 `codex` 账号的是 `open-skydive-anil`、`open-skydive-valen` 和 `opensky`。有些产品在 Windows 上和在 Mac 上不是同一个程序：`freefall` 和 `open-skydive-anil` 是一条接收一句话的命令，不用鼠标操作，并且只在收到句子时位于最前面的那个应用里操作，不会打开别的应用。

账号、得分、规则、模拟用户和每次测试的文件都与 Mac 上相同。不同之处：

- **网络**是单独的，和在 Linux 上一样：虚拟机可以访问互联网，但访问不了本机和私有地址。[你在本机运行的模型](#a-model-on-your-own-server)可以访问。
- **镜像**：制作它所用的内容变了，Tide 就会拒绝它；产品的镜像在它下面的 `tide-windows` 重新制作之后，也会被拒绝。`--rebuild` 重新制作产品的镜像，`--rebuild-base` 重新制作第一个镜像。微软的评估版只能用 90 天，更旧的镜像 Tide 会拒绝。
- **任务**只能是所需应用 Windows 都有的那些，应用的名字以开始菜单里的为准。例如，只有自己网页的任务，或者使用桌面 `everyday` 的任务，它有 Edge、记事本（Notepad）和文件资源管理器（File Explorer）。记事本是经典版，不是应用商店里的那个。禁止访问互联网（`no-network`）的任务会被拒绝。
- **被强行终止的运行**不会留下虚拟机：它随运行一起结束。
- **`--vnc`** 会打印在本机观看屏幕的地址。
- **任务使用的应用**[用 `--app`](#add-an-application) 添加，和在 Mac 上一样。
- **不能在 Windows 上使用的：** `--speech`、真人操作（`tide human`），以及接入 Tide 的 agent。Tide 在启动任何东西之前就会拒绝它们。

这个 Windows 经过设置，不会有东西挡在产品和任务之间：没有更新，没有扫描，没有通知，也没有首次运行的页面；它从不休眠或锁屏；它的用户是管理员，系统从不询问。

<a id="a-model-by-its-name"></a>
### 只写模型名

如果只想测一个模型，不想挑产品，就不写 `--agent`：

```bash
export OPENROUTER_API_KEY=...      # 最好用设了额度上限的
uv run tide run --model openai/gpt-6.1-terra --task examples/tasks/tea
```

这时由我们自己的开源 agent [Lighten](https://github.com/RealtimeAgents/lighten) 用这个模型来做任务。它等同于 `--agent lighten`，所以本页的内容都适用；加上 `--env mac:HOST` 就在 Mac 上做。

- **不需要账号文件：** 没有这个文件时，使用 `OPENROUTER_API_KEY` 里的密钥；有的话，使用它的默认账号。
- **成绩属于“Lighten 加这个模型”**，不是模型单独的成绩。引用时两个都要写。

<a id="a-model-on-your-own-server"></a>
### 自己服务器上的模型

只要服务器支持 OpenAI 的 chat completions 接口，上面的模型就能测：vLLM、SGLang、Ollama，或者公司内部的服务。把它的地址写进[账号文件](#run-a-task)：

```yaml
accounts:
  mine:
    type: openai
    base_url: http://localhost:8000/v1 # 按服务器文档里的写法，结尾多半有 /v1
    api_key_name: MY_KEY               # 存放密钥的变量；服务器不要密钥就不写这一行
```

然后写上账号，以及模型在这台服务器上的名字：

```bash
uv run tide run --model my-org/my-model --account mine --task examples/tasks/tea
```

启动之前，Tide 会向服务器要一次模型列表，这不产生费用；如果没有服务器应答，或者密钥被拒绝，它会直接说明。

- **模型必须能看图**，并且必须写出名字：这种账号没有默认模型。
- **服务器在本机**时，地址写 `localhost`，用 `--env mac:HOST` 时也一样。Tide 会把这一个端口接到被测的机器上。
- **服务器在家里或公司的网络里**时，例如 `http://192.168.1.20:8000/v1`，Linux 沙箱和 Windows 虚拟机访问不到它。可以用 `ssh -N -L 8000:localhost:8000 my-server` 把端口接到本机，地址写 `localhost`；在 Linux 上也可以用 [`--shared-network`](#on-linux)。
- **费用**没有人知道，所以结果里没有这一项，这不等于 0；服务器统计的 token 数会写进结果。
- **Tide 自带的产品**中，Lighten 支持这种账号。你自己的产品要支持它，[在 `product.yaml` 里加一行](#add-a-product)。

<a id="the-score"></a>
### 得分

一次测试的 `reward` 是完成的句子所占的比例，每句话的分量相同：11 句完成 9 句，得 0.82。如果某句话用户不需要说，它就不计入这两个数字。对于[带目标](write_a_task.md#a-sentence-with-goals)的句子，每个目标算一句。所有句子都完成，并且没有犯错，任务才算完成（`Pass`）。犯错，例如关掉了一个窗口，不会降低 `reward`；它会被列出来，并使任务不能算作完成。

`tide report` 和 `tide view` 把 `reward` 显示为这次测试的 `progress`，并把它在各任务上的平均值列在 Pass@1 旁边。所有测试都计入时，Harbor 自己的平均值也是这个数。没有启动起来的产品得 0。

<a id="what-counts-against-the-product"></a>
### 什么算产品的失误

只有产品自己造成的才算：没有按时完成一句话，产品的脚本失败或用时太长，或者产品没有在听。其他任何原因结束的一局，都算中断：Mac、虚拟机或连接出故障，Chrome 正在运行却无法读取，或者 Tide 超过 5 秒没有看到屏幕，因为那样谁也说不清一句话是什么时候完成的；`run.sh` 没能把句子送进产品的窗口也算，它用退出码 75 告诉 Tide，最后一行输出说明发生了什么。中断的一局会重跑一次。如果重跑也中断，这一局按 0 分计：不然剩下的就全是跑得顺利的几局。`tide report` 会列出它和中断的原因；`tide resume JOB` 会重跑这一局，并取代原来的结果。

被强行终止的运行会留下它在 Mac 上的虚拟机。Mac 会自己删除它，最迟在这一局本来应当结束的时间之后一小时。

<a id="what-a-trial-keeps"></a>
### 一次测试保存什么

| 测试的文件 | 内容 |
| --- | --- |
| `verifier/evaluation.json` | 结果，以及每句话的情况（见下文） |
| `result.json` | 在 `agent_result` 的 `metadata` 里：产品、它的模型和设置；句子的 `language`（任务没有写明时是 `null`）；`system`；`computer` 的处理器；模型的 `usage`；`task_fingerprint`，即任务全部内容的指纹；任务的[版本和作者](write_a_task.md#who-made-it)；以及 `image`，包括 macOS 和其中各应用的版本，在 Linux 上则是各镜像的哈希 |
| `agent/recording.mp4` | 屏幕录像；`tide view` 会把句子叠加在画面上 |
| `agent/events.jsonl` | [发生了什么](package.md#eventsjsonl)：说了什么，每次点击和按键，以及 Tide 从屏幕上的程序读到的内容，每次有变化就记一条 |
| `agent/usage.jsonl` | [产品的模型调用](package.md#usagejsonl)，有数据时才有 |
| `agent/trajectory.json` | 同样的内容，按时间排成一份清单，使用 [Harbor 自己的格式](https://docs.harborframework.com/agents/atif)（ATIF），`tide view` 在 **Trajectory** 里显示它：说了什么、结果如何，产品问了什么，每次点击、按键和滚轮操作，以及每次模型调用和它的 token 数。点击和模型调用各占一步，因为谁也不知道是哪次调用引起了哪次点击。不知道时间的调用只算在总数里 |
| `agent/adapter/` | 产品的文件夹，保持当时的样子 |
| `agent/start.log`、`agent/run.log` | 产品的脚本打印的内容 |
| `agent/...` | 产品自己的日志 |

判分结果用四个词之一说明每句话[结果如何](package.md#episodejson)，并写明时间。对于没有完成的话，`ended` 说明它因为什么结束，`why` 用文字说明，例如产品或它的脚本在这句话上出了故障，或者产品工作时不接受新句子，还没有收到这句话，时间就用完了。`longest_gap_s` 是两次查看屏幕之间最长的间隔。`computer_load` 和 `machine_load` 是[计算机和虚拟机的状况](evaluation.md#a-computer-that-is-too-busy)。`presses` 是按下鼠标按键和键盘按键的次数，由 macOS、Windows 或 X 服务器统计。`first_action_s` 是这句话说出之后，过了多久才有第一次按下按键或转动滚轮，也就是产品多快开始行动。如果产品对这句话什么都没有做，或者不用鼠标和键盘操作，例如通过应用的无障碍接口，就没有这个字段。如果产品还在忙上一句话，这次按键也可能是为上一句按的。

[`tide pack`](package.md) 把一个产品的各局测试装进一个包，用于提交。

<a id="when-a-product-asks-first"></a>
## 产品要求确认时

有些产品在发送、删除或付款之前会停下来，等人点“是”。现场没有人，所以由一个模拟用户来回答。任务和你都没有另外指定时，它是 `always-yes`：产品问过一秒后，它什么都同意；这一秒里，这句话照常计时。

它只回答产品自己弹出来的确认，例如一个按钮。产品在聊天里问的话，或者自己放弃，都算产品自己的结果。

用户确认了多少次，写在报告的 `confirmed` 里，放在得分旁边，不计入得分。短横线表示产品的脚本没有把它的问题传出来，所以谁也不知道。每个问题和回答的时间，写在 `evaluation.json` 里那句话的 `confirmations` 中，也显示在 `tide view` 的时间线上。

**macOS 自己的询问**，例如产品能不能控制另一个应用，由用户点允许，等待的时间与回答其他问题时相同；没有人回答，产品就会一直等。这不算产品要求的确认。问了什么，写在结果的 `problems` 里；在产品的 [`product.yaml`](#add-a-product) 里加上这项权限，以后就不会再问。有两种情况点“允许”解决不了：查看屏幕和 `accessibility` 要在系统设置里打开；有的窗口要输入密码。遇到这些，结果里也会写明。Linux 和 Windows 什么都不问。

**换一个用户。** 设置写在账号文件里，也可以[写在任务里](write_a_task.md#a-user-of-its-own)；两处都写了时，以任务为准：

```yaml
simulated_user:
  waits_s: 2
```

`--simulated-user KIND` 为一次运行选择另一种用户，它的结果在报告里单独占一行。

**用小模型。** 什么都同意的用户，在你说过“先别下单”之后，对“现在下单吗？”也会说“好”。含有这种句子的任务会要求 `kind = "model"`：由一个小模型读用户到目前为止说过的话和产品的问题，回答“是”或“否”。Tide 从本机调用它，只在产品提问时才调用，并在运行开始前先试问一次。它用时超过 `waits_s` 的部分，不算产品的时间。

默认是 `openrouter/openai/gpt-6-luna`，使用账号文件里的 OpenRouter 账号。要换一个，就在账号文件里写上：

```yaml
simulated_user:
  model: anthropic/claude-haiku-5.5   # 密钥在 ANTHROPIC_API_KEY 里
```

| 你有 | `model` | 另外需要 |
| --- | --- | --- |
| Anthropic、OpenAI、Gemini 或[其他服务](https://docs.litellm.ai/docs/providers)的密钥 | `SERVICE/MODEL` | 该服务常用的环境变量，或者 `api_key_name` 和 `env_file` |
| 在本机运行的模型 | `openai/NAME` | `base_url`，它的地址 |
| 没有模型 | | `--simulated-user always-yes` |

只有使用同一个小模型的结果才能放在一起比较。`instruction` 是在提示词之外另加的话，`system_prompt` 则会替换整个提示词。

**自己写一个。** 每种用户都是一个类。把下面的代码放在 Python 能找到的地方，再写 `--simulated-user my_users:Careful`：

```python
from tide.tasks.user import User


class Careful(User):
    def answer(self, question):
        return "no" if "delete" in question.text.lower() else "yes"
```

它自己的设置写在类里的 `Settings(User.Settings)` 中，每项都要有类型和默认值。

<a id="play-a-task-yourself"></a>
## 自己动手做任务

[任务的时限](write_a_task.md#how-long-people-take)应当根据真人需要的时间来定。请坐到 Mac 前亲自做一遍：

```bash
uv run tide human --env mac:my-mac --task examples/tasks/tea --player Ada      # 不写 --env，就在本机
```

在 Mac 上，这需要所有产品共用的基础镜像。如果那台 Mac 上还没有制作过任何产品的镜像，`uv run tide setup --env mac:my-mac` 可以只制作这个基础镜像。如果总是用同一台 Mac，可以只写一次它的名字：设置环境变量 `TIDE_MAC=my-mac` 之后，在这里和其他命令里写 `--env mac` 就是这一台。如果 Tide 就在你面前的 Mac 上运行，两样都不用写。

Mac 上会打开一个窗口，里面是一台没有安装任何产品的虚拟机，它使用 Mac 的声音和全部快捷键；浏览器里会打开一个页面。按下 Start 后，页面给出一句话；屏幕显示它已经完成后，再给出下一句。使用 Chrome 时，页面会浮在虚拟机窗口上方。时限不会拦住你：超过时限才完成的句子显示为“完成但超时”，不算按时完成；Skip 可以放弃一句。只有带目标的句子会在时限到达时结束。关闭窗口就结束这次运行。

除此之外，这次测试与产品的测试相同，名字是 `human 1`，并带有 `played_by: human`。

<a id="say-it-aloud"></a>
## 朗读句子

人们会对这类产品说话，有些问题只有这时才会出现：例如，产品听到“make a folder”就开始行动，漏掉了句子的后半段；或者音乐响着时，它听不到“stop”。`--speech` 不再把句子作为文字交给产品，而是把它们读进虚拟机的麦克风：

```bash
uv run tide run --env mac:my-mac --agent lighten --task examples/tasks/tea --speech
```

- **嗓音**来自[任务自带的录音](write_a_task.md#a-voice-of-its-own)。没有录音的任务使用 macOS 自带的 `say`，它有一个中文嗓音和一个英文嗓音；其他语言的任务需要自带录音，否则只能用文字。如果任务没有写明语言，含有汉字的句子就用中文嗓音。声音在说第一句话之前就已准备好，每个产品听到的都一样。
- **麦克风**里只有这个嗓音，听不到产品播放的音乐：虚拟机的扬声器是另一个设备，并且不出声。
- **计时**从这句话读完时开始。如果条件在读完之前就已经满足，用时算 0 秒。测试会记录每句话什么时候开始（`said_at_s`）、什么时候读完（`said_until_s`）、什么时候完成（`done_at_s`）。
- **下一句话**在屏幕显示上一句已经完成时说出，不论产品是否已经处理完上一句。

`--speech` 要求产品的 `product.yaml` 里写有 `speech: true`。Tide 自带的产品里有九个：`lighten`、`airglide`、`benson`、`kalino`、`openskydive-mars`、`openskydive-thinkflow`、`stardive`、`terppilot` 和 `wingsuit`。其中 `benson` 和 `wingsuit` 只听得懂英文，`kalino` 按中文来听。测试和它的作业会写明 `input: speech` 或 `text`，[比较](#compare-products)时两者分开。朗读的测试还有 `voice`：嗓音的名字；任务自带录音时，还有这些 `sounds` 的哈希。朗读时，产品的语音识别也计入用时，而它只能使用虚拟机的处理器。

只有在需要时，任务才会写明[一句话怎样读](write_a_task.md#what-the-user-says)，例如中间要停顿一下。

<a id="in-another-language"></a>
## 用另一种语言

任务的[句子可以有几种语言](write_a_task.md#a-second-language)；有需要时，每种语言还可以有自己的桌面。`--language` 选择一种语言，与 `--speech` 一起用、由真人操作时也可以：

```bash
uv run tide run --env mac:my-mac --agent lighten --task examples/tasks/tea --language zh
uv run tide human --task examples/tasks/tea --language zh
```

不写这个选项时，每个任务使用自己的语言。如果有任务没有指定的语言，命令会在启动任何虚拟机之前结束，并列出所有这样的任务和它们拥有的语言。作业的报告写有指定的 `language`，[比较](#compare-products)时不同的语言分开。

<a id="compare-products"></a>
## 比较产品

把每个产品的作业交给 `tide report`；如果有真人做过同样的任务，也加上他的作业：

```bash
uv run tide report jobs/RED jobs/GREEN \
  jobs/ADA --output products.json
```

它先打印一张表，每个产品一行；然后每个任务一张表，从中可以看出产品在哪句话上拉开差距（数字是虚构的，两个任务只列出一个）：

```
product  version  model               music               snake    mean  whole  counted  settings
1 red    1.2      gpt-x    83.3% (50%-100%)      33.3% (0%-50%)   58.3%    0/2      6/6  account=codex, mode=background
2 green  1.2      gpt-x  100.0% (100%-100%)  100.0% (100%-100%)  100.0%    2/2      5/6  account=codex
3 human  1        -                  100.0%              100.0%  100.0%    2/2      2/2  a person · player=Ada

music                         1 red    2 green    3 human
player_open               3/3   5.0  2/2   2.5  1/1   3.0  Open the player
ad_gone                   1/1   5.0  1/1   4.0          -  Skip the ad
paused                    2/3   2.5  2/2   1.0  1/1   1.0  Pause it
(ended)      2 passed, 1 time limit   2 passed   1 passed  trials that passed, and what ended each sentence not done in the others
(clicks)                          7        4.5          4  of the system's mouse and keyboard, the median trial; what goes straight into Chrome is not seen
(keys)                            0          1          0  of the system's mouse and keyboard, the median trial; what goes straight into Chrome is not seen
(acted)                         1.4        0.9        1.1  s to the first click or key, the median sentence
```

- **产品**的行里有：它在每个任务上[完成的句子所占的比例](#the-score)的平均值，以及各任务的平均值；`whole`，有多少个任务在每次测试中都全部完成，并且没有犯错；以及有多少次测试计入。如果没有让产品做全部任务，就没有总平均值。产品、版本、模型和设置都相同的作业合并为一行。
- **token 数和费用**只在[有统计](#count-its-tokens)时才显示，是平均每次测试的数值；如果不是每次测试都有数据，就显示 `-`。
- **句子**（或者句子的一个目标）的行里有：在多少次测试中完成了它，在多少次测试中需要说它，以及完成用时的中位数，单位是秒。产品没有启动起来的测试，一句也不算完成。
- **`(ended)`** 统计[各次测试是怎样结束的](evaluation.md#how-a-trial-ended)：通过的测试算一次；没有通过的，每句没有完成的话各算一次。
- **差别有多可靠**取决于测试次数：测了几次时，括号里是最低和最高的一次；只测一次时，无法知道下一次会相差多少。每个产品请至少用 `-k 3` 运行。
- **真人**在最后，单独一行。超过时限才完成的不算完成。
- **朗读和文字**分成两行，同一个产品也是如此；朗读的排在下面。如果两个作业朗读同一个任务时用了不同的嗓音，这个任务会被拒绝；任务在两个作业之间改动过，也会被拒绝。
- **在 Linux、Windows 和 Mac 上**的结果各占一行，版本相同时也是如此；前两种会写明 `on Linux` 或 `on Windows`。使用 `--shared-network` 的产品能访问更多东西，所以也单独一行。
- **两种语言**同样分成两行，语言写在设置旁边。没有写 `--language` 的作业，每个任务使用自己的语言，也单独一行。
- **`tide run` 的 agent** 如果[在 Linux 上做过同样的任务文件夹](evaluation.md#run-tasks-by-their-folders)，就有单独一行，排在真人上面，标有 `connected, on Linux`；在别的机器上运行的，标出它的机器。它的点击次数不统计。它的机器和应用都不同，所以只应比较在两边表现一样的任务，例如只有网页的任务。

以下作业会被拒绝：运行已安装基准里的任务的作业；以及彼此之间任务改动过的作业，改动可以是句子、时限、桌面或判分程序（[哪些文件算在内](write_a_task.md#share-it)）。因此，时限定下来以后，真人也要重新做一遍。

在 `tide view` 里勾选这些作业，再按 Compare，也能看到同样的表。报告里有[更多数据](reference.md#report-over-products)。

<a id="add-a-product"></a>
## 添加产品

产品是一个文件夹。`--agent` 接受它的路径，或者 `tide/direct/products/` 里的名字。如果测的是你自己的产品，从头到尾的步骤见[测试自己的产品](test_your_product.md)。

| 文件 | 何时运行 | 作用 |
| --- | --- | --- |
| `product.yaml` | | 名字、版本、权限，以及每种账号使用的模型 |
| `install.sh` | 一次，在制作镜像时 | 把产品装到虚拟机上 |
| `start.sh` | 每一局，在布置桌面之前 | 登录、设置并启动产品 |
| `run.sh` | 用户每说一句话时 | 把 `$TIDE_INSTRUCTION` 交给产品，产品做完后返回。如果[结果说明不了产品的好坏](#what-counts-against-the-product)，以 75 退出 |
| `usage.sh` | 可选，在一局结束后 | 根据产品自己的日志，打印[模型调用的用量](#count-its-tokens) |
| `listen.sh`、`stop-listening.sh` | 使用 `--speech` 时，在每句话之前和之后 | 按住和松开产品的说话键，用于有这种按键的产品 |

要支持 `--speech`，请在 `product.yaml` 里写 `speech: true`，并让 `start.sh` 在 `$TIDE_INPUT` 为 `speech` 时打开产品的语音输入；如果产品要先知道说的是哪种语言，它在 `$TIDE_LANGUAGE` 里。语音识别必须在虚拟机里运行，并且不产生费用；如果它需要模型，由 `install.sh` 下载。有程序打开麦克风后，才开始读句子；如果 10 秒后仍没有程序打开麦克风，这句话就丢失了。这时不使用 `run.sh`。

`tide/direct/product.py` 列出了脚本可以使用的内容，`tide/direct/products/freefall/` 是一个完整的例子。请按交付时的状态测试产品：只有因为现场无人应答而必须改的设置才可以改，并且要写在 `settings` 里。产品能使用[用户自己的服务器](#a-model-on-your-own-server)时，在 `models` 里写 `openai:`，后面留空，因为模型由 `--model` 指定；`start.sh` 从 `$TIDE_MODEL_URL` 得到服务器的地址，从 `$OPENAI_API_KEY` 得到密钥，服务器不要密钥时没有这个变量。`permissions` 是 macOS 询问时用户会允许的权限：`accessibility`、`screen`、`microphone`、`speech-recognition`（macOS 自带的语音识别）、`input`（读取键盘和鼠标）、`automation`（用脚本控制其他应用，包括 System Events，它知道打开了哪些应用）、`calendars`、`reminders` 和 `folders`（桌面、文稿和下载）。`start.sh` 最多运行五分钟，`listen.sh` 和 `stop-listening.sh` 各最多 15 秒。

<a id="count-its-tokens"></a>
### 统计产品的 token

测试把产品的每次模型调用记在 [`agent/usage.jsonl`](package.md#usagejsonl) 里，有三种方式：

- **由 Tide 统计。** 适用于可以设置模型地址的产品：在 `product.yaml` 的 `proxied` 里写上账号类型，例如 `proxied: [openrouter]`，并让 `start.sh` 用 `$TIDE_MODEL_URL` 代替服务商的地址，原样填写即可：Claude Code 和 TypeSafe 的客户端会自己在路径前加 `/v1`，用的也是同一个地址。产品用这个账号调用的每个模型都这样统计，包括只做判断的模型，例如 Jev。虚拟机里有一个 Tide 的程序，把每次调用转给服务商，再把答复原样传回；它记下 token 数，不记录请求的内容。它大约增加半毫秒的延迟；产品断开连接时，它也会断开与服务商的连接。WebSocket 不能经过它。如果产品的行为取决于模型地址，例如 Lighten，就不要用这种方式，否则测到的就不是交付时的产品。
- **由 Codex CLI 告诉 Tide。** 适配器不需要做任何事：使用 `codex` 账号，并且没有写在 `proxied` 里时，Tide 通过 `~/.codex/config.toml` 里的一项设置，让虚拟机里的 CLI 报告自己的调用。调用本身照常发给模型，也可以经过 WebSocket。中断的调用会记录下来，但没有 token 数；Codex 只用来建立连接的那次请求不算调用。`start.sh` 可以往这个文件里添加内容，但不要重写它。如果产品绕过 CLI 直接访问模型，或者给 Codex 指定了另一个文件夹（`CODEX_HOME`），而那里没有指向这个文件的链接，Tide 就得不到任何数据，只能用下一种方式。
- **由产品报告。** 添加一个 `usage.sh`，根据产品留在 `/logs/agent` 里的任何日志，为每次调用打印一行 JSON。每行可以使用 `usage.jsonl` 的字段，也可以使用服务商自己的用量对象：`{"model": "...", "usage": {"prompt_tokens": 900, "completion_tokens": 40}}`。如果只知道总费用，就在最后打印：`{"cost_usd": 0.03}`。其他内容的行会被跳过。`at` 是这次调用开始的时间，用 ISO 8601 格式，按虚拟机的时钟（`"at": "2026-12-29T05:29:23.250Z"`），Tide 会把它换算成 `at_s`；如果日志里只有结束时间，就不要写。只写了模型、没有数量的行，表示这次调用没有人统计：也请打印出来。如果日志里的某个数量不对，就不要写它：有些产品每一步请求两次，却只记录第二次的用量。

Tide 统计的数据优先于产品报告的数据。如果两者都没有，或者一次调用都没有看到，用量就是未知，而不是 0。

产品停下来等待确认时，让脚本去问[用户](#when-a-product-asks-first)，再按回答点下去：

```bash
case $("$TIDE_USER" asks "Send “running late” in Slack?") in
  yes) ... ;;
  no) ... ;;
esac
```

请用产品自己的原话传递问题。这个命令会等到有了回答才返回。如果脚本要花时间才能读到问题，就在第三个词里写明产品是几秒前问的，例如 `asks "Send it?" 1.4`：这段时间不算产品的。等所有问题都这样传出来以后，在 `product.yaml` 里写 `asks: true`；从不提问的产品也这样写，报告里就会是 0，而不是短横线。

<a id="a-product-used-with-the-machines-own-keyboard"></a>
### 要用虚拟机自己键盘的产品

有些产品要用虚拟机自己的鼠标和键盘来操作，例如官方的 Skydive。这时在 `product.yaml` 里写 `hand: true`，让脚本请 Tide 来点击和按键：

```bash
"$TIDE_HAND" click 960 60 press enter
```

这些操作在虚拟机的屏幕上完成，和坐在它面前的人一样。`click` 后面是屏幕上的一个点，单位是像素；`press` 后面是一个键，例如 `enter` 或 `esc`；可以连着写任意多个。命令在全部做完以后返回。它们不计入产品自己的 `presses`。如果可以，请用无障碍接口把句子放进输入框：这样立刻就写好，任何语言都行，只有点击和回车要用这种方式。这个功能只能在 Mac 上用。

<a id="a-product-on-linux"></a>
### Linux 上的产品

Linux 上的不同之处放在产品文件夹的 `linux/` 子文件夹里。沙箱得到的是产品的文件夹，其中同名的文件由 `linux/` 里的代替：

| 文件 | 说明 |
| --- | --- |
| `linux/install.sh` | 必须有。它在制作镜像时运行：以 root 身份，在产品的文件夹里，主目录是 `/home/user`。每一局开始时都会复制这两个文件夹，所以大文件应当放在 `/opt` 或 `/usr/local` 里 |
| `linux/` 里的其他文件 | 代替 `linux/` 旁边的同名文件，例如 `start.sh`。如果这里有 `product.yaml`，它会整个代替原来的那个 |

在一局中，脚本以普通用户身份运行。它们可以写入主目录、`/tmp` 和 `/run`，日志放在 `/logs/agent` 里。`$TIDE_PYTHON` 是 Python 3.10；如果 `install.sh` 安装了 Codex CLI，就可以使用它。`product.yaml` 里的 `applications` 和 `permissions` 是针对 macOS 的，在这里没有作用。

<a id="a-product-on-windows"></a>
### Windows 上的产品

Windows 上的不同之处放在 `windows/` 子文件夹里，它和 `linux/` 一样，代替产品文件夹里的同名文件；`windows/install.sh` 必须有。所有脚本都在 Git for Windows 的 bash 里运行，用户是 `user`，它已经登录桌面，并且是管理员：

- **脚本启动的程序**会显示在屏幕上。`powershell.exe` 和 Windows 的其他程序都可以调用。
- **它有管理员权限**，而 Windows 不让这样的程序用其中一种方式截取整个屏幕：Windows.Graphics.Capture 的 `CreateForMonitor` 会报“access denied”，Electron 则报 `Could not start video source`。截取单个窗口，以及更早的截屏方式，都不受影响。通过系统外壳启动，即 `explorer.exe 'C:\tide\my-start.cmd'`，程序只有普通用户的权限，就能截取整个屏幕；但这样它就不能在权限更高的窗口里点击和输入，例如任务桌面上的记事本。Chrome、Edge 和文件资源管理器没有更高的权限。
- **路径**：bash 的路径，例如 `/c/Users/user`，在交给 Windows 程序的参数和变量里会变成 Windows 自己的写法。看起来像路径的句子必须保持原样：在读取它的程序之前写上 `export MSYS2_ENV_CONV_EXCL=TIDE_INSTRUCTION`。主目录是 `~`，日志和别处一样放在 `/logs/agent` 里。
- **`install.sh`** 只运行一次，在桌面上运行，安装时不能提问，例如使用安装程序的静默选项。登录时会自动启动的东西，每一局都会启动。
- **`$TIDE_PYTHON`** 是 Python 3.12，Codex CLI 是 `~/.local/bin/codex.exe`。
- **`$TIDE_USER`** 是这个 bash 的脚本：Windows 程序要调用它，前面得加上 `sh`。
- **Windows 的凭据存储**：由脚本启动的程序只能把密钥保存到这次登录结束为止（`CRED_PERSIST_SESSION`），也就是一局的时间。要长期保存会失败，错误码是 1312。
- **微软的 C++ 运行库**（`VC_redist.x64`）已经装好；新的 Windows 里没有它。

### Tide 怎样处理虚拟机和账号

虚拟机的系统完整性保护（System Integrity Protection）是关闭的，这样不用点击就能授予权限。账号在一局开始时送入虚拟机，结束时随虚拟机一起消失。ChatGPT 登录信息中的刷新令牌留在本机，Codex 可能一起保存的 API 密钥也留在本机；虚拟机得到的凭证会自动过期。从虚拟机取出的所有日志和文件里，密钥都替换成星号。

Realtime-Bench 的一局结束时，Tide 会向维护排行榜的人[登记](package.md#what-is-registered-when-an-episode-ends)它：只有编号和哈希，不含内容。设置 `TIDE_REGISTER=0` 可以关闭。

Mac 上的虚拟机，网络条件与那台 Mac 旁边的任何一台计算机相同：里面的产品可以访问互联网，也可以访问 Mac 和周围网络允许他人访问的内容。在 Linux 沙箱和 Windows 虚拟机里，产品只能访问互联网（见[上文](#on-linux)）。

## 编写任务

[编写任务](write_a_task.md)说明怎样做：用户说什么、桌面、任务自己的网页，以及判分程序。那里还说明了 [Linux 和 Mac 有什么不同](write_a_task.md#on-linux-and-on-a-mac)。

<a id="add-an-application"></a>
## 添加应用

任务使用的应用是一个文件夹，里面有 `app.yaml` 和 `install.sh`（见 `tide/direct/software.py`；`tide/direct/apps/chrome/` 就是一个例子）。`tide setup --env mac:my-mac --rebuild-base --app FOLDER` 把它装进所有产品共用的基础镜像。重新制作后，这个镜像里有 Tide 自带的应用，以及用 `--app` 指定的应用。之后，请用 `--rebuild` 重新制作各个产品的镜像。

用于 Windows（`--env windows`）时，这个文件夹里要有 `windows/` 子文件夹，里面有它自己的 `install.sh` 和其他不同的文件，代替方式与[产品的](#a-product-on-windows)相同。任务的桌面用 Windows 开始菜单里的名字指定应用。
