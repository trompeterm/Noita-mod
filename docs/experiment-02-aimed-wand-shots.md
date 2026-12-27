# Experiment 02 — Aimed wand shots

## Hypothesis

Adding a small bonus for an aimed wand shot will increase `reason=success` on the fixed 40-room held-out combat suite relative to a matched run with working Fire input and the bonus off.

## Design

An event bonus gives PPO feedback before the room ends. The existing combat term pays for a drop in the number of live room-spawned enemies. The new event is the player creating a wand projectile while aiming within 30° of a previously sensed enemy within 160 pixels, with a clear terrain ray. Experiment 02 pays 0.01 per qualifying shot, with at least 12 physics frames between paid shots and at most 10 paid shots per attempt. The constants live in [Lua](../game/mod/files/editor/model.lua).

The only variable for this run is `[headless].aimed_shot_bonus`. Both conditions keep the Experiment 01 contextual weights, skills curriculum, starting seed, PPO settings, and 1M-step budget. Sharing a finite weight budget so combat suppresses exploration and loot is a separate experiment. Holding the weights fixed between these conditions isolates the shot bonus.

Live job 317490 reproduced Fire commands that yielded no shots. In diagnostic job 317491, stamping the Fire edge for the next physics frame produced a projectile, spent mana, and killed a target. Job 317499 showed that requesting Noita’s native inventory refresh on slot changes restored casting after a room reset. Both training conditions use these input fixes and keep the four-frame action repeat. The prior checkpoints used the old controls, so their scores are historical references. [Action repeat and lockstep](index/action.md)

Sutton’s reward hypothesis applies because the event becomes part of the scalar PPO optimizes. This tests whether earlier feedback improves completion in Noita combat rooms. Held-out room clears measure completion independently of the shot bonus. [Reward hypothesis and event bonuses](index/reward.md)

## Evaluation

Evaluate both final greedy policies on the same enemies rooms with seeds 9000–9009 at difficulties 0–3, one live start per combination. Historical scores are 5/40 for Experiment 01 and 6/40 for the original reward. Compare `reason`, `return`, and `length` in `episodes.csv` and inspect PPO metrics in `metrics.csv`. Seed 0 is a debug run. Require three matched training seeds for a claim of improvement.

## Run log

| Condition | Training job | Config | Held-out combat clears |
| --- | --- | --- | --- |
| Corrected Fire and slot selection, seed 0 | 317503 | `configs/ppo_skills_contextual.toml` | 13/40 (32.5%) |
| Same controls with the aimed-shot bonus, seed 0 | 317504 | `configs/ppo_skills_aimed_shots.toml` | 15/40 (37.5%) |

Both jobs use 35 CPU-only game instances for 1M steps. Live gate 317502 cast away from an enemy, reset the room, then cast toward it. Both casts consumed mana. The aimed cast earned the 0.01 bonus and the away cast earned zero. The gate also passed all four built-in course checks and released both training jobs.

## Seed-0 results

The bonus agent cleared two more rooms, a gain of 5 percentage points. The hypothesis held for this seed. The comparison covers one pair of trained agents and one attempt per room. Jobs 317512 (control) and 317511 (bonus) evaluated the final checkpoints with greedy actions, contextual rewards off, and the aimed-shot bonus off.

| Difficulty | Enemies | Control clears | Bonus clears |
| --- | --- | --- | --- |
| 0 | 1 | 8/10 | 8/10 |
| 1 | 3 | 5/10 | 7/10 |
| 2 | 5 | 0/10 | 0/10 |
| 3 | 7 | 0/10 | 0/10 |

Both agents cleared the same 12 rooms. Only the bonus agent cleared difficulty 1 seeds 9000, 9002, and 9004. Only the control cleared difficulty 1 seed 9008. Deaths fell from 16 to 7, timeouts rose from 7 to 12, and room exits rose from 4 to 6. Median episode duration was 24.2 seconds for the control and 24.8 seconds for the bonus agent. Mean evaluation return was 2.19 and 2.16 respectively.

In five- and seven-enemy rooms, the bonus agent had nine timeouts. Seven of those attempts contained zero Fire commands. The control issued Fire in every room. The bonus agent also cleared two one-enemy rooms without Fire. Room clears alone cannot establish wand accuracy.

During training, both agents completed 223 PPO updates with finite metrics. Combat-only clears over the final 250k steps were 24/58 for the control and 36/64 for the bonus agent. Over the same window, gold-only clears were 33/58 and 20/45. The adaptive curriculum selected different rooms, so these rates are descriptive.

Across all completed combat-only training attempts, 15.7% of control wand presses and 16.6% of bonus wand presses pointed within 30° of the nearest enemy when it was within 160 pixels. This estimate uses the previous decision’s nearest target and Fire rising edges. It measures alignment. Hits and damage attribution would require additional telemetry.
