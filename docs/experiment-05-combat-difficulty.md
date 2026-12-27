# Experiment 05 — More three-enemy practice

## Hypothesis

Sampling three, five and seven enemies with probabilities 70%, 20% and 10% within dedicated drills will raise the final greedy policy’s held-out `reason=success` count above an equal split.

[Experiment 04](experiment-04-combat-focus.md) cleared 20 of 265 three-enemy drills and only 2 of 460 harder drills. The [curriculum guide](index/curriculum.md) describes how AlphaDefect allocated practice to saved combat states. Here the sampler generates fresh rooms. Sutton’s exploring starts and on-policy state distribution explain why changing which rooms the agent starts in can change what it learns.

## Matched runs

| Condition | Training job | Three enemies | Five enemies | Seven enemies |
| --- | --- | --- | --- | --- |
| [Control](../configs/ppo_combat_focus.toml) | 317678 | 1/3 | 1/3 | 1/3 |
| [Treatment](../configs/ppo_combat_weighted.toml) | 317679 | 70% | 20% | 10% |

Each reset has a 50% chance of a dedicated drill (`mix=combat`). The other starts use the same adaptive skills curriculum. The percentages apply to drill starts, so the fraction of training steps can differ. Both arms use the same [weighted sampler](../src/noita_rl/catalog/curriculum.py), seed 0, 35 games, one million PPO steps, fixed wand spells, contextual rewards, aimed-shot credit and projectile damage credit. Both start from scratch on the merged workspace based on `6cfe848`. The fresh control accounts for upstream changes to controls, equipment and wand observations.

## Evaluation

After successful training, each detached launcher evaluates its final checkpoint on the same 40 rooms. Use one greedy live attempt per difficulty 0–3 and seed 9000–9009. Keep the fixed spells and turn off all three optional reward bonuses. Compare total clears first, then three-enemy clears and clears across the hardest 20 rooms. Report deaths, exits, timeouts and Fire commands. Read `reason`, `return` and `length` in `episodes.csv` and check PPO updates in `metrics.csv`. Seed 0 is a pilot. Require at least three matched training seeds to claim improvement.

The local launchers write job IDs to `output/exp05/` and evaluation results to `output/runs/*-exp05-heldout-*-s0-*/episodes.csv`.

## Seed-0 results

The 70/20/10 mix missed the primary target by one room. The agents cleared seven of the same rooms. Only the control cleared single-enemy seed 9008 and three-enemy seed 9004. Only the weighted policy cleared three-enemy seed 9000. A single matched seed cannot establish that one mix is better.

| Held-out metric | Equal, job 317682 | Weighted, job 317683 |
| --- | ---: | ---: |
| Total clears | 9/40 (22.5%) | 8/40 (20%) |
| One enemy | 8/10 | 7/10 |
| Three enemies | 1/10 | 1/10 |
| Five enemies | 0/10 | 0/10 |
| Seven enemies | 0/10 | 0/10 |
| Deaths / timeouts / exits | 20 / 7 / 4 | 20 / 7 / 5 |
| Mean return | 1.285 | 1.359 |
| Median length in decisions | 227.5 | 204.5 |
| Rooms with a Fire command | 40 | 39 |
| Rooms with a same-slot wand mana drop | 32 | 39 |

The weighted agent earned more partial credit in seven-enemy rooms (mean return 1.06 versus 0.20) and less in five-enemy rooms (0.53 versus 1.08). Enemy deaths earn credit regardless of source. Fire commands and mana drops cannot establish hit accuracy. The weighted agent cleared single-enemy seed 9001 without a Fire command.

### Training

Both jobs finished one million steps with finite logged PPO metrics (223 control updates and 222 weighted updates). For dedicated drills, counting only completed episodes with `mix=combat`, the weighted agent took more than twice as many three-enemy attempts.

| Training clears | Equal | Weighted |
| --- | ---: | ---: |
| Three enemies | 31/299 (10.4%) | 106/693 (15.3%) |
| Three enemies in the final 250k steps | 9/71 (12.7%) | 39/158 (24.7%) |
| Five enemies | 0/319 | 1/205 |
| Seven enemies | 0/335 | 0/117 |

The weighted split improved three-enemy training performance on this seed. The held-out result gives no evidence of more three-enemy clears. Training samples actions, while the evaluation selects greedy actions. One useful follow-up is to evaluate both saved policies with sampled actions over repeated starts on the same layouts, keeping the greedy test as the primary benchmark. That comparison can test how much action selection contributes to the gap without retraining.

Both agents cleared more rooms than Experiment 04's 5/40, but controls and wand observations changed between experiments. Only the comparison within Experiment 05 isolates the difficulty mix.

## Gameplay recordings

The [side-by-side video](../output/exp05/combat-comparison.mp4) shows fresh greedy attempts by the final checkpoints on single-enemy seed 9006 and three-enemy seed 9004. Both cleared the first room and died in the second. The control cleared seed 9004 during evaluation, so the recording shows how a repeat can differ. The results table uses the original 40 trials per agent. These two clips add no trials to that score.

The [full Mines life](../output/exp05/spawn-to-death.mp4) shows the equal-split agent using sampled actions and the training loadout. It entered the Mines, collected 3 gold and died at frame 1676 (27.9 game seconds). The final two seconds hold the last frame and display the logged outcome. Both videos use the sensor overlay and approximate game speed.

### Starting equipment

With `fixed_wand_spells=true`, [the mod](../game/mod/files/env/run.lua) gives the agent two level-one wands, one with a single Spark Bolt and the other with Bomb, plus a water flask. It replaces the generated spell cards. The wand bodies can still have different stats from Noita’s starter wands.

With `fixed_wand_spells=false`, both [seed 0](../output/exp05/starter/inventory.txt) and [seed 1](../output/exp05/starter-s1/inventory.txt) spawned with two Spark Bolt cards on the starting wand, one Bomb on the second wand and a water flask. Both wands had 100 max mana. In the [first 55 seconds of seed 0](../output/exp05/starter-stall.mp4), the agent moves right and gets stuck near the entrance. Its reported position stayed at (1462.1, 132.2) for the last 97 game seconds. I stopped both recordings while the agent was alive. These two trials cannot establish whether the equipment caused the stalls.
