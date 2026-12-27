# Experiment 07 — Aimed-shot reward ablation

Aimed-shot credit is reward shaping. It pays for a shot lined up with an enemy before impact. The [reward index](index/reward.md) describes Ng, Harada and Russell’s policy-invariance result for potential-based shaping. Our bonus pays for an action and has no such guarantee. The Sutton handle is the reward hypothesis.

Hypothesis. Removing aimed-shot credit increases the share of sampled episodes with `reason=success` in fresh three-enemy rooms.

Vary only `aimed_shot_bonus` using three matched training seeds (0–2), one million steps each. Both arms use the 70/20/10 curriculum, fixed wands, contextual weights and direct projectile-hit credit. Evaluation disables all optional bonuses in both arms. Evaluate greedy and sampled actions for every checkpoint on three-enemy layouts 9100–9109, with five live starts per layout and mode.

Report sampled clears by training seed first, then greedy clears, deaths, timeouts, exits and stationary streaks. Read `reason`, `return`, and `length` in `episodes.csv` and check PPO updates in `metrics.csv`. Fire commands and mana drops measure activity. Raw projectile damage is not exposed by current evaluation telemetry.

## Initial results

| Training seed | Aimed credit on, sampled | Aimed credit off, sampled | On, greedy | Off, greedy |
| --- | ---: | ---: | ---: | ---: |
| 0 | 11/50 | 8/50 | 3/50 | 2/50 |
| 1 | 12/50 | Pending retry | 2/50 | Pending retry |
| 2 | 10/50 | 4/50 | 3/50 | 7/50 |

Across the two complete seed pairs, aimed credit scored 21/100 with sampling versus 12/100 without it. Greedy results reversed in aggregate (6/100 versus 9/100). The removal hypothesis has no support in the complete sampled pairs. The original seed-1 no-aim job (317703) timed out with no checkpoint. Retry 317725 uses the original CPU settings for a matched comparison.

Gameplay job 317724 uses checkpoint 317705, the highest available sampled clear count. It starts from the normal Forest spawn on the vanilla biome map with standard starting equipment and sampled actions. The recording stops at death or 36,000 game frames (ten game minutes). It logs position, biome and depth throughout.
