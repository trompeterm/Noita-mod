# Experiment 10 — Reward for completing a mirrored detour

Experiment 09's vanilla run strongly favored right before reaching a nook. It later tried left repeatedly without moving. This drill starts on a steel shelf with the exit below the start. The only opening is a side shaft. Reaching the exit therefore requires moving away from it horizontally before coming back. Each layout has a reflected version. Training varies shelf height, shaft width, starting column and floor depth.

The [reward index](index/reward.md) contrasts dense distance progress and sparse terminal success. HER on Fetch robotics is an example of sparse success working in a different setting. This pilot uses PPO on Noita, without HER. The Sutton handle is the reward hypothesis. The [curriculum index](index/curriculum.md) motivates evaluating on unseen layouts.

Hypothesis. Removing straight-line distance shaping improves sampled `reason=success` on unseen detours across both directions.

Both arms train from scratch on the same sampled detour curriculum for one million steps. Vary only `exit_only_reward`, which controls the existing distance delta for reach-goal rooms. Both arms retain success and existing damage costs. No reward is assigned to choosing a direction. The steel rooms have no enemies or pickups. The training pilot uses seed 0. A general claim needs three matched training seeds.

Live validation scripts both routes through a sample mirrored pair. For evaluation, use ten unseen layout seeds (9400–9409), each in both directions, with three attempts per layout and action-selection mode. Evaluate both arms with the same exit-only evaluation reward. Read `reason`, `return`, `length` and time confined in `episodes.csv` and check PPO metrics. Report sampled success per direction as the primary result and greedy success separately. Vanilla transfer needs a subsequent test.

Static checks verified 110 mirrored room pairs. Live validation job 317770 completed both directions at +5 terminal return. Local verification passed all 205 checks. DGX reported busy, so seed-0 jobs 317772 (distance shaping) and 317773 (exit only) use CPU batch. Each launches both held-out evaluation modes after training.

## Seed-0 results

Both training runs finished one million steps and logged 222 PPO updates each. All 240 evaluation episodes completed.

| Evaluation mode | Training reward | Left-first clears | Right-first clears | Total |
| --- | --- | ---: | ---: | ---: |
| Sampled | Distance shaping | 30/30 | 15/30 | 45/60 |
| Sampled | Exit only | 13/30 | 16/30 | 29/60 |
| Greedy | Distance shaping | 30/30 | 3/30 | 33/60 |
| Greedy | Exit only | 9/30 | 14/30 | 23/60 |

The hypothesis failed on this seed. Exit-only credit reduced the observed directional gap while lowering total clears. With sampling, right-first improved by one clear and left-first lost 17 clears. The shaped agent cleared every left-first attempt across ten layouts in both action modes. The right-first gap persisted despite mirror-balanced training. Most failed attempts timed out. Both policies were evaluated under the exit-only scoring configuration, so the clear difference reflects behavior during evaluation.

Use the shaped arm as the baseline. A follow-up reward test could substitute distance along the valid route for straight-line distance, preserving the terminal bonus and mirrored layout distribution. Report success on each side and the weaker side across matched training seeds. This test establishes leftward detour ability in drills and does not measure transfer to vanilla.
