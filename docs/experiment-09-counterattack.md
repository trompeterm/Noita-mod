# Experiment 09 — Counterattack credit

Experiment 08's control remains the baseline. Use event-based shaping for a hit against a recent attacker. The [reward index](index/reward.md) describes damage and kill events as dense credit assignment signals and warns that agents can farm events when they are cheaper than the objective. The Sutton handle is the reward hypothesis.

Hypothesis. Paying for a projectile hit on a recent attacker raises sampled `reason=success` on fresh three-enemy layouts.

Keep the weighted curriculum and existing aimed-shot, projectile damage and contextual rewards. Both arms keep the stall cost disabled. The single difference is `counterattack_bonus`. It credits direct player projectile damage to the most recent identified attacker within 120 frames of a positive damage event. Bonus credit is capped per attempt. Environmental damage without an identified entity grants no credit.

Use a matched seed-0 pilot and layouts 9300–9309, five attempts per layout in each action mode. Disable evaluation bonuses. Read `reason`, `return` and `length` in `episodes.csv`, plus PPO metrics. Report deaths, exits and confinement. Firing and mana drops are activity proxies. Allow at least three matched training seeds before generalizing a reward effect. A vanilla follow-up should log depth, actual leftward displacement and movement commands alongside survival. This run tests combat response. Navigation needs its own test with layouts requiring a leftward detour.

DGX had no immediately available allocation. Both pilot arms run on CPU on `batch`, with jobs 317766 (control) and 317765 (counterattack).

## Seed-0 results

Both training jobs finished and all 200 evaluation episodes completed.

| Mode | Reward | Clears | Deaths | Timeouts | Exits | Mean return |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Sampled | Control | 13/50 | 19 | 17 | 1 | 1.96 |
| Sampled | Counterattack | 12/50 | 22 | 16 | 0 | 1.98 |
| Greedy | Control | 6/50 | 27 | 15 | 2 | 0.78 |
| Greedy | Counterattack | 12/50 | 21 | 13 | 4 | 1.92 |

The primary sampled hypothesis did not hold on seed 0. Greedy clears doubled and deaths fell by six. Greedy Fire commands averaged 194 versus 7 per episode and same-slot mana drops averaged 6.74 versus 0.44. These metrics indicate more firing activity but cannot establish hit accuracy or whether the agent hit back against the recent attacker.

Job 317769 records the counterattack checkpoint with sampled actions from the vanilla Forest spawn, standard equipment and all optional rewards disabled. It logs movement commands and actual position until death or ten game minutes.

## Vanilla recording

The [full recording](../output/exp09/gameplay/full-life.mp4) reached the ten-minute cutoff alive with 2.25/4 HP and no gold. Maximum depth was y = 149.2 in the Mines. In the first 25 game seconds, the agent issued 336 right commands and eight left commands. Over the final 280.4 game seconds, the reported position stayed at (1460.9, 129.3) despite 2,512 left and 724 right commands. This one rollout shows both a strong initial rightward tendency and a later failure to turn movement commands into an escape.
