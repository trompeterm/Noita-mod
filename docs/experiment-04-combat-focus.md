# Experiment 04 — Multi-enemy practice

## Hypothesis

Giving multi-enemy drills a 50% chance on each reset will raise the final greedy policy’s held-out `reason=success` count above 5/40 with the Experiment 03 damage reward.

The [Experiment 03 damage agent](experiment-03-projectile-damage.md) completed 328 combat-only training episodes. Of these, 296 had a single enemy. All 69 combat-only episodes completed in the final 250k steps were at that level. The agent cleared none of the 20 held-out rooms with five or seven enemies.

[Targeted starts](index/curriculum.md) give agents practice in situations they rarely reach. AlphaDefect used saved combat states. Here the game generates fresh rooms. Sutton’s exploring starts and on-policy state distribution explain how changing the initial states changes the experience PPO learns from.

## Design

Only the course changes, from `skills` to [`combat_focus`](../configs/ppo_combat_focus.toml). Both conditions start from fresh seed-0 PPO policies with 35 games, one million steps, four-frame action repeat, fixed wand spells, contextual rewards, aimed shots and projectile damage. The 6/40 agent trained without the damage bonus is a secondary reference.

On each reset, the [sampler](../src/noita_rl/catalog/curriculum.py) chooses one of two paths with equal probability.

- A live combat drill samples difficulty 1, 2 or 3 uniformly, with three, five or seven enemies respectively. It uses a training seed from 0 through 8999. These episodes appear as `mix=combat`. PPO learns from them, while the adaptive curriculum keeps its own promotion history and failure snapshots.
- The original skills curriculum samples as usual, including easy rooms, other skills, workshops and failure restarts.

The 50% target applies to starts. Longer rooms can use a larger share of steps. A preflight simulation of 700 draws across 35 worker seeds produced 346 adaptive starts and 126, 124 and 104 drills by increasing difficulty, with no held-out seeds.

## Evaluation

Use the same final greedy evaluation as Experiment 03. Keep fixed spells and disable the three optional rewards. Run seeds 9000–9009 once at each difficulty from 0 to 3. Count all 40 clears first, then inspect the 20 hardest rooms, deaths, timeouts, exits and Fire commands. Check `reason`, `return` and `length` in `episodes.csv` and PPO updates in `metrics.csv`. Use at least three matched training seeds for a claim of improvement.

| Course | Training job | Evaluation job | Clears | Five or seven enemies |
| --- | --- | --- | --- | --- |
| Skills | 317529 | 317530 | 5/40 | 0/20 |
| Combat focus | 317549 | 317551 | 5/40 | 1/20 |

## Seed-0 results

The primary hypothesis did not hold. Both final policies cleared 12.5% of the same 40 rooms. Three clears were shared. The new policy cleared the five-enemy room on seed 9005 in 16.2 game seconds, but lost the previous three-enemy clear on that seed. It also exchanged one single-enemy win for another.

| Enemies | Experiment 03 damage | Experiment 04 | Experiment 04 deaths | Experiment 04 timeouts |
| --- | --- | --- | --- | --- |
| 1 | 4/10 | 4/10 | 2 | 4 |
| 3 | 1/10 | 0/10 | 8 | 2 |
| 5 | 0/10 | 1/10 | 6 | 3 |
| 7 | 0/10 | 0/10 | 5 | 5 |

Mean evaluation return increased from 0.476 to 0.661. Median length changed from 344 to 339.5 decisions. Both agents died 21 times. Timeouts rose from 13 to 14 and room exits fell from one to zero. The new policy issued Fire in 38 rooms, up from 37. One hard-room timeout in each evaluation had no Fire input. Fire commands and mana drops cannot establish shot accuracy. One of the five new clears had no Fire command.

Training finished one million steps and 223 PPO updates with finite metrics. The new policy completed 740 multi-enemy combat-only attempts compared with 32 under the original sampler. This counts rooms by name, including the adaptive half. The 725 dedicated drills alone accounted for 613,696 decisions in completed episodes. The agent cleared 20/265 three-enemy drills, 2/238 five-enemy drills and 0/222 seven-enemy drills. The extra practice reached the intended levels, but only two of the 460 hardest drills ended in success.

## Gameplay

Jobs 317579 and 317578 recorded fresh attempts with the final weights and the training version of the mod. The vanilla rollout sampled actions for 540 decisions. The agent entered the Mines and collected 10 gold. The room recording used greedy actions for 465 decisions on difficulty 2, seed 9005. The agent stayed near spawn and all five enemies remained alive. Evaluation job 317551 logged the win on that layout without video. A room seed reproduces the layout but does not guarantee the same encounter.

## Proposed next comparison

Keep the 50% drill probability and test a 70% / 20% / 10% split across three, five and seven enemies within drills. The hypothesis is that more practice where wins are attainable raises the total held-out `reason=success` count. Track three-enemy clears and the hardest 20 rooms separately. Keep rewards, steps, controls and evaluation fixed between arms.

The original runs predate the merge of upstream `6cfe848`, which changed controls, wand observations and starting equipment. Repeat the equal-mix control on the merged code alongside the proposed split. Treat the original scores as historical references for that comparison.

## Launch

```bash
GPU=0 NUM_ENVS=35 STEPS=1000000 SEED=0 CONFIG=configs/ppo_combat_focus.toml NAME=exp04-combat-focus-s0 \
  srun --exclude=dh-node3 --partition=batch --job-name=exp04-combat-focus-s0 --nodes=1 --ntasks=1 \
  --gres=none --output=output/jobs/%j.out --cpus-per-task=72 --mem=120G --time=02:00:00 bash rosie train
```

The detached launcher in `output/exp04/launch.sh` calls the Experiment 03 evaluator after training succeeds and saves its job ID in `output/exp04/eval.job`. Results go to `output/runs/*-exp04-heldout-s0-*/episodes.csv`.
