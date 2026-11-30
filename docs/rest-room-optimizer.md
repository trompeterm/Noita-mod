# Long-horizon rest-room optimizer

## Objective

The optimizer acts only when wand editing and perk selection are available. Given the
frozen player policy, current run state, inventory, shop, and perk offers, it chooses a
legal rest-room plan that maximizes downstream player progress.

The optimized outcome is the distribution of future run progress:

- probability of reaching the next rest room;
- expected number of future rest rooms reached;
- lower-tail progress for risk control;
- death and win probabilities;
- health and gold retained at the next decision boundary.

It does not fire or aim a wand. It does not train against a stationary target, target
damage, DPS, or time-to-kill. Those are not return-ranker inputs, rewards, or experiment
metrics.

## Decision contract

A `RestState` contains:

- all owned wand chassis and ordered spells;
- loose spells and slot limits;
- shop spells/wands with prices;
- gold, health, biome, existing perks, offered perks, and reroll cost;
- the save/checkpoint identifier;
- the frozen player-policy checkpoint and capability profile.

A `RestDecision` contains:

- the complete ordered spell configuration for every wand retained;
- loose spells retained;
- shop purchases;
- one offered perk, no perk, or a request to reroll.

Validation conserves spell occurrences and wand instances, checks capacity and inventory
slots, enforces prices, and prevents choosing an unseen perk after a reroll. The JSON
contracts are `schemas/rest_state.schema.json` and `schemas/rest_decision.schema.json`.
Reroll is a boundary action: after Noita reveals the new offers, capture the updated state
and call the optimizer again to select or skip a perk.

## Two-stage optimizer

### Constrained candidate generator

`CandidateGenerator` produces diverse, legal complete plans. It considers no-purchase
and affordable purchase bundles, retained and redistributed inventories, conservative
hazard handling, role coverage, concentrated primary wands, each offered perk, and a
reroll branch. Role features help construct candidates but do not determine the final
choice.

### Downstream progress ranker

`ProgressRanker` is a bootstrap ensemble. For each `(RestState, RestDecision)` pair it
predicts:

- next-rest probability;
- future rest-room count;
- death probability;
- retained-health fraction;
- win probability.

Selection uses a risk-adjusted score and an ensemble-uncertainty penalty. The model is
trained only from downstream player-agent branch outcomes.

## Checkpoint-branch data collection

The production evaluation interface is `CheckpointBranchEvaluator`. For every tested
decision it requires a runner to:

1. restore the identical Holy Mountain checkpoint and rollout seed;
2. apply the complete inventory, purchase, perk, or reroll plan;
3. run a named, frozen player-policy checkpoint;
4. stop at death, win, or the configured future-rest horizon;
5. return a `ProgressOutcome`.

Records are written as JSONL with the state, decision, rollout seed, evaluator identity,
and raw downstream outcome. Paired branches from the same checkpoint provide the cleanest
counterfactual comparison. Player-policy updates must not occur inside a comparison.

The repository includes `SurrogateProgressionEvaluator` solely to exercise the pipeline
without a connected checkpoint runner. It models broad affordances and policy
compatibility over biome transitions. Its output is labelled
`surrogate_pipeline_only` and is not gameplay evidence.

External player-agent workers can use `noita-rest candidates`, write a validated
`ProgressOutcome`, and append it with `noita-rest record`. `noita-rest train` fits and
saves a ranker from those records; `noita-rest choose` emits the selected complete plan
and calibrated outcome predictions. Training refuses surrogate-labelled records unless
the caller explicitly passes `--allow-surrogate`.

## Metrics and plots

Primary metrics are downstream return, next-rest success, future rest rooms, lower-tail
rest rooms, death rate, and win rate. Diagnostics include retained HP, gold delta,
purchase cost, legal-decision rate, decision latency, branch calls, uncertainty, and
prediction calibration.

The plot suite contains:

- downstream progress and risk with bootstrap intervals;
- next-rest success by run-state family;
- probability and depth calibration;
- retained resources and immediate cost;
- return-ranker training curves.

No local combat-output plot is generated.

## Running the pipeline

Install the ML extra, then run:

```bash
noita-rest-study --profile smoke
noita-rest-study --profile pilot --output artifacts/rest_decision_experiments/pilot
noita-rest-study --plots-only artifacts/rest_decision_experiments/pilot
```

Smoke and pilot profiles use the labelled surrogate until a real `PlayerBranchRunner` is
connected. Do not use those scores to select a gameplay model.

The checked pipeline-validation artifact is
[`artifacts/rest_decision_experiments/surrogate-pilot/report.md`](../artifacts/rest_decision_experiments/surrogate-pilot/report.md),
with its metric figures in
[`plots/README.md`](../artifacts/rest_decision_experiments/surrogate-pilot/plots/README.md).

## Real-agent integration gates

Before a result can be called a Noita progression result:

1. implement checkpoint restore and exact plan application in a `PlayerBranchRunner`;
2. freeze the player-policy checkpoint for each comparison;
3. collect matched branches for no-edit, heuristic, learned, and small-set downstream
   reference decisions;
4. split by checkpoint/world seed before training to prevent leakage;
5. evaluate held-out world seeds, inventories, perk offers, biomes, and player-policy
   checkpoints;
6. report calibration and paired progress uplift, not only a scalar return;
7. only then consider alternating updates between the player and rest-room optimizer.

The previous stationary-target wand benchmark and its model ranking are retired. They do
not answer this objective.
