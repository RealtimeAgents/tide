<h1 align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/tide-dark.svg">
    <img src="docs/images/tide-light.svg" alt="Tide" width="340">
  </picture>
</h1>

<p align="center"><b>The all-in-one framework for testing Skydive agents in real time</b></p>

<p align="center"><em>“Time and tide wait for no man.” Or agent.</em></p>

<p align="center"><a href="https://github.com/RealtimeAgents/tide"><img src="https://img.shields.io/github/stars/RealtimeAgents/tide?style=social" alt="Stars on GitHub"></a></p>

<p align="center">
  <a href="https://realtimeagents.org/tide/">Website</a> ·
  <a href="https://realtimeagents.github.io/tide/">Documentation</a> ·
  <a href="https://github.com/RealtimeAgents/Realtime-Bench">Realtime-Bench</a> ·
  <a href="https://github.com/RealtimeAgents/lighten">Lighten, our open-source agent</a> ·
  <a href="https://realtimeagents.org/join/?from=tide-readme">Community</a> ·
  <a href="docs/zh/README.md">简体中文</a>
</p>

<p align="center"><img src="docs/images/tide.gif" alt="A small bird runs from a wave as it comes in, and after it as it goes out" width="640"></p>

Think longer, and you get it right. Think too long, and the moment is gone. **That trade-off is the heart of real-time agents.** In Tide, the world keeps moving while the agent thinks, and every request is both graded and timed.

- **Real desktops**: native macOS desktops with overlapping windows, constant app switching, and content changing in real time
- **Real interaction**: automated voice tests that keep following up, interrupt mid-task, and change requests on the fly
- **Real winner**: 20+ agents and 15+ benchmarks already supported. Add yours and compare

Cross-platform testing (macOS, Windows, Linux), video replays, human play mode, and detailed reports, all included.

<p align="center"><a href="https://realtimeagents.org/tide/launch.mp4"><img src="docs/images/launch.jpg" alt="Tide in one minute" width="720"></a></p>

## Quick start

Test two agents on the same task and compare them:

- **[Freefall](https://github.com/walidboulanouar/freefall)**, an open-source Skydive agent for the Mac
- **[Lighten](https://github.com/RealtimeAgents/lighten)**, our own open-source Skydive agent: you talk to it, and it looks at your screen and works your mouse and keyboard, with any model you choose

You need a Mac with Apple silicon and [uv](https://docs.astral.sh/uv/). On Linux, see [Set up your computer](docs/get_started.md).

```bash
git clone https://github.com/RealtimeAgents/tide.git
cd tide
cp accounts.example.yaml accounts.yaml      # your ChatGPT plan or an API key

uv run tide setup --env mac --agent freefall
uv run tide run --agent freefall --task youtube

uv run tide setup --env mac --agent lighten
uv run tide run --agent lighten --task youtube

uv run tide report jobs/*                   # both agents side by side
uv run tide view jobs                       # watch the replays
```

To speak the requests aloud, add `--speech` for an agent that listens, such as Lighten. To test another agent, change the name: `uv run tide list` shows them all. To play the task yourself, run `uv run tide human --task youtube`.

## Run Realtime-Bench 1.5

[Realtime-Bench 1.5](https://github.com/RealtimeAgents/Realtime-Bench) is our own benchmark: 15 long real-time tasks from life, work, and games.

```bash
git clone https://github.com/RealtimeAgents/Realtime-Bench.git
cd Realtime-Bench
uv sync                               # Tide comes with it
uv run tide setup --env mac --agent lighten
uv run tide run --bench realtime-bench --agent lighten
uv run tide view jobs                 # the scores and the replays
```

Change the name to test another agent, such as `--agent freefall`, or `--agent ./my-product` for your own.

**Want a spot on the [leaderboard](https://realtimeagents.org/leaderboard/)?** [Test your agent with Tide](https://realtimeagents.org/test/tide/) takes you there in five steps.

## Real desktops

<p align="center"><img src="docs/images/desktop.jpg" alt="A Mac desktop with Mail, Calendar, Finder and a real YouTube ad" width="800"></p>

- **Real apps**: Chrome, Mail, Calendar, and Finder, actually installed, not mocked up
- **Real distractions**: overlapping windows, pop-ups in the way, even YouTube ads the agent has to skip
- **Live changes**: halfway through a task, a new email lands or a teammate edits the spreadsheet
- **Same starting point**: every agent gets an identical desktop in a VM, so the comparison is fair

## Real interaction

<p align="center"><img src="docs/images/steps.jpg" alt="Eleven spoken requests, each graded and timed" width="800"></p>

- **Follow-ups**: as soon as one request is done, the next one comes, by voice or by text
- **Interruptions**: Tide cuts in while the agent is still working and changes the request
- **Confirmations**: when the agent stops to ask for permission, Tide answers for the user
- **Step-by-step scoring**: every request is graded and timed on its own, not just one final score

## Who's the real winner?

<p align="center"><img src="docs/images/supported.jpg" alt="The agents and benchmarks Tide supports" width="800"></p>

- **Video replays**: a full screen recording that shows the current request, with every click logged by time
- **Detailed reports**: pass or fail, reaction time, consistency, tokens, and cost
- **Side-by-side comparison**: one command puts all your agents in one table
- **Human play mode**: play the same task yourself, with the same clock and the same scoring

See [all agents](docs/direct.md) and [all benchmarks](docs/benchmarks/README.md).

## Add your own

| You have | Start here |
| --- | --- |
| A desktop app | [Test your own product](docs/test_your_product.md): tell Tide how to install and launch it |
| Claude Code, Codex, or another MCP agent | [Connect it through MCP](docs/evaluation.md#connect-an-agent-through-mcp) |
| An agent you wrote, in any language | [Connect it over HTTP](docs/connect_an_agent.md), turn-based or streaming |
| A task or a benchmark | [Write a task](docs/write_a_task.md): it is a folder of four small files |

PRs welcome 🚀

## Community

Connecting your own agent, or stuck on setup? [Join our community](https://realtimeagents.org/join/?from=tide-readme). You can also find us on [X](https://x.com/RealtimeAIAgent).

## Citation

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

## License

[Apache 2.0](LICENSE). Tide is built on [Harbor](https://github.com/harbor-framework/harbor).
