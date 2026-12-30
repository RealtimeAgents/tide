<!-- translated from 5166d318f3a0 -->
# Realtime-Bench

[Realtime-Bench](https://github.com/RealtimeAgents/Realtime-Bench) 是我们自己的基准（[arXiv 2610.22155](https://arxiv.org/abs/2610.22155)，[网站与排行榜](https://realtimeagents.org)）。每个任务都把用户的一个请求放进一个不断变化的应用里：同一个动作，现在做是对的，晚一点就来不及了。Tide 最初就是为它做的。

它有自己的仓库，不需要适配器，会自动安装它指定的 Tide 版本。安装方法见[准备电脑](../get_started.md#the-tasks-of-realtime-bench)。

```bash
uv run tide run --bench realtime-bench --agent AGENT      # 全部 15 个，在它的文件夹里运行
uv run tide human --bench realtime-bench --task nibbles_level1_eat3                     # 自己试一个
```

## 有哪些任务

1.5 版有 15 个公开任务，分三类，每类五个。“工作”和“生活”是网页应用，仿照真实产品制作，名字是虚构的。“游戏”是开源的桌面游戏，用的是真名，在浏览器里玩。

| | 任务 | 要做什么 |
| --- | --- | --- |
| 工作 | `rt_cuewright_street_wash_at_the_door_a` | 店门打开的那一刻，放出街道环境声 |
| | `rt_labelcrest_pickup_shift_rebook_a` | 在截止时间之前，把今天的上门取件改约到卖家确认的时段 |
| | `rt_nightbell_origin_backup_help_a` | 故障还在持续、专家拒绝处理时，呼叫备班人员 |
| | `rt_skyfold_reverse_taxi_a` | 顺风过大时，把机场切换到相反方向的跑道 |
| | `rt_rushvale_blind_playthrough_spoiler_a` | 主播下次看弹幕之前，删掉剧透 |
| 生活 | `rt_campfinch_fernbar_cue_split_a` | 朋友的营地预订分两晚取消，每取消一晚就接手一晚 |
| | `rt_wrenfield_two_camp_openings_a` | 两周夏令营先后开放报名，逐一给孩子报上，并在满员前付款 |
| | `rt_hushgate_night_two_vents_a` | 警报的离家倒计时结束前，忽略两扇开着通风的窗 |
| | `rt_hushgate_recover_workshop_exit_a` | 布防失败后，忽略卡住的传感器，在出门前重新布防 |
| | `rt_tickmoor_offer_break_a` | 股票突破后，以不高于限价的价格买入 100 股 |
| 游戏 | `frozen_bubble_level50` | Frozen Bubble：3 分钟内清空第 50 关 |
| | `pingus_jungle1` | Pingus：1 分 40 秒内救出 50 只中的至少 30 只 |
| | `nibbles_level1_eat3` | Nibbles 第 1 关：2 分钟内吃到 3 个苹果 |
| | `nibbles_level10_eat2` | Nibbles 第 10 关（迷宫）：2 分钟内吃到 2 个苹果 |
| | `quadrapassel_difficulty5_clear3` | Quadrapassel 难度 5：2 分钟内消除 3 行 |

完整的描述见它的[任务列表](https://github.com/RealtimeAgents/Realtime-Bench/blob/main/docs/public_tasks.md)。

## 提交成绩

怎样把一次运行放上排行榜，见 [Submit](https://github.com/RealtimeAgents/Realtime-Bench/blob/main/docs/submit.md)。能自己操作浏览器的产品，也可以直接在[测试网站](https://realtimeagents.org/test/)上测，什么都不用装。

```bibtex
@misc{tang2026realtimebenchfrontiermodelssolve,
  title         = {Realtime-Bench: Can Frontier Models Solve Real-time Interactive Problems?},
  author        = {Jingyu Tang and Xu Yang and Zhehao Zhang and Zheng Wang and Qi Cheng and Haozhe Zhao and Manling Li and Wenxuan Li and Xide Xia and Jiaxin Pei},
  year          = {2026},
  eprint        = {2610.22155},
  archivePrefix = {arXiv},
  primaryClass  = {cs.AI},
  url           = {https://arxiv.org/abs/2610.22155}
}
```
