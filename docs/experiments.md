# Experiment log

A row is one change. Technique, situation, and Sutton handle come from [index/](index/README.md). Amounts stay in the Lua [agents.md](../agents.md) names. One seed is a debug run, not a result. The claim names the `episodes.csv` column that was supposed to move, including when it did not.

Jobs bind a **git worktree** (`REPO` / `SLURM_SUBMIT_DIR`), not this clone’s dirty files. Correlate with `config.json` `git` + `job`, or `uv run noita-rl compare`. 316355 is `3a7cafb-modified` on the live clone.

Aborted jobs (not results): 316320 disk-full at 30 envs; 316323 idle-table train cancelled; 316328 PPO on old Python cancelled.

---

## Correlation

| Job / name | SHA | One variable | `episodes.csv` column | Status |
| --- | --- | --- | --- | --- |
| 316325 mines-reward-check | play | none (random) | `reason`, `depth` | done |
| 316337 e1-mines-pbrs | integer Φ | integer-depth PBRS + clawback | died `return` ≤ 0; `depth` ≥ 1 | done |
| 316355 e1-mines-pbrs-y | `3a7cafb-modified` | `Φ ∝ max(0,y)` | `depth` not all 0; died `return` ≤ 0 | running (old `floor(y/512)` logger) |
| e2-mines-depth | `49ac489` / 316376 | packet `depth` 0 iff `y<0`; living cost forest only | died `depth` ≥ 1; died `return` ≤ 0; mean died `y` | running |
| e3-mines-peb | `f724da4` / 316377 | GAE bootstrap on `truncated` (Pardo) | timeout `return` vs died; not more `reason=died` | running |
| e4-mines-gamma-f | `f2d3289` / 316378 | `F = γΦ′ − Φ` (`mines_gamma`) on `49ac489` | died `return` ≤ 0; mean died `y` | running |
| e5-mines-entropy | `7daf38b` / 316382 | `entropy_coef` 0.01 → 0.05 on `49ac489` | mean died `y` vs e2; `length` spread | running |

Keep every diverged run. One seed is a debug run.

---

## 2026-12-21 · 316325 · mines-reward-check (play)

- **Run.** `output/runs/20261221-231453-mines-reward-check-316325`. `AGENT=random`, `world=mines`, 400 steps, 1 env, seed 0.
- **Technique.** Baseline occupancy, not a learner. Sutton 3.2 / 9: the on-policy distribution under a random π.
- **Hypothesis.** Random play `reason` is not `won`; `depth` stays 0.
- **Varied.** None (sanity of the new mines table on live Lua). Left: PPO.
- **Log.** Job stdout: `reason=none`, `return=-0.320`, `depth=0`, end `x=253 y=-354` (flew up from spawn `227,-79`).
- **Claim.** Held. Random does not enter the mines. Not a training result.

## 2026-12-21 · 316337 · e1-mines-pbrs (train)

- **Run.** `output/runs/20261221-232801-e1-mines-pbrs-316337`. PPO, 16 envs, 200k steps, seed 0, `win_depth=2`. Lua then: new-max integer `floor(y/512)`, death clawback of that integer, `per_step` only at depth 0, `mines_max_steps=8*60*60`. PPO: clip, GAE, value clip, `target_kl=0.015`, LR anneal, obs RMS.
- **Technique.** Potential-based shaping (Ng, Harada, Russell 1999) as an integer new-max of depth, plus a per-step living cost at depth 0. Situation: keep the mines win, denser `R` than sparse `won`. The integer bin is 512 px; this tree’s occupancy never reached it. Sutton: reward hypothesis (3.2); living cost is a different MDP (not PBRS).
- **Hypothesis.** `reason=died` at `depth=0` has `return` ≤ 0, vs a prior pixel-Δy mines PPO whose died return mean was +2.38. Next bottleneck named in advance: `depth` ≥ 1.
- **Varied.** Integer-depth PBRS + clawback + depth-0 living cost + `win_depth=2` (one table vs the pixel-Δy suicide). Left: RND, failure-state resets, recurrence, GAE bootstrap on `truncated`.
- **Log.** `episodes.csv` 19 rows. `reason`: 3 `died`, 16 `timeout`. `depth`: 19×0. Died `return` mean −3.05 (min −3.43, max −2.71). Timeout `return` mean −5.95. Best death y 312; best timeout y 371. Trace best y 436 (depth 1 is y ≥ 512). No `is_success`.
- **Claim.** Died-return hypothesis **held** (one seed). Depth ≥ 1 **did not**: integer Φ never produced `F ≠ 0` on this occupancy. Timeout return worse than death is the living cost plus an 8 min cap; `_gae` zeros `truncated` the same as `terminated` (Pardo 2018 not applied).

