<!-- translated from 778294f6c617 -->
<h1 align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="../images/tide-dark.svg">
    <img src="../images/tide-light.svg" alt="Tide" width="340">
  </picture>
</h1>

<p align="center"><b>全面测试 Skydive agents 实时能力的框架</b></p>

<p align="center"><em>“Time and tide wait for no man.” Or agent.</em></p>

<p align="center"><a href="https://github.com/RealtimeAgents/tide"><img src="https://img.shields.io/github/stars/RealtimeAgents/tide?style=social" alt="GitHub 上的 star 数"></a></p>

<p align="center">
  <a href="https://realtimeagents.org/tide/">网站</a> ·
  <a href="https://realtimeagents.github.io/tide/zh/">文档</a> ·
  <a href="https://github.com/RealtimeAgents/Realtime-Bench">Realtime-Bench</a> ·
  <a href="https://github.com/RealtimeAgents/lighten">Lighten（我们开源的 agent）</a> ·
  <a href="https://realtimeagents.org/join/?from=tide-readme">社群</a> ·
  <a href="../../README.md">English</a>
</p>

<p align="center"><img src="../images/tide.gif" alt="浪涌上来，小鸟就往回跑；浪退下去，小鸟又追过去" width="640"></p>

想久一点，才做得对；想太久，机会就没了。**又要准又要快，这个取舍就是实时 agent 的核心。** 在 Tide 里，agent 思考的时候，世界不会停下来等它；每一句指令，既判对错，也计时。

- **Real desktops**：真人日常使用的原生 macOS 环境，复杂的窗口叠加和切换，桌面内容实时变化
- **Real interaction**：自动模拟真人和 agent 语音交互，持续追问、中途打断、随时改需求
- **Real winner**：已经接好 20+ agents 和 15+ benchmarks，把你的也接进来比一比

三端测试（macOS、Windows、Linux）、录像回放、真人试玩、完整报告，一套全有。

<p align="center"><a href="https://realtimeagents.org/tide/launch.mp4"><img src="../images/launch.jpg" alt="一分钟看懂 Tide" width="720"></a></p>

## 快速开始

让两个 agent 做同一道题，比一比：

- **[Freefall](https://github.com/walidboulanouar/freefall)**：Mac 上的开源 Skydive agent
- **[Lighten](https://github.com/RealtimeAgents/lighten)**：我们自己开源的 Skydive agent。你跟它说话，它看着屏幕，替你动鼠标和键盘，用什么模型你来选

一台 Apple 芯片的 Mac 就够，装好 [uv](https://docs.astral.sh/uv/)。用 Linux 的看[准备电脑](get_started.md)。

```bash
git clone https://github.com/RealtimeAgents/tide.git
cd tide
cp accounts.example.yaml accounts.yaml      # 用你的 ChatGPT 套餐或 API key

uv run tide setup --env mac --agent freefall
uv run tide run --agent freefall --task youtube

uv run tide setup --env mac --agent lighten
uv run tide run --agent lighten --task youtube

uv run tide report jobs/*                   # 两个 agent 排在一起比
uv run tide view jobs                       # 看录像
```

想用语音测，给能听声音的 agent 加上 `--speech`，比如 Lighten。想测别的，换个名字就行，`uv run tide list` 列出了全部。想自己上手试试，运行 `uv run tide human --task youtube`。

## 跑 Realtime-Bench 1.5

[Realtime-Bench 1.5](https://github.com/RealtimeAgents/Realtime-Bench) 是我们自己的 benchmark：15 道很长的实时任务，来自生活、工作和游戏。

```bash
git clone https://github.com/RealtimeAgents/Realtime-Bench.git
cd Realtime-Bench
uv sync                               # Tide 会一起装好
uv run tide setup --env mac --agent lighten
uv run tide run --bench realtime-bench --agent lighten
uv run tide view jobs                 # 看成绩和录像
```

想测别的 agent，换个名字就行，比如 `--agent freefall`；测你自己的，写 `--agent ./my-product`。

**想上[榜](https://realtimeagents.org/leaderboard/)？** 看[用 Tide 测你的 agent](https://realtimeagents.org/test/tide/)，五步走完。

## Real desktops

<p align="center"><img src="../images/desktop.jpg" alt="一台 Mac 桌面，开着邮件、日历、访达，YouTube 正在放真的广告" width="800"></p>

- **真的应用**：Chrome、邮件、日历、访达，都是系统里真装着的，不是模拟界面
- **真的干扰**：窗口叠着窗口，弹窗挡路，连 YouTube 的广告都得自己点跳过
- **实时变化**：做到一半，新邮件进来了，表格也被同事改了
- **统一起点**：每个 agent 都从虚拟机里一模一样的桌面开始，比起来才公平

## Real interaction

<p align="center"><img src="../images/steps.jpg" alt="十一句语音指令，每句单独判分、计时" width="800"></p>

- **连续指令**：做完一句，再说下一句，一步步往下派活，用语音或文字都行
- **中途打断**：agent 还在干活，就插话改需求
- **自动确认**：agent 停下来问“可以吗？”，Tide 替用户回答
- **分步判分**：每一句单独判对错、单独计时，不是最后只给一个总分

## Who's the real winner?

<p align="center"><img src="../images/supported.jpg" alt="Tide 支持的 agent 和 benchmark" width="800"></p>

- **录像回放**：全程录屏，画面上显示正在做哪一句，每次点击也都按时间记下来
- **详细报告**：做没做对、反应多快、稳不稳、花了多少 token 和钱
- **横向对比**：一条命令，把多个 agent 排进一张表
- **真人试玩**：同一道题你也能上，同样的时钟和打分

看[支持的所有 agent](direct.md) 和[所有 benchmark](benchmarks/README.md)。

## 接入你自己的

| 你有 | 从这里开始 |
| --- | --- |
| 一个桌面应用 | [测试自己的产品](test_your_product.md)：告诉 Tide 怎么安装、怎么启动 |
| Claude Code、Codex 或别的 MCP agent | [通过 MCP 接入](evaluation.md#connect-an-agent-through-mcp) |
| 自己写的 agent，什么语言都行 | [通过 HTTP 接入](connect_an_agent.md)，回合制、流式都支持 |
| 一道题或一套 benchmark | [写一道题](write_a_task.md)：就是一个文件夹，四个小文件 |

欢迎提 PR 🚀

## 社群

想接入自己的 agent，或者安装时卡住了？[加入我们的社群](https://realtimeagents.org/join/?from=tide-readme)来问，也可以关注 [X](https://x.com/RealtimeAIAgent)。

## 引用

[Realtime-Bench: Can Frontier Models Solve Real-time Interactive Problems?](https://arxiv.org/abs/2610.22155)

```bibtex
@misc{tang2026realtimebenchfrontiermodelssolve,
      title={Realtime-Bench: Can Frontier Models Solve Real-time Interactive Problems?},
      author={Jingyu Tang and Xu Yang and Zhehao Zhang and Zheng Wang and Qi Cheng and Haozhe Zhao and Manling Li and Wenxuan Li and Xide Xia and Jiaxin Pei},
      year={2026},
      eprint={2610.22155},
      archivePrefix={arXiv},
      primaryClass={cs.AI},
      url={https://arxiv.org/abs/2610.22155},
}
```

## 许可证

[Apache 2.0](../../LICENSE)。Tide 建立在 [Harbor](https://github.com/harbor-framework/harbor) 之上。
