# Experiment 06 — Sampled actions in held-out combat

Sampling actions from a learned policy is the action-selection method PPO uses during rollout collection. This tests the actor–critic distinction between a stochastic policy and a policy that always selects its most probable actions. See [Sutton’s actor–critic notes](index/sutton.md).

Hypothesis. Sampling raises the share of episodes with `reason=success` in three-enemy layouts for the weighted checkpoint.

Compare greedy and sampled actions on each Experiment 05 checkpoint (317678 and 317679). Use ten previously held-out layouts (9000–9009), five live starts per layout and mode, and the same fixed loadout and evaluation rewards. This is a diagnostic on layouts already used as a benchmark. The checkpoints share one training seed. Require at least three matched training seeds to generalize any finding about rewards.

Read `reason`, `return`, and `length` from `episodes.csv`. Compare clears by layout first, then deaths, timeouts, room exits and longest unchanged-position streak. The four jobs write to `output/runs/*-exp06-*`.

## Results

All 200 episodes completed. Each condition used five attempts on each of ten three-enemy layouts.

| Checkpoint | Actions | Clears | Deaths | Timeouts | Exits | Mean return | Median decisions |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Equal split | Greedy | 11/50 | 29 | 9 | 1 | 1.73 | 228.5 |
| Equal split | Sampled | 9/50 | 29 | 6 | 6 | 1.60 | 202.5 |
| 70/20/10 | Greedy | 8/50 | 32 | 7 | 3 | 1.30 | 237 |
| 70/20/10 | Sampled | 22/50 | 18 | 8 | 2 | 2.78 | 186.5 |

The hypothesis held for the weighted checkpoint on these layouts. Sampling raised clears from 16% to 44% and reduced deaths by 14. It cleared nine layouts at least once, up from five. Sampling reduced clears by two for the equal-split checkpoint.

The longest unchanged-position streak fell from 460 to 7 decisions for the equal-split checkpoint and from 493 to 7 for the weighted checkpoint. This measures exact position repeats and can miss small movements inside a confined area. Weighted mean Fire commands rose from 35.8 to 85.0 per episode and same-slot mana drops from 2.4 to 4.3. These are activity measures. The evaluation did not measure hit accuracy or isolate the cause of the improvement.

The next reward ablation can hold the 70/20/10 curriculum fixed and remove aimed-shot credit in one arm. Evaluate each checkpoint under both action-selection modes and measure clears and player projectile damage on fresh layouts. Use multiple matched training seeds to test whether the reward itself helps.
