<!-- translated from d58ca76938ed -->
# OSWorld 2.1

[OSWorld 2.0](https://arxiv.org/abs/2606.29537) 是 [OSWorld](osworld.md) 的下一代，任务、机器和判分都是新的；2.1 是作者现在推荐的版本。每个任务都是 Ubuntu 桌面上一件很长的工作，例如按经理在聊天里写的规则填采购单，熟练的人做一个的中位数是 1.6 小时。有些任务会在 agent 工作时发生变化：四十分钟内陆续有新评论，或者有人改了要求。

<a id="start"></a>
## 开始

需要带 `/dev/kvm` 的 Linux、[uv 和 Apptainer](../get_started.md#what-you-need)、40 GB 硬盘，每个同时运行的任务另需 4 GB 内存。用到网站的 40 个任务还需要 Docker。

**任务要登录才能下载**，这是为了不让 agent 找到答案。请在 Hugging Face 上分别同意[任务](https://huggingface.co/datasets/xlangai/osworld_v2_tasks)和[文件](https://huggingface.co/datasets/xlangai/osworld_v2_assets_gated)的条款（同意后立即可用），再用有读取权限的 token 在这台计算机上登录。任务本身和转换出来的结果，都不要放到公开的地方。

```bash
uvx --from huggingface_hub hf auth login
uv run adapters/osworld2/image.py                          # 只需一次：做任务的那台机器
uv run adapters/osworld2/websites.py                       # 只需一次：各个网站，用 --stop 停止
uv run adapters/convert.py osworld2 --output temp/osworld2 --task task-018
uv run tide run --task temp/osworld2/task-018 --agent AGENT
```

- **机器**是作者自己的 Ubuntu（15 GB），Tide 需要的东西放在上面的第二块磁盘里，和[第一代](osworld.md#start)一样。磁盘大小是 100 GB，这是要求最高的任务所需要的；实际只占写入的那么多。
- **网站**有 24 个，分别代替邮箱、聊天、商店等。它们在 Docker 里运行，地址是 `http://mailhub.localhost:8480` 这样的，只有这台计算机能访问；做任务的机器用同样的地址访问它们。一套网站供所有局使用。第一次构建要花一些时间；可以只写需要的几个，例如 `websites.py mailhub_web`。每个任务用到哪些，写在它的 `task.toml` 的 `websites` 里。
- **`026` 和 `041` 要用 GitLab**：用 `websites.py --gitlab` 启动，地址是 `http://gitlab.localhost:8480`。启动要几分钟，占 4 GB 内存。
- **转换**时不写 `--task`，会下载 5 GB，也就是各个任务开始时需要的文件。

<a id="which-tasks"></a>
## 有哪些任务

108 个全部都有，其中 76 个不加 `--all` 就会写出。加上 `--all` 才有的，在 `task.toml` 里有标记，成绩请分开报告：

- **20 个的判分要问大模型**（`judged_by_a_model`），会产生费用。选哪个模型，和原版一样，用环境变量 `OSWORLD_EVAL_MODEL_PROVIDER`、`OSWORLD_EVAL_MODEL_NAME` 和 `OSWORLD_EVAL_MODEL_API_KEY`；默认是 OpenAI 的 `gpt-4o`。
- **8 个要访问真实网站**（`live_site`），原版通过付费代理访问。
- **6 个的用户是一个模型**（`kind = "informed"`），会产生少量费用：它知道题目里没有说的事，[被问到才会说](../write_a_task.md#a-user-who-can-be-asked)。用哪个模型，写在[账号文件](../direct.md#when-a-product-asks-first)里。第七个是 `023`，用户每次都说同一句话。
- **2 个需要 GitLab**（`gitlab`）。

其中有四个同时属于两类。`task.toml` 里的 `kinds` 是原版自己的分类。108 个里有 14 个属于 `dynamic_environment` 或 `streaming_interaction`：有东西自己在动，或者在 agent 工作时发生变化。

<a id="what-is-the-same-and-what-is-not"></a>
## 哪些相同，哪些不同

- **桌面、句子和判分都是原版的。** 由原版自己的代码布置桌面和判分（[judge.py](../../../adapters/osworld2/judge.py)），固定在这个版本的提交上。判分中途出错就没有得分。
- **只判一次**：agent 说 `done` 或 `fail` 之后 20 秒，或者时间用完时。得分从 0 到 1，就是这次测试的奖励。判分时另外说明的内容在 `evaluation.json` 的 `results` 里；它写给作者看的日志，例如每部分得几分，在其中的 `notes` 里。
- **`069` 分四段**，判完一段，用户才说下一段。和原版一样，各段得分相加，某一段太低就不再继续。原版的 agent 在两段之间会忘掉之前的一切；这里是同一场对话。
- **有四个任务每一局都新编一个账号**（`026`、`041`、`057`、`072`）。用户说的是新账号，`task.toml` 里写的只是例子。
- **`057` 用神经网络比较图片。** 它需要的软件包（包括 PyTorch）在第一次判分时下载。
- **GitLab 在同一个容器里执行 agent 的流水线**，环境是 Alpine Linux，不管任务里写的是哪个镜像。原版为此给了它 Docker 的全部权限。
- **用时间代替步数。** 原版在 500 步后停止。这里每个任务（`069` 是每一段）有两小时。
- **模型思考时，时钟照常走。** 原版不给 agent 计时，但任务里的变化也是按时间发生的。
- **机器的密码**写在句子里，和原版的提示词一样。

<a id="tried"></a>
## 试过什么

108 个里做过一个：GPT-6.3-Astra 通过 [`examples/codex.sh`](../../../examples/codex.sh) 接入，做了 `040`（一份电子表格），用时 3.5 分钟、48 个动作，得 0.95。有一处日期，判分要求直接填写，agent 写成了结果相同的公式。我们还自己编了一个任务，分两段，每一局换一个新名字，而且必须问用户；由脚本在同一台机器上做完。测试不用这台机器，也检查这些：

```bash
uv run --with pytest pytest adapters/osworld2
```

**还没有试过**的有：全套网站、GitLab，以及 `057` 的判分。

<a id="citation"></a>
## 引用

Mengqi Yuan 等：*OSWorld 2.0: Benchmarking Computer Use Agents on Long-Horizon Real-World Tasks*，2026，arXiv 2606.29537。代码采用 Apache License 2.0。
