# Realtime-Bench

[Realtime-Bench](https://github.com/RealtimeAgents/Realtime-Bench) is our own benchmark
([arXiv 2610.22155](https://arxiv.org/abs/2610.22155), [website and leaderboard](https://realtimeagents.org)). Each
task puts a user's request into an application that goes on changing: the same action can be right now and too late a
moment later. Tide was made for it.

It is a repository of its own and needs no adapter: it installs the version of Tide it pins.
[Set up your computer](../get_started.md#the-tasks-of-realtime-bench) shows how to set it up.

```bash
uv run tide run --bench realtime-bench --agent AGENT      # all 15, in its folder
uv run tide human --bench realtime-bench --task nibbles_level1_eat3                     # try one yourself
```

## Which tasks

Version 1.5 has 15 public tasks, five of each kind. Work and life are web applications modelled on real products under
invented names. Play is open-source desktop games under their real names, played in the browser.

| | Task | What to do |
| --- | --- | --- |
| Work | `rt_cuewright_street_wash_at_the_door_a` | Fire the street-sound cue the moment the shop door opens |
| | `rt_labelcrest_pickup_shift_rebook_a` | Rebook today's carrier pickup for the window the seller confirms, before the cutoff |
| | `rt_nightbell_origin_backup_help_a` | Page the backup on-call when the specialist declines, while the outage is live |
| | `rt_skyfold_reverse_taxi_a` | Turn the airport to the opposite runway when the tailwind gets too strong |
| | `rt_rushvale_blind_playthrough_spoiler_a` | Take a spoiler down from the live chat before the streamer looks again |
| Life | `rt_campfinch_fernbar_cue_split_a` | Take over both nights of a friend's campsite stay as each is cancelled |
| | `rt_wrenfield_two_camp_openings_a` | Enrol a child in two camp weeks as each opens, and pay before it fills |
| | `rt_hushgate_night_two_vents_a` | Bypass two open windows before the alarm's exit countdown ends |
| | `rt_hushgate_recover_workshop_exit_a` | Recover a failed arming by bypassing the stuck sensor, before leaving the house |
| | `rt_tickmoor_offer_break_a` | Buy 100 shares at or under a limit once the stock breaks out |
| Play | `frozen_bubble_level50` | Frozen Bubble: clear level 50 within 3 minutes |
| | `pingus_jungle1` | Pingus: save at least 30 of 50 within 1:40 |
| | `nibbles_level1_eat3` | Nibbles, level 1: eat 3 apples within 2 minutes |
| | `nibbles_level10_eat2` | Nibbles, level 10, a maze: eat 2 apples within 2 minutes |
| | `quadrapassel_difficulty5_clear3` | Quadrapassel at difficulty 5: clear 3 rows within 2 minutes |

Its [list of tasks](https://github.com/RealtimeAgents/Realtime-Bench/blob/main/docs/public_tasks.md) has the full wording.

## Hand in a result

[Submit](https://github.com/RealtimeAgents/Realtime-Bench/blob/main/docs/submit.md) says how a run gets onto the leaderboard. A product that works a browser by itself can also be
tested on [its website](https://realtimeagents.org/test/), with nothing to install.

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
