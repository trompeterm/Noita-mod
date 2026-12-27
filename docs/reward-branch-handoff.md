# Reward and navigation handoff

The experiment work was pushed as commit `2205001` on `reward`, based on `6cfe848`. The [experiment log](experiments.md) links the individual studies. Reward amounts and caps live in [model.lua](../game/mod/files/editor/model.lua).

| Work | Where to start | Result |
| --- | --- | --- |
| Adaptive combat and gold credit | [Experiment 01](experiment-01-contextual-rewards.md) | Weights change during play via a fixed proximity rule. The pilot cleared 5/40 versus 6/40 for the baseline. |
| Combat shaping | [Experiment 03](experiment-03-projectile-damage.md), [Experiment 07](experiment-07-aimed-shot-ablation.md) | Aimed-shot credit helped sampled clears in all three matched seeds (33/150 versus 18/150). Direct-hit credit did not improve the greedy score in Experiment 03. The earlier 15/40 run had unintended summon cards. |
| Curriculum and action selection | [Experiment 05](experiment-05-combat-difficulty.md), [Experiment 06](experiment-06-action-selection.md) | The weighted checkpoint improved from 8/50 to 22/50 three-enemy clears with sampled actions. Keep each action mode explicit during evaluation. |
| Stall and counterattack shaping | [Experiment 08](experiment-08-combat-stalls.md), [Experiment 09](experiment-09-counterattack.md) | The stall cost hurt sampled clears. The counterattack bonus helped greedy clears in one pilot while sampled clears stayed similar. |
| Mirrored detours | [Experiment 10](experiment-10-mirrored-detours.md) | Distance shaping cleared 45/60 sampled attempts versus 29/60 with exit-only credit. The shaped agent cleared 30/30 left-first attempts and stayed in the Forest in one vanilla test. |
| Campaign | [Experiment 11](experiment-11-campaign-navigation.md) | Forest reward raised Mines entry from 0/3 to 2/3 worlds on one training seed. The standalone planner reached the first Holy Mountain on one of three worlds. |

## Integration

Headless reward flags travel through [env_params.py](../src/noita_rl/env_params.py), [session.py](../src/noita_rl/game/session.py), and [headless_instance.py](../src/noita_rl/game/headless_instance.py). [run.lua](../game/mod/files/env/run.lua) enables the episode hooks. [rules.lua](../game/mod/files/env/rules.lua) calculates the scalar reward. Carry a feature through those layers with its config and Lua callbacks. The combat comparisons with controlled equipment use `fixed_wand_spells=true`. Vanilla recordings leave it off. The detour generator and sampler live in [cave.py](../src/noita_rl/catalog/cave.py) and [curriculum.py](../src/noita_rl/catalog/curriculum.py).

A read-only merge preview of `2205001` with `main` at `d3c3b35` showed no conflict markers. An isolated copy with both changes passed 206 manufactured checks. Keep the target branch's Lua writer and Python reader on the same packet version. Main has the version-6 wider coordinate packet and the consecutive-crash retry fix. Re-run the manufactured verification and live built-in checks from [agents.md](../agents.md) on the merged revision.

Keep experimental rewards opt-in. The PPO CUDA changes are independent of the rewards. No reported result depends on CUDA. For training on Rosie, try DGX with a CUDA preflight and fall back to CPU batch for both arms of a comparison.

## Reproduce the campaign pilot

On a Linux host with Noita, Wine and Xvfb, install the repo dependencies with `uv sync --extra training`. Set `NOITA_GAME_DIR` to your Noita install. Use a new scratch directory for each invocation.

```bash
work=$(mktemp -d /tmp/noita-campaign.XXXXXX)
uv run --extra training python experiments/11-campaign/rollout.py \
  output/campaign/seed-1 1 --workdir "$work/envs"
```

Live smoke job 317813 verified the portable runner starts Noita and sends controls. Reset seed 1 produced world seed `288545019`. The [runner](../experiments/11-campaign/rollout.py) injects a [terrain survey](../experiments/11-campaign/survey.lua) into a temporary mod copy. It treats observed open terrain as a graph, tracks visits, targets nearby portals, and fires the starting wand toward close enemies. It sends ordinary inputs from the normal spawn. The Holy Mountain result belongs to this planner. The PPO checkpoints from Experiment 11 recorded no portal arrival.

Look for `mountain_teleport` in the output's `result.json` and verify the approach in `trace.csv`. The [evidence excerpt](../experiments/11-campaign/portal-trace.csv) includes the powered portal and position jump. Try `--checkpoint PATH` for PPO on the same world or add `--hybrid` for planner recovery. With `--video --limit 9000`, a fresh rendered attempt records through death or ten game minutes. The raw X11 capture uses wall time. The [rendered result](../experiments/11-campaign/vanilla-result.json) and [headless result](../experiments/11-campaign/portal-result.json) are separate attempts. The planner can stall and appears to have drowned in the rendered run after arriving.

To reproduce the reward training, run with `condition=control` and `condition=forest`, each with a separate scratch path.

```bash
condition=forest
work=$(mktemp -d /tmp/noita-reward.XXXXXX)
NOITA_WORKDIR="$work/envs" uv run --extra training noita-rl train \
  --config "configs/ppo_campaign_$condition.toml" --seed 0 --num-envs 16 \
  --steps 600000 --output "output/campaign/train-$condition"
```

On Rosie, jobs `317736`, `317772`, `317793`, and `317794` have shared training runs under `/data/ai_club/noita-rl/runs/trompeterm/` in directories ending with the job ID. These supply `latest/` and training logs for people with access. The historical detached launchers, custom held-out evaluators, full traces and MP4s in `output/` are local artifacts. A Git clone omits them. Use the evaluation seeds, action mode and rewards documented in each experiment note when reconstructing an earlier comparison.
