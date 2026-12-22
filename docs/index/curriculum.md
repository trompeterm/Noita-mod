# Curriculum, starts, evaluation

Sutton: exploring starts (ch. 5.3) and the on-policy state distribution (ch. 9) determine what GPI sees. A policy that is optimal on a small set of start states need not be optimal on the test distribution.

**Here.** Default train `world = mines`. Skills caves are dump/verify probes. `episodes.csv` logs `reason`, `return`, `length`. Inverse-visit / frontier sampling and failure snapshots exist on the skills course path. Mines: `MinesStarts` (`failure_p`, `start_min_depth`) stores death snapshots at packet `depth ≥ start_min_depth` and, on a hit, skips the process kill so Lua teleports in the same biome. Live starts still kill the process (fresh forest spawn). `episodes.csv` `start` is `live` or `failure`.

## Level-pool size and overfitting

### CoinRun / Procgen

Source: Cobbe, Klimov, Hesse, Kim, Schulman 2019, [arXiv:1812.02341](https://arxiv.org/abs/1812.02341); Cobbe et al. 2020, [arXiv:1912.01588](https://arxiv.org/abs/1912.01588).

**Is.** Train on \(N\) procedural levels, test on held-out levels. Agents overfit small \(N\). Closing the generalization gap took up to ~10,000 levels on Procgen. A fixed sequence of levels (ALE-like: always start at level 1, advance on success) produced competence on the first few and almost nothing on random test sequences. Past a threshold, *training* performance rose with \(N\) (implicit curriculum + generalization inside the train set). Extra entropy or env stochasticity helped generalization more than dropout/weight decay in the 2019 paper.

**Works when.** The claim is about unseen *instances* of the same game, not about a new mechanic. Sticky actions in ALE (Machado 2018) only superficially address “near-identical states.”

### Stack More Levels

Source: [Stack More Levels](https://arxiv.org/abs/2611.16175) (2026).

**Is.** Model-free PPO on Super Mario does not reliably win *unseen* levels until the PCG training pool is large (they take \(N\) up to 50k). Agents strong on a handful of levels are overfit. Playstyle / human-likeness fine-tune comes after competence on the pool.

**Works when.** Same as Procgen: variety of geometry is the axis. Two named rooms is not that axis.

**Sutton.** The on-policy distribution \(\mu(s)\) in the PG theorem is the occupancy under train starts. Evaluate on a different occupancy and \(J\) is a different number.

## Start-state distribution

### Exploring starts / failure restarts

Source: Sutton 5.3; [Zero-Search RL for STS2](https://arxiv.org/abs/2611.12088); [AlphaDefect](https://arxiv.org/abs/2611.31076) (~50% combat restarts); [CoGrow](https://arxiv.org/abs/2612.18192) (2026).

**Is.** Tabular MC control assumes every \((s,a)\) can be a start. Deep analogue: reset into visited failure states, bottleneck stages, or mid-run combat, allocated where complete runs die. Zero-Search: allocating restarts in proportion to where runs are lost beat uniform allocation. CoGrow: grow controller from bottleneck entry states found from execution failures; a skill list that does not match what the controller can do stalls. AlphaDefect: large fraction of combat practice from saved mid-run states.

**Works when.** Permadeath / long episodes starve the learner of late states. Needs a restore (snapshot of state, or enough to rebuild: layout, hp, entities). Capping reuse of one snapshot is a generalization control (same as small \(N\)). On-policy: the restored state is a new start; the *actions* after it are still from current \(\pi\).

**Sutton.** Changing the start distribution changes \(\mu(s)\) and therefore which \(J\) you maximize. That can be intended (practice the hard stage) or a silent shift (only start in one lucky fight).

### Checkpoint search vs independent lives

Source: [NetHack+](https://arxiv.org/abs/2612.06161) (2026).

**Is.** Cheap save/restore was the infrastructure bottleneck. With restore, an orchestrator that resumes from saved states beats \(k\) independent lives at the same budget. Score `BAL_max` was gamed by descending without XP; `BAL_min` takes the worse of depth-progress and experience-progress.

**Works when.** You can dump enough to rebuild. The metric fact is independent: max of cheap proxies is gameable.

## Demonstrators

Source: [Apprentice](https://arxiv.org/abs/2611.37849) (2026).

**Is.** Programmatic experts that read internal state at *train* time: (1) offline demonstrations, (2) step-level judges on the learner’s rollouts. Action-focused imitation then on-policy updates with expert step rewards. Expert gone at play time.

**Works when.** Internal state is available (packet, editor model). Human traces are expensive. Imitation is off-policy w.r.t. the expert; the on-policy phase is GPI on the true \(R\) or on a mix. Mixing expert step-reward into \(R\) is shaping ([reward.md](reward.md)).

**Here.** Editor play-test is a human path, not wired into `PpoAgent`. No scripted expert in the train loop.

## Evaluation protocol

| Practice | Source | What it measures |
| --- | --- | --- |
| Held-out levels / seeds | Cobbe 2019/2020 | generalization of \(\pi\) |
| Full distribution train+test | Cobbe “sample efficiency” mode | in-distribution learning |
| Multiple seeds | Henderson et al. 2018 Deep RL that Matters; experiment skill | variance of the *algorithm*, not one run |
| Success rate + min-progress | NetHack+ `BAL_min` | not speed-dive / proxy farming |
| `reason` histogram | this tree | which terminal of the MDP fired |

Gymnasium `evaluate` without training is a frozen-\(\pi\) measurement. One seed is a debug run (Henderson; this repo’s experiment skill).

## Situation table

| Problem | Techniques shown on it |
| --- | --- |
| Overfit named rooms | larger PCG pool; held-out evaluate |
| Never sees late combat | failure-state / bottleneck starts; ~50% mix in STS2 |
| Metric is farmable | report min of orthogonal progresses; read `reason` |
| Sparse + internal state | programmatic expert as judge / optional imitation cold-start |
| Train starts ≠ test starts | exploring-starts theory; measure both occupancies |
