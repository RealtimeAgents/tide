<!-- translated from b9dbcde5f3ed -->
# 其他基准的任务

适配器把一个知名基准的任务转换成 Tide 的[任务文件夹](../write_a_task.md)。转换之后，通过 MCP 或 HTTP 接入的 agent、成品应用和真人都能做这些任务：计时、录像和记录由 Tide 负责，判分用基准自己的方法。

```bash
uv run adapters/convert.py dynacu_bench --output temp/dynacu_bench
uv run tide human --task temp/dynacu_bench/f-m4-flash-sale      # 自己试一个
```

`--list` 列出一个基准的任务名，`--task NAME` 只转换一个任务。有些任务默认不转换，要用 `--all` 或 `--sound` 加上；每个基准都有自己的一页，写明是哪些任务、为什么。那一页还说明与原版有什么不同，由此可知得分能不能比较。

本仓库不含任何基准的内容。`convert.py` 从作者那里下载固定的版本，放在 `~/.cache/tide/adapters`。

我们自己的基准 [Realtime-Bench](../our_benchmarks/realtime_bench.md) 不需要这些步骤。

**怎样操作由 agent 决定。** Tide 给它屏幕、鼠标和键盘，不规定用法：它可以一次发送一个动作，也可以发送[一整串动作](../evaluation.md#several-actions-in-one-turn)；动作之后[十分之一秒](../evaluation.md#pace-of-task-folders)，下一帧就到了。自己会看屏幕、会操作的产品，则[直接在任务所在的机器上运行](../direct.md)。

## 有哪些基准

| 基准 | 任务数 | 测什么 | 试一个 |
| --- | --- | --- | --- |
| [Gym-Anything-RT](gym_anything_rt.md) | 198 | 小游戏，玩家思考时游戏照常进行 | `gym_anything_rt`，`ballast-lantern-d1` |
| [DynaCU-Bench](dynacu_bench.md) | 44 | 会自己变化的网页 | `dynacu_bench`，`f-m4-flash-sale` |
| [GameDojo](gamedojo.md) | 216 | 用键盘和鼠标打 Boss 战 | `gamedojo`，`terraria-king-slime-easy` |
| [GameWorld](gameworld.md) | 129 | 浏览器游戏，按游戏自己的状态判分 | `gameworld`，`flappy-bird-1` |
| [QuickGameBench](quickgamebench.md) | 20 | 不到一分钟的游戏，人玩得很好 | `quickgamebench`，`clear-two` |
| [Skydive-Arena](skydive_arena.md) | 6 | 五级阶梯式关卡，例如盯住一个杯子 | `skydive_arena`，`skydive-cups` |
| [WebGames](webgames.md) | 24 | 要抓准时机的小挑战 | `webgames`，`patience-easy` |
| [DuplexCUA-Bench](duplexcua_bench.md) | 367 | agent 工作时，用户会开口说话 | 见该页：需要账号和 Docker |
| [MiniWoB++](miniwob.md) | 127 | 小表单和按钮，有倒计时 | `miniwob`，`button-delay` |
| [SkyBench](skybench.md) | 1 | 读简历，填写求职申请并保存草稿 | `skybench`，`job-application` |
| [OS-Omni](os_omni.md)，Web 部分 | 45 | 耗时较长的日常工作；没有东西会自己变化 | `os_omni`，见该页 |
| [OS-Omni](os_omni_linux.md)，Linux 部分 | 45 | 同上，使用 GIMP、Blender、LibreOffice、Thunderbird 等软件 | 在虚拟机里：见该页 |
| [OS-Omni](os_omni_windows.md)，Windows | 1 | 48 个任务中的一个：记事本里的一个文件，外加三个文件 | 在 Tide 的 Windows 上：见该页 |
| [OSWorld](osworld.md) | 310 | Ubuntu 桌面上的日常工作；没有东西会自己变化 | 在虚拟机里：见该页 |
| [OSWorld 2.1](osworld2.md) | 76 | 同样的桌面上，一做几个小时的工作；有些任务在 agent 工作时会发生变化 | 在虚拟机里，要先登录才能下载：见该页 |
| [macOSWorld](macosworld.md) | 82 | Mac 上的日常工作：设置、备忘录、文件 | 在 Mac 上：见该页 |
| [MacArena](macarena.md) | 19 | 同上，还用到“自动操作”和“通讯录” | 在 Mac 上：见该页 |
| [MacAgentBench](macagentbench.md) | 62 | 同上，其中很多用命令行就能完成 | 在 Mac 上：见该页 |

任务数是默认转换的数量。最后一列依次是基准名和任务名，填进本页开头的两条命令即可。**我们没有试过每一个任务。** 适配器文件夹里的 `checked.txt` 列出了用脚本试玩过的任务，正确和错误的做法都试过。

## 模型做得怎么样

2026 年 12 月 29 日，我们让 Codex（GPT-6.3 Astra，通过 MCP 接入）做了这些任务，每个任务一次（QuickGameBench 三次）。没有做完全部任务的基准，大多是随机抽取任务；在 Mac 上，做的是那台机器能做的任务，也就是比较容易的那些。因此，这些数字只说明任务在这里能正常运行，不是排行榜。

| 基准 | 做了多少 | 结果 |
| --- | --- | --- |
| QuickGameBench | 全部 20 个 | 平均 0.116；它的排行榜上，同一个模型在这些游戏上是 0.105 |
| DynaCU-Bench | 全部 44 个 | 通过 43 个；`--sound` 的 36 个全部通过 |
| GameDojo | 从 108 场战斗中随机抽取 12 场，easy 和 normal 各一次 | easy：赢 8 场，打掉 Boss 81% 的血量；normal：一场没赢，打掉 26% |
| Gym-Anything-RT | 99 个游戏中的 21 个，难度 1 和 5 各一次 | 分别通过 12 个和 2 个；论文中 GPT-6 Astra 在难度 5 下是 8% 到 9% |
| GameWorld | 129 个中的 22 个 | 通过 18 个 |
| Skydive-Arena | 全部 6 个 | 平均 560 分，满分 1000；`--sound` 的 7 个平均 472 分 |
| WebGames | 全部 24 个 | 通过 23 个 |
| MiniWoB++ | 全部 127 个 | 通过 115 个 |
| DuplexCUA-Bench | 367 个中的 12 个 | 通过 12 个 |
| OS-Omni，Web 和 Linux | 全部 90 个 | 通过 88 个 |
| OSWorld | 310 个中的 85 个 | 通过 75 个，平均 0.894 |
| macOSWorld | 全部 82 个 | 通过 81 个 |
| MacArena | 全部 19 个 | 通过 17 个 |
| MacAgentBench | 62 个中的 59 个 | 通过 58 个 |

## 添加一个基准

在 [`adapters/`](../../../adapters) 里建一个文件夹，放一个 `adapter.py`。其中的 `SOURCES` 写明原版从哪里下载，`tasks()` 为每个任务产出一个 `TaskFolder`。两者用到的类都在 [`kit.py`](../../../adapters/kit.py) 里，[`dynacu_bench/adapter.py`](../../../adapters/dynacu_bench/adapter.py) 是一个简短的例子。`convert.py` 负责下载、写出文件夹，再让 Tide 把每个文件夹加载一遍。

- **用原版自己的判分**，包括它的代码和文字。两者都不要凭记忆重写。
- **让世界先等着**，用户说完话再开始，之后就不再停。如果网页一打开就自己开始，可以用 [`held_page.py`](../../../adapters/held_page.py) 让它等待。
- **用[脚本试玩](../write_a_task.md#scripted-plays)检查一些任务**：什么都不做必须失败，正确的做法必须通过，容易犯的错误必须失败。
- **在这里写一页**，名字与文件夹相同：测什么，没有收录什么，有什么不同，怎样运行，应当引用谁。
