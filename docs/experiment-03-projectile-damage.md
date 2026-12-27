# Experiment 03 — Player projectile damage

## Hypothesis

Adding a capped bonus for player projectile damage will raise the final greedy policy’s `reason=success` count above the matched control on the fixed 40-room combat suite.

[Experiment 02](experiment-02-aimed-wand-shots.md) cleared zero of the 20 rooms with five or seven enemies. Seven of its nine timeouts in those rooms had zero Fire commands. Crediting a hit can give the agent feedback between an aimed cast and a kill. As in Sutton’s capture example, the agent could learn to collect points without winning. The primary measure remains room completion. [Reward hypothesis and event bonuses](index/reward.md)

## Single change

The [control](../configs/ppo_skills_damage_control.toml) and [treatment](../configs/ppo_skills_damage_treatment.toml) differ only in `[headless].projectile_damage_bonus`. Both use fresh seed-0 PPO policies, 35 games, the skills curriculum, one million steps, contextual rewards, the same aimed-shot bonus and four-frame action repeat.

### Why the control changed before training

The original target was 15/40 from Experiment 02. Live probe 317525 showed that the starter wand retained generated cards including `SUMMON_EGG` alongside `LIGHT_BULLET`. Other entities dealt the damage in several clears. Probe 317524 confirmed that a controlled player bullet earned credit while an ownerless bullet and player melee earned zero.

Both new runs and their evaluations enable `fixed_wand_spells`. [The loadout](../game/mod/files/editor/loadout.lua) removes generated cards before adding the prescribed spells. Probe 317526 verified a wand with only `LIGHT_BULLET`, a second wand with only `BOMB`, and positive credit for direct bullet hits after resets. The old score is historical because its loadout differed.

In [enemy_damage.lua](../game/mod/files/env/enemy_damage.lua), a room enemy counts damage only if the game reports positive damage, a projectile ID and the player as responsible. [rules.lua](../game/mod/files/env/rules.lua) pays the increase in cumulative credit, including on terminal transitions. The [rate and per-attempt cap](../game/mod/files/editor/model.lua) apply across all enemies together. The game reports damage events, which can include overkill. This measure does not establish shot accuracy.

## Evaluation

Use the final greedy policy with all three optional rewards disabled. Use the same live starts on seeds 9000–9009 at difficulties 0–3. Compare matched clears, deaths, exits, timeouts and hard-room timeouts without firing. Read `reason`, `return` and `length` from `episodes.csv` and check PPO updates in `metrics.csv`. Compare returns only under the common evaluation reward. One matched training seed is a pilot. Require at least three matched seeds before claiming an improvement.

| Condition | Training job | Held-out job | Clears |
| --- | --- | --- | --- |
| Historical, generated cards | 317504 | 317511 | 15/40 |
| Fixed spells, aimed shots | 317528 | Startup failed | No score |
| Fixed spells, aimed shots, retry | 317535 | 317536 | 6/40 (15%) |
| Fixed spells, aimed shots plus damage | 317529 | 317530 | 5/40 (12.5%) |

## Seed-0 findings

The damage agent completed one million steps and 223 PPO updates with finite metrics. It cleared 1,097 of 1,541 training episodes across the whole curriculum (71.2%). Among 328 completed combat-only training episodes, 296 had just one enemy. All 69 combat-only episodes completed in the last 250k steps were at that easiest difficulty, with 31 clears.

| Enemies | Damage agent clears | Deaths | Timeouts | Room exits |
| --- | --- | --- | --- | --- |
| 1 | 4/10 | 2 | 4 | 0 |
| 3 | 1/10 | 7 | 2 | 0 |
| 5 | 0/10 | 5 | 4 | 1 |
| 7 | 0/10 | 7 | 3 | 0 |

Evaluation mean return was 0.476 and median length was 344 decisions (22.9 game seconds). The agent issued Fire in 37/40 rooms, including 19/20 with five or seven enemies. One of seven hard-room timeouts had no Fire command. One easy clear also had no Fire command. The logs cannot establish shot accuracy.

The hypothesis did not hold for seed 0. Job 317528 exhausted scratch space on dh-node3 during Wine setup, before any PPO updates. Job 317535 repeated that control on another node, with 223 finite PPO updates. Its final policy cleared 4/10, 2/10, 0/10 and 0/10 by increasing difficulty. It died 16 times, timed out 15 times and left three rooms. Mean evaluation return was 0.854 and median length was 314.5 decisions. It issued Fire in all 40 rooms. The agents shared three clears. The damage bonus finished one clear behind, a difference of 2.5 percentage points. One pair of agents cannot establish a reliable effect.

## Reproduction

Run from the repository root on Rosie. Each condition uses a separate allocation.

```bash
for condition in control treatment; do
  GPU=0 NUM_ENVS=35 STEPS=1000000 SEED=0 CONFIG="configs/ppo_skills_damage_$condition.toml" NAME="exp03-damage-$condition-s0" \
    srun --partition=batch --job-name="exp03-damage-$condition-s0" --nodes=1 --ntasks=1 --gres=none \
    --cpus-per-task=72 --mem=120G --time=02:00:00 --output=output/jobs/%j.out bash rosie train
done
```

For this pilot, two detached launchers submitted the jobs in parallel after live check 317527. Each launcher evaluates its own final checkpoint on successful completion. Local evaluation files are in `output/exp03/`. Results go to `output/runs/*-exp03-heldout-{control,treatment}-s0-*/episodes.csv`.

Live check 317527 passed all four built-in courses. In a separate zombie room it confirmed that firing away paid zero and a direct hit paid credit on each of two resets. Local verification passed 185 checks plus the packet self-check.