## 2026-12-22 · 316355 · e1-mines-pbrs-y (train)

- **Run.** `output/runs/20261222-000741-e1-mines-pbrs-y-316355`. Same PPO and budget as 316337. Keep 316337. `code 3a7cafb-modified`. Still running (~173k / 24 episodes at the row below).
- **Technique.** Potential-based shaping (Ng, Harada, Russell 1999). Textbook Φ of a state coordinate. Situation matches 316337’s occupancy (y up to 436, never 512): `F` must be nonzero on that range. Sutton: shaping is a transform of `R` (ch. 3); two-sided `F = Φ(s′) − Φ(s)` with death `Φ=0` telescopes (net shaping 0 from forest spawn).
- **Hypothesis.** `episodes.csv` `depth` is not all 0 (316337: 19/19 depth 0). Died `return` stays ≤ 0.
- **Varied.** `Φ = mines_depth_scale × max(0, y) / 512` in `NoitaRules.agent_reward`. Left: living cost, 8 min cap, `γ`, GAE truncation, RND, failure restarts, PPO knobs, `win_depth`.
- **Log.** 24 episodes, all `depth` 0 under `floor(y/512)`. `reason`: 17 `died`, 7 `timeout`. Died `return` all ≤ 0 (mean ≈ −3.7). Died `y` 121–441 (gold). One timeout at `y=-6.5` return −6.48; other timeouts `y` 63–379, returns ≈ −5.2…−6.0 (matches forest-style `per_step` taxed for the full 480 s even underground). Best y 441. No `won`.
- **Claim.** Died-return **held**. `depth` **did not move** because the column lumps forest and the mines entrance. They *are* in the mines (`y`, gold). Do not treat all-zero `depth` as “never entered.” Timeout return is still worse than death (Pardo not applied; living cost on depth 0 = whole map).

## 2026-12-22 · e2-mines-depth (train)

- **Technique.** Markov observation (Sutton 3; [state.md](index/state.md)): packet `depth` must distinguish forest from the mines. Reward hypothesis (3.2; [reward.md](index/reward.md)): `per_step` on integer depth 0 taxes the entrance (gold, deaths at y 121–441) the same as the sky. Logger writes `packet.depth` and prints `y`; `compare` reports `mean_y` / `max_y`. Situation: 316355 occupancy is already underground.
- **Hypothesis.** Majority of `reason=died` have `depth ≥ 1`. Died `return` stays ≤ 0. Mean died `y` is not below 316355 (~230) — living cost no longer pays for leaving the mines. Timeout `return` on episodes with `y ≥ 0` is closer to 0 than 316355’s ≈ −5.5 (no underground tax).
- **Varied.** Packet `depth` = 0 if y < 0 else `1 + floor(y/512)`; living cost only if y < 0; logger copies `packet.depth`. Win still `floor(y/512) ≥ mines_win_depth`. Left: RND, NGU, RE3, failure restarts, GAE truncation bootstrap, `γ` in `F`, PPO, cap.
- **Log.** `reason`, `return`, `length`, `depth`, `y`. `depth ≥ 2` is the old y ≥ 512 line.
- **Claim.** After the run. One seed.

## 2026-12-22 · e3-mines-peb (train, after e2 SHA)

