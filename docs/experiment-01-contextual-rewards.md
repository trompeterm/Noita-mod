# Experiment 01 — Contextual reward weights

## Hypothesis

At the same 1M-step budget, contextual combat and gold bonuses will increase `reason=success` on the fixed held-out combat suite above the seed-0 baseline of 6/40.

## Design

The single experimental switch is `[headless].contextual_rewards`. Both conditions use the same 35-game skills curriculum, fresh PPO initialization, seed, hyperparameters, observation and action spaces, and episode objectives. The switch defaults to off.

Matthews et al. tested learned mixtures of reward functions with a weight-conditioned policy in NetHack. Noita also has distinct progression and combat signals. This experiment tests the context-dependent reward mixture with a fixed weighting rule and the existing flat PPO policy. A learned controller, weight conditioning, and multi-step options are follow-up experiments. [Hierarchical Behaviour Spaces](https://arxiv.org/abs/2604.24558)

Sutton’s reward hypothesis applies because the mixture changes the scalar PPO optimizes. Kill and pickup bonuses give credit for events. The held-out objective measures performance independently of that reward scale. [Reward hypothesis](index/reward.md#reward-hypothesis)

### How the weights are set

In skills rooms outside the workshop, enabling the switch gives PPO the scalar `base + combat_weight × combat_reward + gold_weight × gold_reward`. The base weight is always `1`. The base includes the original movement progress, player damage, completion, and any existing kill or gold credit.

| Bonus | Reward signal | Weight in job 317454 |
| --- | --- | --- |
| Combat | New kills of room-spawned enemies × the standard `kill_all` kill rate | `0.5 × min(nearby_enemies, 3)` |
| Gold | Positive wallet change × the standard `collect_gold` pickup rate | `0.5` when gold is nearby and no enemies are nearby. `0` otherwise. |

The combat bonus weight is `0`, `0.5`, `1.0`, or `1.5` for zero, one, two, or at least three nearby enemies. For a kill in a `kill_all` room with two nearby enemies, the original kill credit and the equally sized bonus add up to twice the original kill credit. The weights are set by a fixed rule and applied independently.

Nearby means sensed within 160 pixels on the previous game frame. Using that frame lets the last kill or pickup earn the bonus even when the target disappears from the next observation. The source of truth is the Lua [weight settings](../game/mod/files/editor/model.lua#L202) and [reward calculation](../game/mod/files/env/rules.lua#L46).

## Evaluation

- Compare greedy policies on `enemies` seeds 9000–9009 at difficulties 0–3, one live start per combination. The seed-0 checkpoint from job 317140 cleared 6/40, with 6/10 on difficulty 0 and 0/30 on difficulties 1–3. Held-out baseline evaluation was job 317449.
- Count `reason=success` overall and by difficulty. Read `reason`, `return`, and `length` from `episodes.csv` and review `metrics.csv` for update stability. Check traversal and gold room outcomes for regressions. Returns are diagnostic because the reward scale changes.
- Seed 0 is a debug run. Require at least three matched training seeds to claim improvement.

## Run log

| Condition | Training job | Config | Held-out combat clears |
| --- | --- | --- | --- |
| Original reward, seed 0 | 317140 | `configs/ppo_skills_baseline.toml` | 6/40 |
| Contextual bonuses, seed 0 | 317454 | `configs/ppo_skills_contextual.toml` | 5/40 |

Verification before submission included the packet self-check, 185 manufactured checks, targeted Lua reward checks, and live `dump-obs` on flat, lava, water, and enemies in job 317452. The treatment uses 35 CPU-only game instances and a fresh 1M-step PPO run.

### Seed-0 result

Job 317454 finished cleanly at 1,000,002 steps in 13m 54s. Held-out evaluation job 317489 used the same 40 room combinations, greedy actions, and original rewards as the baseline. Contextual bonuses cleared 5/40 (12.5%) versus 6/40 (15%). All clears were at difficulty 0. The treatment had 20 deaths, 14 timeouts, and one room exit, compared with 26 deaths and 8 timeouts for the baseline. The seed-0 hypothesis did not hold.

During the final 250k training steps, combat-only clears went from 38/66 to 48/102, gold-only clears from 28/44 to 55/93, and traversal-only clears from 82/90 to 112/118. The curriculum chose different room and difficulty mixes. Mean training return rose from 6.11 to 6.31 under the changed reward scale. The study has one matched training seed.

### Training command

Run from the repository root. This is the direct Slurm launch used when `sbatch` returned an I/O error.

```bash
tmux -L noita-exp01 new-session -d -s noita-exp01 -c "$PWD" \
  'env GPU=0 NUM_ENVS=35 STEPS=1000000 SEED=0 \
    CONFIG=configs/ppo_skills_contextual.toml NAME=exp01-contextual-rewards-s0 \
    srun --partition=batch --job-name=exp01-contextual-rewards-s0 \
      --nodes=1 --ntasks=1 --gres=none --cpus-per-task=72 --mem=120G \
      --time=02:00:00 --output=output/jobs/%j.out bash rosie train \
    > output/jobs/exp01-contextual-rewards-s0-launcher.out 2>&1'
```
