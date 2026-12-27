# Experiment 08 — Repositioning under combat pressure

The Experiment 07 vanilla rollout entered the Mines and died after 35.7 game seconds near the entrance. The matched reward ablation favored keeping aimed-shot credit in all three sampled seed pairs (33/150 versus 18/150).

Use a state-dependent per-frame cost, a form of dense reward shaping. The [reward index](index/reward.md) describes per-step costs and distinguishes them from potential-based shaping, which can preserve policy rankings under the conditions of Ng, Harada and Russell (1999). The Sutton handle is the reward hypothesis. Staying still and firing effectively can be useful, so measure clears and exits as well as stalls.

Hypothesis. Penalizing a prolonged stay in a small area while enemies are nearby reduces stalls and increases sampled `reason=success` on fresh three-enemy layouts.

Start an anchor when an enemy is nearby. Staying within 12 pixels for 60 game frames incurs a small cost per frame until the player leaves that radius or enemies are out of range. The only difference between arms is `combat_stall_penalty`. Keep the 70/20/10 curriculum, fixed loadout, aimed-shot, hit and contextual bonuses in both arms. This experiment changes skills combat rewards. Vanilla Mines is a transfer test.

Compare greedy and sampled evaluation on fresh layouts 9200–9209, five starts each. Disable all shaping bonuses during evaluation. Read `reason`, `return` and `length` in `episodes.csv` and verify the PPO updates in `metrics.csv`. Report time confined to a small area, room exits, and firing activity alongside clears. A training seed is a pilot. A reward claim requires at least three matched training seeds.

Seed-0 pilot jobs on Rosie are 317734 (control) and 317733 (stall cost). Both request one GPU for PPO and use the same fast headless game mode. The launcher checks CUDA availability before training. Preserve the sampled action mode for the follow-up vanilla run, with a ten-game-minute or death cutoff.

Both GPU jobs failed the CUDA preflight before training. The replacement pilot uses CPU for both arms, 317736 (control) and 317737 (stall cost), with the same training and evaluation plan.

## Seed-0 results

Both CPU runs finished one million steps and logged 222 PPO updates each. All 200 held-out episodes completed.

| Reward | Action selection | Clears | Deaths | Timeouts | Exits | Median longest confinement | Max longest confinement |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Control | Sampled | 18/50 | 19 | 9 | 4 | 21 | 95 |
| Stall cost | Sampled | 11/50 | 20 | 11 | 8 | 31.5 | 70 |
| Control | Greedy | 5/50 | 28 | 14 | 3 | 34 | 814 |
| Stall cost | Greedy | 7/50 | 24 | 14 | 5 | 50 | 573 |

Confinement is measured in decisions and includes time without an enemy nearby. The cost reduced the longest observed streak in both modes, but the typical streak grew. The primary sampled result fell from 36% to 22%, with twice as many exits and two more timeouts. Sampled Fire commands averaged 111.0 versus 115.4, which cannot establish hit accuracy. This pilot gives no reason to adopt the stall cost.

Vanilla recordings use both checkpoints, sampled actions, the same world seed, standard starter equipment and no evaluation bonuses. Jobs 317762 (control) and 317761 (stall cost) stop at death or ten game minutes.

The [control recording](../output/exp08/gameplay-control/full-life.mp4) ran through death at frame 4967 (82.8 game seconds). The agent reached the Mines, recorded a maximum y of 518.1, and collected 10 gold. Experiment 07 reached y = 150.1 and died after 35.7 seconds on the same world seed. Each checkpoint has one vanilla rollout.
