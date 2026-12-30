# DynaCU-Bench

[DynaCU-Bench](https://arxiv.org/abs/2606.29472) asks whether an agent notices what happens on a page between two
screenshots: a pop-up that is gone after four seconds, a server that goes red, a slide show, a game. Each task is one
web page that also judges itself. Its files come from [the authors' repository](https://github.com/19PINE-AI/aoi)
(the pages are under CC BY 4.0, the code under MIT).

```bash
uv run adapters/convert.py dynacu_bench --output temp/dynacu_bench
uv run tide human --task temp/dynacu_bench/f-m4-flash-sale     # play one yourself
uv run tide run --bench dynacu_bench --agent AGENT
```

## Which tasks

44 of the 100 dynamic tasks: 14 easy, 20 medium, 10 hard. **36 more take hearing** and are written with `--sound`: a
voicemail, a podcast, a meeting. Tide gives them only to an agent [that hears](../connect_an_agent.md#sound).
Four more are written only with `--all`, as their pages
let them pass without what they ask for:

- **D-H1** shows its answer in the answer field from the start, as the example: `e.g. $847.92`.
- **E-E2** does the same once its field appears, after 28 seconds: `e.g. 142.50`.
- **J-H1**, a platform game to survive for 30 seconds, lasts as long after one click here: the platforms rise by so many
  pixels a picture, and the page is higher than the original's.
- **E-E3** takes the freeze warning at any time, also before a sensor is cold.

Not taken are

- **Ten that need a voice** (`h-`), as the page asks and somebody has to answer aloud.
- **Six that a language model marks**, such as E-H2, a report. Only tasks that the page alone judges are taken.
- **The 50 static tasks**, the benchmark's control, where nothing moves.

## What differs from the original

| | Original | Here |
| --- | --- | --- |
| Screen | The page alone, 1280 by 720 | A desktop of 1920 by 1080 with Chrome; the page has about 1920 by 960 |
| Start | When the page is loaded | When the user has spoken |
| Time | 90, 150 or 240 s, and 15 steps | The same seconds, any number of actions |
| Judged | After each action and at the end, by the page's `getTaskResult()` | By the same function, four times a second |
| Done | When the result is right once | When it is right for 2 s, so that a 2 on the way to 25 does not count |
| Lost | Played to the end | Ends as soon as the page shows that nothing helps any more, such as `session_expired` |
| Chance | New each time | From the seed |
| Speech | The page's sentences by Microsoft's `en-US-GuyNeural`, one after another from the start | By the same voice, each when the page says it and at the page's speed |

The original catches what a page would say, as no Chrome without a desktop has a voice, and plays it by itself. Here
the page plays it: `voice.js` stands in for the browser's own speech. The sounds are made once, when the tasks are
written, by [edge-tts](https://github.com/rany2/edge-tts), which sends those public sentences to Microsoft.

In both the page runs on while the model thinks. The scores are still **not comparable with the paper's**: the tasks
are a part of its 100, and its agents get other pictures and actions.

## Good to know

All of this is the original's and is left as it is:

- **The answer is the same at every seed**, but for the ten games (`j-`), which use chance for it.
- **What there was to watch stays on the page** in 14: `c-e1`, `c-e2`, `c-e3`, `c-h1`, `c-h3`, `c-m1`, `c-m2`, `e-e2`,
  `e-m1`, `e-m2`, `f-h2`, `f-h3`, `f-m3` and `i-e2`. One look at the end is enough there.
- **An answer counts without Submit** in `b-m2`, the `c-` and the `d-` tasks and `f-m4`, there also after the sale is
  over.
- **The words and the page disagree.** `e-h1` says 5 s and the page gives 15, `f-e2` says 5 and gives 20, `j-m3` says 3
  and gives 4. `e-m2` asks for the errors of 30 s, of which there are 4, and wants all 7 of the minute.
- **`j-m3` wants the first five clicks right.** After a mistake it goes on and says "First 5 correct!", but it is lost.
- **`j-h1` says `survived_30s` for a second after a fall, too**, as it goes on counting. Here a fall ends the task.
- **`f-e3` has the file it asks for** in its list from the start, in the only shaded row.
- **`e-m1` names the server** it asks for in the title of its chart, from the start.
- **In `j-e1` moles show below their holes** all the time. The one inside its circle counts.
- **`j-h1`, `j-h3` and `j-m4` move with every frame Chrome draws**, so they are slower on a computer that is too busy.
  The words of `j-m4` also have a longer way to fall than on the original's page.

## Checked

`checked.txt` names the three tasks with scripted plays, which `uv run tide check --task temp/dynacu_bench/NAME` runs
in the sandbox: the right play must pass; a wrong one, random clicks and doing nothing must not. The right answer to each
of the 48 was also given once by a script, with clicks and keys, in the sandbox's Chrome without a desktop: all pass.

```bibtex
@article{li2026aoi,
  title   = {Agent-Computer Observation Interfaces Enable Dynamic Computer Use},
  author  = {Li, Bojie and Shi, Noah},
  journal = {arXiv preprint arXiv:2606.29472},
  year    = {2026}
}
```
