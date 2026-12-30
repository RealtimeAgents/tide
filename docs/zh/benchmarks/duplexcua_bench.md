<!-- translated from e4926e91e425 -->
# DuplexCUA-Bench

agent 工作的时候，用户会开口：改变目标、补充要求、叫停，或者跟别人说话。这里用的是这个基准的 Web 部分（[arXiv 2612.32416](https://arxiv.org/abs/2612.32416)，[代码](https://github.com/cybopal/full-duplex-cua-bench)，Apache-2.0）：十五个真实的应用，例如 Gitea、Nextcloud 和一个网上商店，都在你自己的电脑上运行，每个任务开始前都会恢复原状。

**试过的情况。** 我们让 Codex（GPT-6.3 Astra，通过 MCP 接入）在 Gitea 和邮件应用里做了 12 道题，每种类型一道，各做一次，全部通过。另外十三个应用还没有试过。我们还用脚本在 Tide 的沙箱里试过，用的是一个虚构的应用和三道虚构的题：正确的做法通过；什么都不做、随机点击、不理会用户的第二句话，都失败。

## 自己试一个

你需要一台 amd64 的 Linux 电脑，装有 Docker Engine 28，以及 2.24.4 或更新的 Docker Compose；还要约 45 GB 磁盘，并且[装好 Tide](../get_started.md#what-you-need)。所有命令都在 Tide 的文件夹里运行。

1. 用你的 Hugging Face 账号打开[数据集的页面](https://huggingface.co/datasets/cybopal/full-duplex-cua-bench)，接受它的条款。条款禁止把题目转给别人，这里生成的任务文件夹也受此约束。
2. 在这台电脑上登录，然后下载题目（0.8 GB）和应用（9 GB）：

   ```bash
   duplexcua() { uvx --from git+https://github.com/cybopal/full-duplex-cua-bench@383905fba2af53d6c7e7eafc1a9ca9c95035e417 duplexcua "$@"; }

   uvx --from huggingface_hub hf auth login
   duplexcua fetch --suite web
   duplexcua env pull web
   ```

3. 启动你要做的任务所用的应用。十五个全部启动，约占 11 GB 内存。

   ```bash
   duplexcua env up web --apps gitea,mail
   duplexcua env status web                 # 每一个都应当是 "ready"
   ```

   第一次启动会把所有镜像加载到 Docker 里，限时五分钟。如果它提示 `docker image load` 没有完成，请自己加载：在软件包的文件夹里运行 `docker image load -i images.tar`，然后重新启动。

4. 生成任务文件夹，做其中两个。命令会打印一个网址，在打开的页面上按 Start。在第二个任务里，你会中途改变主意。

   ```bash
   uv run adapters/convert.py duplexcua_bench --output temp/duplexcua_bench
   uv run tide human --task temp/duplexcua_bench/gitea-01-a-control
   uv run tide human --task temp/duplexcua_bench/mail-01-a-correction
   ```

5. 让 agent 来做；全部做完后，关闭这些应用：

   ```bash
   uv run tide run --task temp/duplexcua_bench/mail-01-a-correction --agent $AGENT
   duplexcua env down web
   ```

如果你用 `DUPLEXCUA_DATA` 或 `DUPLEXCUA_ENV_DIR` 把文件放在别处，运行 Tide 时也要设置它们。

一个应用同一时间只能给一个任务使用。第二个任务会等它，等满八分钟就中断作废，所以只能并行运行使用不同应用的任务。Mac 和住在机器里的 agent 都连不上这些应用。

## 有哪些任务

421 个中的 367 个，每个都有英语和普通话两种（`--language zh`）。`task.toml` 的 `origin` 写有类型。

| 类型 | 任务数 | |
| --- | ---: | --- |
| `control` | 111 | 一个请求 |
| `disfl`、`selfcorr`、`pause` | 24、16、20 | 一个请求，带有说话时的口误。停顿本身写成文字后就没有了 |
| `correction`、`append`、`undo`、`switch`、`insert` | 30、30、15、15、15 | 目标中途改变 |
| `stop` | 30 | agent 必须就此停手 |
| `backchannel`、`distractor` | 31、30 | “嗯嗯”之类的应声，或者跟别人说的话；agent 只能从文字本身看出来 |
| `ask` | 0（共 24 个） | 未收录：agent 要出声回答，再由语言模型评判 |
| `background` | 0（共 30 个） | 未收录：背景里有另一个人的声音，写成文字就会变成用户说的 |

## 任务怎样进行，怎样判分

这些工作由基准自己的软件包完成，它的运行环境由 uv 建立。`server.py` 重置应用，替用户登录，然后观察网页和应用，等到这道题规定的时刻让用户开口；最后运行题目的检查，再按题目类型套用规则。任务只有通过和不通过两种结果。判分结果的 `results` 里有两项：`adjustment` 表示 agent 是否跟上了改变后的目标；`undecided` 表示规则无法判断，与原版一样算不通过。整个判分不使用语言模型。

用户还没有开口，agent 就已经结束，或者始终没有做到那一步，都算失败，与原版相同。

## 有什么不同

**这里的得分不能与论文表格里的比较。**

| | 论文 | 这里 |
| --- | --- | --- |
| 用户 | 说话，用的是录音 | 打字。内容相同，但 agent 一次就收到整句话 |
| agent 看到什么 | 大多数测试里是文字形式的网页 | 屏幕，1920 × 1080，而不是 1280 × 800 |
| 怎样操作 | 用浏览器工具 | 用鼠标和键盘。交给规则时，这些操作会写成工具调用 |
| agent 事先知道什么 | 自己为谁工作，在哪个应用里 | 只有请求本身 |
| 用户什么时候开口 | 有些题目是在 agent 调用若干次之后，查看和等待也算在内 | 在同样多次的点击、按键和填写之后；查看在这里不算调用，所以更晚 |
| 时限 | 整道题多数是 180 秒，最长 360 秒 | 相同，但用户开口后重新计时 |
| 到了时限 | 算失败，叫停的题除外 | 按当时的状态判分，因为不是每个 agent 都会说自己做完了 |
| 沉默 | 如果 agent 只说不做，用户会提醒它，最多三次 | 没有人提醒，也不测量自主性 |
| 响应时间 | 测量；规则无法判断时使用语言模型 | 不测量 |

叫停之后，agent 可以按 Escape 键，或者点 Cancel 之类的按钮，最多三次，与原版相同。agent 收到用户的话之前已经决定的动作不算它的错，但叫停例外：只要用户想阻止的改动发生了，即使是在话已说出、带来这句话的画面还没到的时候，这道题也不通过。另外，叫停之后如果有窗口盖在网页上，原版允许 agent 关掉它，这里则算作继续操作。

**日期有影响。** 商店的优惠券到 2027 年底失效，有四个任务也随之失效。日历任务 `nextcloud-09` 和 `-10` 的日期在 2027 年 4 月，所以离那时越远，要翻的页就越多。

```bibtex
@misc{pan_duplexcua_bench,
  title         = {{DuplexCUA-Bench}: Benchmarking Full-Duplex Voice Agents for Computer Use},
  author        = {Pan, Jingduo and Yang, Kaidi and Wang, Junfang and Song, Xinxin and
                   Shi, Yinan and Wang, Xiangyu and Jueluo, Yawei and Cheng, Yuxiao and Yang, Zhao},
  year          = {2026},
  eprint        = {2612.32416},
  archivePrefix = {arXiv},
  primaryClass  = {cs.AI},
  url           = {https://arxiv.org/abs/2612.32416}
}
```