- **Technique.** Partial-episode bootstrapping (Pardo, Tavakoli, Levdik, Kormushev, ICML 2018). Situation: Hopper-style time-unlimited task with a clock to recycle envs; 316337/316355 timeouts are a large fraction of episodes and `_gae` treats them as death. Mines win is not “finish before T”; `mines_max_steps` is a recycle cap. Sutton: episodic vs continuing (3.3); a timeout is not a terminal of the original MDP. CleanRL ORs the flags; this change is GAE only.
- **Hypothesis.** Mean timeout `return` rises relative to 316355 (less “ending is good”). `reason=died` share does not jump (PEB must not become a death bonus). Died `return` stays ≤ 0.
- **Varied.** `_gae` bootstraps `V(s′)` on `truncated`, zeros only on `terminated`; λ-recursion still cuts at both. Left: Φ, depth encoding, entropy, RND, starts.
- **Log.** `reason`, `return`, `length`, `depth`, `y`.
- **Claim.** After the run. Built on e2’s encoding so `depth` is readable.

## 2026-12-22 · e4-mines-gamma-f (train, after e2 SHA)

- **Technique.** Potential-based shaping (Ng 1999): `F = γΦ(s′) − Φ(s)`. Grzes 2017: `Φ(s_N)=0` at the stop state (already the death clawback). Situation: e2’s live `F` is `Φ′ − Φ`. Combat `gamma = 0.995`. Sutton: shaping is a transform of `R`.
- **Hypothesis.** Died `return` stays ≤ 0 (γ discount of Φ′ is a smaller step bonus, not a death farm). Mean died `y` is not below e2.
- **Varied.** Lua `F = mines_gamma * phi - prev` with `mines_gamma = 0.995`. Left: GAE, entropy, counts, cap.
- **Log.** `reason`, `return`, `y`, `depth`.
- **Claim.** After the run.

## 2026-12-22 · e5-mines-entropy (train, after e2 SHA)

- **Technique.** Entropy bonus on the PPO objective (Mnih A3C; Cobbe et al. 2019 Procgen; Andrychowicz 2020 MuJoCo). Situation split: Cobbe measured extra entropy helping *generalization* on a small level set, not sparse-reward depth. Andrychowicz found **no** gain on MuJoCo. This tree is one vanilla mines map, on-policy PPO, `entropy_coef = 0.01` today. Sutton: entropy in the objective is a different \(J\) than expected return (compare SAC).
- **Hypothesis.** Mean died `y` does **not** exceed e2 (entropy is not directed down). `length` spread (std of died `length`) is higher than e2.
- **Varied.** `entropy_coef` 0.05 in `configs/ppo_mines.toml`. Left: Φ, GAE, RND, starts.
- **Log.** `reason`, `return`, `length`, `y`, `depth`.
- **Claim.** After the run.

## Backlog (one variable each)

| If the next bottleneck is | Technique (index) | Column to move |
| --- | --- | --- |
| Still dying at y ~200–440, never y ≥ 512 | Tabular `1/√n` on a `y` bin (Bellemare 2016; packet is not pixels). Or RE3 k-NN on `sensor_vector` (Seo 2021, A2C MiniGrid). Or RND (Burda 2018; dual value heads; pixel/Montezuma mismatch) | `depth ≥ 2` (y ≥ 512). Do not read `return` as success |
| Occupancy collapses to the door *within* an episode | NGU episodic k-NN (Badia 2020); life-long RND goes to 0 on a small set | `depth ≥ 2` on long `length` |
| Never practices from the door | Failure-state / exploring starts (Sutton 5.3; Zero-Search, AlphaDefect) | `depth ≥ 2` on **short** `length` |
| Forest tax already off and `y` still stuck | Keep Φ; do not add a death bonus (316281) | died `return` must stay ≤ 0 |
| Overfit one biome seed | Procgen pool size (Cobbe); this world is one vanilla map per process reset | held-out evaluate, not train `return` |
