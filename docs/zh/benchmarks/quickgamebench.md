<!-- translated from d75442946a05 -->
# QuickGameBench

[QuickGameBench](https://github.com/gstar-2026-team-project/QuickGameBench) 测的是：游戏不停地进行时，模型能不能像人一样玩简短的浏览器游戏。它有 20 个游戏，每秒 24 帧，每个不到一分钟就结束，例如接球、叠积木、盯住一个杯子。五个从没玩过这些游戏的人平均得 0.79，最好的 AI 系统得 0.61，排行榜上的其他系统都不到 0.13。

```bash
uv run adapters/convert.py quickgamebench --output temp/quickgamebench
uv run tide human --task temp/quickgamebench/circles
uv run tide run --bench quickgamebench --interaction-mode streaming --fps 24 \
  --agent AGENT
```

20 个游戏全部转换，用的是所有人都玩的那个种子。运行自己的种子不改变任何东西。

**任务。** 文字用的是原版的：先是原版 Harbor 任务的前两句话，再是人在游戏前读到的说明。网页是原版自己的播放器，放在一个框架里。任务一交给 agent，网页就开始游戏，没有菜单，也不用填名字。原版的网站会记录每一局游戏；这里关掉了这个功能，所以没有数据离开你的电脑。

**得分**由游戏自己的 `performance.js` 给出，从 0 到 1，在游戏结束时读取，它就是 `reward`。部分完成时得分有意定得很低：五波完成四波只得 0.3。得 1 才算通过，也就是达到了游戏的目标，论文称为 cleared；人在 100 局里能做到 72 局。判分结果的 `results` 里还有游戏的原始分和里程碑。`task.toml` 里的 `people_performance` 是那五个人的平均分。只有第一局游戏算数：重新加载网页，这一局就结束。

**与原版有什么不同**

| | 原版 | 这里 |
| --- | --- | --- |
| agent 看到什么 | 游戏的 768 × 768 像素，每一帧都有 | 1920 × 1080 的桌面，游戏在正中，保持原来的大小。通过 MCP 时画面是 1280 × 720，所以游戏宽 512 像素 |
| 怎样操作 | 把按键和鼠标操作发给游戏的服务器 | 按桌面上的按键，移动桌面上的鼠标。agent 会得知游戏接受哪些按键 |
| 电脑慢的时候 | 游戏变慢，迟到的帧会计数 | 游戏跟着时钟走，跳过一些画面。`results` 里的 `late_frames` 用同样的方法计数 |

因此，与论文的得分比较时要谨慎：游戏、时钟和判分相同，操作游戏的途径不同。请先看 `late_frames`：迟到的帧大约不超过 2% 时，原版才承认一次运行是实时的；一个游戏最多有 1440 帧。

回合制的 agent 每次决策看到一帧。流式更接近原版，因为原版的 agent 能收到每一帧。

**检查过什么。** 我们在沙箱里试玩过 Clear Two（`checked.txt`）：什么都不做和随机操作都不通过；让原版自己的求解程序看 Tide 的画面、按 Tide 的按键，它能达到目标。在 Circles 里，电脑负担过重时，这个求解程序拿到五个音符中的四个；只点击、不拖动，拿到两个。20 个游戏都打开过，按自己的帧率运行了几秒，没有向其他电脑请求任何东西。原版的 `replays/website` 里有四份整局游戏的记录，它们在这里的得分与在原版中相同。

原版采用 CC BY 4.0，其中来自他人的部分各有自己的许可证。

```bibtex
@misc{quickgamebench2026,
  title = {QuickGameBench: Benchmarking AI Systems That See, Think, and Act in Realtime},
  author = {Hui Kang Tong and Thinh Nguyen and others},
  year = {2026}, eprint = {2612.40075}, archivePrefix = {arXiv},
}
```
