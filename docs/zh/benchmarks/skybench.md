<!-- translated from 23f881b80d3c -->
# SkyBench

[SkyBench](https://github.com/0xtigerclaw/skybench) 要求智能体阅读一份虚构的简历，再填写求职申请并保存草稿。
简历和表单位于同一网页的两个标签页里。计算全职工作年限时要扣除兼职时间。简历里没有内推码，
所以这一栏应留空。草稿只保存在任务服务器上，不会发给雇主。

```bash
uv run adapters/convert.py skybench --output temp/skybench
uv run tide human --task temp/skybench/job-application --seed 1
```

**选哪份简历。** 只有一个任务，种子直接传给 SkyBench 的生成器。用种子 1 练习。
按照[社区规则](https://github.com/0xtigerclaw/skybench/blob/main/CONTRIBUTING.md#add-a-result)，
用同一智能体和设置在种子 2、4、5 上各做一次，保留全部结果。把 `AGENT` 设为[要测试的智能体](../evaluation.md)。

```bash
for seed in 2 4 5; do
  uv run tide run --bench skybench --agent "$AGENT" --seed "$seed" -k 1 --job-name "skybench-$seed"
done
uv run tide report jobs/skybench-2 jobs/skybench-4 jobs/skybench-5
```

统计三份草稿里有几份全对。用 `-k 3` 则三次看到的都是同一份简历。

**评分。** SkyBench 只评第一次保存的草稿。15 项全对才通过，保存了错误的草稿也会结束任务。
只错内推码这一项得 46.7 分（满分 100），即 `progress` 为 0.467。没有保存得零分。
评测的 `results` 给出种子、是否已保存、答对的项数、是否填了内推码、得分和保存用时。

**这里的区别。** Tide 调用 `heard` 时，任务服务器启动 SkyBench 的十分钟计时。
`elapsed_s` 包括显示页面所需的时间，到保存时结束。Tide 另行计算任务用时，并检查桌面操作有无违规。
适配器不限制智能体的步数，也不生成 SkyBench 排行榜文件。这里只收录公开的求职申请任务。

**脚本检查。** 在 [Linux 桌面](../get_started.md)上运行
`uv run tide check --task temp/skybench/job-application`。键盘脚本默认 Chrome 日期控件先填月再填日。
如先填日再填月，设置 `SKYBENCH_DATE_ORDER=DMY`。

任务、提示词、生成器和[评分规则](https://github.com/0xtigerclaw/skybench/blob/main/SCORING.md)
来自 [SkyBench 贡献者](https://github.com/0xtigerclaw/skybench)（MIT 许可）。
