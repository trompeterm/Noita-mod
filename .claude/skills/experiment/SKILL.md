---
name: experiment
description: >
  Requires a hypothesis, a single change, a technique from docs/index, and a
  named log or test before a training run or an edit to scoring, rewards,
  entities, observations, actions, the learner, or episode rules. Use when
  training, tuning, comparing runs, changing rewards or objectives, or when
  the user says experiment, hypothesis, seed, or ablation. Read agents.md
  and the index; leave amounts in the Lua agents.md names.
---

# Experiment

Read [agents.md](../../../agents.md) first. Event names and reason codes are
there. Reward amounts, time limits, and scales stay in the Lua that file names.
Read [docs/index/README.md](../../../docs/index/README.md) and the one topic
page for this change ([rl-index skill](../rl-index/SKILL.md)). State the
technique, the situation it was measured in, and the Sutton handle as facts.
Do not add Take/Leave.

Show this checklist before launching training or editing scoring, rewards,
entities, observations, actions, the learner, or episode rules:

- Technique + citation from the index, the situation it was shown in, whether this tree matches that situation, Sutton handle (reward hypothesis, GPI, MC/TD/λ, on/off-policy, triad, Markov obs, exploring starts, options).
- Hypothesis, one sentence, written before the run. Names the `episodes.csv` column that should move.
- The one thing this change varies. Name anything else you are tempted to change and leave it.
- The log you will read. A training run reads `episodes.csv` columns `reason`, `return`, and `length`, plus `metrics.csv` for whatever `update()` reported. A scoring change is checked against the Lua named in `agents.md` and the next run's `episodes.csv`.
- One seed is a debug run, not a result. Say how many seeds this claim needs. Keep a diverged run; do not delete it and reroll.

A claim says whether the hypothesis held, including when it did not. Do not
pick a metric after looking at the curves.

`runs/<ts>-<kind>-…/config.json` is the resolved config (`kind` is train, play, dump-obs, dump-all, verify, evaluate, or record). Compare runs
with `uv run noita-rl compare`. Evaluate a checkpoint with `uv run noita-rl evaluate`;
that command does not train.
