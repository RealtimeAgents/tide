# SkyBench

[SkyBench](https://github.com/0xtigerclaw/skybench) asks an agent to read a fictional CV and save a
job application. The CV and the form are on two tabs of the same page. One field asks for years of
full-time work, excluding a part-time job. Another asks for a referral code the CV never gives.
The draft stays on the task server. Nothing goes to an employer.

```bash
uv run adapters/convert.py skybench --output temp/skybench
uv run tide human --task temp/skybench/job-application --seed 1
```

**Which CV.** One task, with the seed passed to SkyBench's generator. Use 1 for practice. To follow
the [community protocol](https://github.com/0xtigerclaw/skybench/blob/main/CONTRIBUTING.md#add-a-result),
use the same agent and settings for one attempt on each of 2, 4 and 5. Keep every outcome.
Set `AGENT` to [the agent to run](../evaluation.md).

```bash
for seed in 2 4 5; do
  uv run tide run --bench skybench --agent "$AGENT" --seed "$seed" -k 1 --job-name "skybench-$seed"
done
uv run tide report jobs/skybench-2 jobs/skybench-4 jobs/skybench-5
```

Count correct drafts out of three. With `-k 3` the three attempts would see the same CV.

**The score.** SkyBench grades the first saved draft. All 15 fields must be right to pass. A wrong
save ends the task too. Leaving just the referral code wrong earns 46.7 out of 100, or 0.467 in
`progress`. No save earns zero. The evaluation's `results` gives the seed, whether a draft was saved,
how many fields were right, whether the referral was filled, the score and the seconds to save.

**What differs.** The task server starts SkyBench's ten-minute clock when Tide calls `heard`. Its
`elapsed_s` includes the time to reveal the page and stops at the save. Tide measures its own task
time and checks for desktop faults. The adapter does not enforce an agent's step budget or write
SkyBench leaderboard files. It covers only the public job application.

**Scripted checks.** On a [Linux desktop](../get_started.md), run
`uv run tide check --task temp/skybench/job-application`. The keyboard plays assume Chrome's
month-first date control. For day-first dates set `SKYBENCH_DATE_ORDER=DMY`.

Credit the [SkyBench contributors](https://github.com/0xtigerclaw/skybench) for the task, prompt,
generator and [scoring](https://github.com/0xtigerclaw/skybench/blob/main/SCORING.md) (MIT).
