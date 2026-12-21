# Curriculum, checkpoints, evaluation

Permadeath plus a small room set produces two failure modes: the policy overfits `flat`/`step`, and it never practices the late state of a hard room because it dies in the first second. Checkpoints and variety are the fix. Metrics that reward “left the room quickly” are how you fool yourself.

## What we already do

Default train is `course = skills`: inverse-visit / frontier caves, compose, ~50% failure snapshots when a death snap exists. Timeouts are truncated. `episodes.csv` logs `reason`, `return`, `length`, `skill`. Dump names `flat`/`lava`/`water`/`enemies` are probes, not the train pool. Editor play-test is a human demonstrator, not wired into training.

## Scale room variety

**[Stack More Levels](https://arxiv.org/abs/2611.16175)**

**What works.** Model-free PPO on Super Mario does not reliably win *unseen* levels until the training pool of distinct PCG levels is large (they take N up to 50k). Agents that look strong on a handful of levels are overfit. Playstyle shaping and human-likeness fine-tune come *after* competence on the pool.

**Why we care.** Two rooms is a debug curriculum, not a result (same rule as one seed). Add rooms that change the *skill* (gap, lava, turret, gold pocket), not copies of `flat` with a different name. Inverse-visit sampling over the course beats always starting at room 1 once the course is long.

**Take.** Training-pool size as a first-class axis; held-out rooms for `evaluate`.

**Leave.** DRAIL / human-likeness until a named “play like a human” experiment.

## Checkpoint restarts and anti-speed-dive

**[NetHack+](https://arxiv.org/abs/2612.06161)**

**What works.** NetHack infrastructure was the bottleneck: no cheap save/restore, so no checkpointed search. With restore, an orchestrator that resumes from saved states beats *k* independent lives at the same budget. The usual score (`BAL_max`) can be gamed by descending the dungeon without gaining experience. **`BAL_min`** takes the *worse* of depth-progress and experience-progress, which matches how winning humans actually move and stops speed-dives.

**Why we care.** Two separate takes.

- **Restarts.** We can snapshot a Noita attempt only if we dump enough to rebuild it: room blueprint, loadout, entity hp/positions, material grid. Full engine save is nicer but not required for “restart this fight.” Do not wait for a general NetHack-style orchestrator.
- **Metric.** `left_room` with high speed is not success. `length` going down while `reason=left_room` or `timeout` dominates is a speed-dive. Report success rate *and* a min of (objective progress, survival/competence), not return alone. `episodes.csv` already has `reason`, `return`, `length`.

**Take.** Restore-from-attempt; score with a min-progress rule, not max of cheap proxies.

**Leave.** LLM harnesses, fog-of-war ablations, BALROG leaderboard.

## Per-skill entry states

**[CoGrow](https://arxiv.org/abs/2612.18192)**

**What works.** A high-level skill list that does not match what the controller can actually do stalls. CoGrow grows both: it finds bottleneck stages from execution failures, trains the controller from those entry states, and only then rewrites the skill split. Minecraft / Craftax / RoboCasa gains come from practicing the *hard stage*, not from a prettier planner.

**Why we care.** Objectives (`reach_goal`, `kill_all`, `collect_gold`, `survive`) are already coarse skills. A buffer of start states per objective — “mid-air over the gap”, “one slime left, low hp” — is the thing to sample when that objective’s success rate flattens. Do not add a language planner to invent skills. Do not change reward weights as a fake curriculum (that was the Windows-tree `STAGE` mistake).

**Take.** Per-objective / per-room entry-state buffers filled from real failures.

**Leave.** LLM skill harnesses, co-evolving code agents.

## Failure-driven restarts

**[Zero-Search RL for STS2](https://arxiv.org/abs/2611.12088)** · **[AlphaDefect](https://arxiv.org/abs/2611.31076)** (50% combat restarts)

**What works.** In permadeath, late bosses are where runs die and where the learner almost never acts. Restarting training episodes from *visited failure states*, allocated in proportion to where complete runs are lost, beats uniform restart allocation (Zero-Search). AlphaDefect independently uses a large fraction of combat practice from saved mid-run states rather than always from the start. Neither paper needs test-time search for the gain.

**Why we care.** `died` on a hard room starves the policy of the last second of the fight. Mix ~half of resets from the live start and ~half from a failure snapshot (same room, last dying packet’s entities/hp if we can restore them; otherwise last *near-death* checkpoint). Cap how often a single snapshot is reused so the policy cannot memorize one lucky slime placement. Log `attempt` and `reason` so the mix is visible.

**Take.** ~50% failure-state starts, allocated by where `episodes.csv` shows losses.

**Leave.** .NET host, 6.6M entity transformers, A10 win-rate tables.

## Programmatic demonstrators

**[Apprentice](https://arxiv.org/abs/2611.37849)**

**What works.** For visual agents, human traces are expensive and sparse-reward RL is hopeless. Lightweight *programmatic* experts that read internal state during *training* act as (1) offline demonstrators and (2) step-level judges on the learner’s own rollouts. Action-focused imitation, then on-policy updates with expert step rewards, beats bigger VLMs. At play time the expert is gone.

**Why we care.** We have internal state (`AgentPacket`, editor model). A scripted expert for `flat` (walk right, fire if slime in ray) is legal training supervision and a `dump-obs` oracle. Use it to label actions and to score steps, not as the deployed agent. The editor play-test path is the place to attach this, not a new harness.

**Take.** Lua/Python expert that reads the packet; step-level agreement as a metric; optional imitation cold-start.

**Leave.** VLM SFT, nine-game browser suites, ERPO as a default trainer.

## Order of adoption

1. More distinct rooms; held-out evaluate. Read `reason` / `return` / `length` per room.
2. Stop treating `left_room` speed as progress.
3. Failure-state resets once we can restore a room mid-attempt (loadout + spawned list + tiles).
4. Per-objective entry buffers once more than one objective is in the course.
5. Programmatic expert on `flat`/`step` as a judge before using it as imitation data.
