# Rest-room optimizer comparison

> **Evidence boundary:** this run validates the downstream-progress pipeline with the
> labelled surrogate evaluator. It is not evidence of Noita progression performance.

The optimizer chooses purchases, complete multi-wand inventory edits, and a perk or
reroll action. The objective is future player-agent progress; local DPS and TTK are not
inputs, rewards, or reported outcomes.

| Optimizer | Split | Return [95% CI] | Paired uplift | Next rest [95% CI] | Mean future rests | Death | HP retained | Planning branches |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| downstream_oracle | ood | -0.031 [-0.098, 0.040] | +0.029 | 55.6% [47.0%, 64.2%] | 0.93 | 89.8% | 3.9% | 46.2 |
| downstream_oracle | test | 0.104 [0.055, 0.157] | +0.026 | 68.1% [64.0%, 71.9%] | 1.29 | 78.3% | 8.3% | 46.9 |
| no_edit | ood | -0.059 [-0.116, 0.002] | +0.000 | 53.8% [45.3%, 62.0%] | 0.84 | 92.9% | 2.1% | 0.0 |
| no_edit | test | 0.077 [0.039, 0.125] | +0.000 | 66.5% [61.9%, 70.8%] | 1.22 | 81.1% | 6.6% | 0.0 |
| progress_heuristic | ood | -0.057 [-0.120, 0.006] | +0.002 | 54.0% [44.8%, 62.7%] | 0.85 | 92.5% | 2.1% | 0.0 |
| progress_heuristic | test | 0.092 [0.053, 0.133] | +0.015 | 68.1% [63.5%, 72.3%] | 1.27 | 80.0% | 7.0% | 0.0 |
| progress_ranker | ood | 0.014 [-0.060, 0.090] | +0.073 | 61.6% [51.6%, 70.3%] | 1.05 | 87.0% | 4.7% | 0.0 |
| progress_ranker | test | 0.124 [0.076, 0.177] | +0.046 | 69.4% [64.1%, 74.4%] | 1.35 | 75.9% | 9.1% | 0.0 |

## Visualizations

See [`plots/README.md`](plots/README.md) for progress, risk, calibration, family,
resource, and training diagnostics.
