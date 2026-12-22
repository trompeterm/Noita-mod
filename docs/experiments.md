# Experiment log

A row is one change. Technique, situation, and Sutton handle come from [index/](index/README.md). Amounts stay in the Lua [agents.md](../agents.md) names. One seed is a debug run, not a result. The claim names the `episodes.csv` column that was supposed to move, including when it did not.

Jobs bind a **git worktree** (`REPO` / `SLURM_SUBMIT_DIR`), not this clone’s dirty files. Correlate with `config.json` `git` + `job`, or `uv run noita-rl compare`. 316355 is `3a7cafb-modified` on the live clone.

Aborted jobs (not results): 316320 disk-full at 30 envs; 316323 idle-table train cancelled; 316328 PPO on old Python cancelled; 316524 e6 cancelled; 316525/316533 snapshot `RESTART` required a room sidecar mines never writes; 316532 e7 cancelled for the same fix.

---

## Correlation

| Job / name | SHA | One variable | `episodes.csv` column | Status |
| --- | --- | --- | --- | --- |
| 316325 mines-reward-check | play | none (random) | `reason`, `depth` | done |
| 316337 e1-mines-pbrs | integer Φ | integer-depth PBRS + clawback | died `return` ≤ 0; `depth` ≥ 1 | done |
| 316355 e1-mines-pbrs-y | `3a7cafb-modified` | `Φ ∝ max(0,y)` | `depth` not all 0; died `return` ≤ 0 | done (old `floor(y/512)` logger) |
| e2-mines-depth | `49ac489` / 316376 | packet `depth` 0 iff `y<0`; living cost forest only | died `depth` ≥ 1; died `return` ≤ 0; mean died `y` | done; held |
| e3-mines-peb | `f724da4` / 316377 | GAE bootstrap on `truncated` (Pardo) | timeout `return` vs died; not more `reason=died` | done; timeout `return` held; deepest y |
| e4-mines-gamma-f | `f2d3289` / 316378 | `F = γΦ′ − Φ` (`mines_gamma`) on `49ac489` | died `return` ≤ 0; mean died `y` | done; `return` held; occupancy **did not** |
| e5-mines-entropy | `7daf38b` / 316382 | `entropy_coef` 0.01 → 0.05 on `49ac489` | mean died `y` vs e2; `length` spread | done; neither column moved as written |
| e6-mines-starts | `3ed1099` / 316536 | exploring starts from `depth ≥ 2` deaths, `failure_p=0.5`, on e3 PEB | `reason=won` or `depth ≥ 3`; `start=failure` on short `length` | done; neither named column moved |
| e7-mines-starts-door | `3ed1099` / 316537 | same as e6 with `start_min_depth=1` (Zero-Search mass at the door) | `depth ≥ 3` / `won` vs e6; more `start=failure` at `depth=1` | done; door-failure count held; no win |
| e8-mines-counts | `4b7633a` / 316553 | Bellemare `1/√n` on `floor(max(0,y)/64)`, `count_coef=0.05`, on e3 PEB | share of episodes with `depth ≥ 3` vs e3 0/48 | queued |
| e9-mines-gamma | `4b7633a` / 316554 | combat `gamma` 0.995 → 0.999 on e3 PEB | mean died `y` vs e3 355 | queued |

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

- **Run.** `output/runs/20261222-000741-e1-mines-pbrs-y-316355`. Same PPO and budget as 316337. Keep 316337. `code 3a7cafb-modified`. Finished 198928 steps / 27 episodes.
- **Technique.** Potential-based shaping (Ng, Harada, Russell 1999). Textbook Φ of a state coordinate. Situation matches 316337’s occupancy (y up to 436, never 512): `F` must be nonzero on that range. Sutton: shaping is a transform of `R` (ch. 3); two-sided `F = Φ(s′) − Φ(s)` with death `Φ=0` telescopes (net shaping 0 from forest spawn).
- **Hypothesis.** `episodes.csv` `depth` is not all 0 (316337: 19/19 depth 0). Died `return` stays ≤ 0.
- **Varied.** `Φ = mines_depth_scale × max(0, y) / 512` in `NoitaRules.agent_reward`. Left: living cost, 8 min cap, `γ`, GAE truncation, RND, failure restarts, PPO knobs, `win_depth`.
- **Log.** 27 episodes, all `depth` 0 under `floor(y/512)`. `reason`: 17 `died`, 10 `timeout`. Died `return` all ≤ 0 (mean −3.70). Died `y` mean 238, max 441 (gold). Timeout `return` mean −5.69; 4/10 timeouts `y<0`. No `won`.
- **Claim.** Died-return **held**. `depth` **did not move** because the column lumps forest and the mines entrance. They *are* in the mines (`y`, gold). Timeout return is still worse than death (Pardo not applied; living cost on integer depth 0 = whole map).

## 2026-12-22 · e2-mines-depth (train)

- **Technique.** Markov observation (Sutton 3; [state.md](index/state.md)): packet `depth` must distinguish forest from the mines. Reward hypothesis (3.2; [reward.md](index/reward.md)): `per_step` on integer depth 0 taxes the entrance (gold, deaths at y 121–441) the same as the sky. Logger writes `packet.depth` and prints `y`; `compare` reports `mean_y` / `max_y`. Situation: 316355 occupancy is already underground.
- **Hypothesis.** Majority of `reason=died` have `depth ≥ 1`. Died `return` stays ≤ 0. Mean died `y` is not below 316355 (~230) — living cost no longer pays for leaving the mines. Timeout `return` on episodes with `y ≥ 0` is closer to 0 than 316355’s ≈ −5.5 (no underground tax).
- **Varied.** Packet `depth` = 0 if y < 0 else `1 + floor(y/512)`; living cost only if y < 0; logger copies `packet.depth`. Win still `floor(y/512) ≥ mines_win_depth`. Left: RND, NGU, RE3, failure restarts, GAE truncation bootstrap, `γ` in `F`, PPO, cap.
- **Log.** 42 episodes. Died 30 / timeout 12. Died `depth ≥ 1`: 28/30. Died `return` all ≤ 0 (mean −2.10). Died `y` mean 270 (316355: 238), max 713. Timeout `return` mean −1.83 (316355: −5.69). `depth ≥ 2`: 3 episodes. No `won`.
- **Claim.** All three **held** (one seed). Logger/encoding now matches occupancy. Forest tax off underground. Next bottleneck named in advance was `depth ≥ 2` / y ≥ 512 — it moved (max y 713). Win is still `floor(y/512) ≥ 2` (y ≥ 1024, packet `depth ≥ 3`).

## 2026-12-22 · e3-mines-peb (train, after e2 SHA)

- **Technique.** Partial-episode bootstrapping (Pardo, Tavakoli, Levdik, Kormushev, ICML 2018). Situation: Hopper-style time-unlimited task with a clock to recycle envs; 316337/316355 timeouts are a large fraction of episodes and `_gae` treats them as death. Mines win is not “finish before T”; `mines_max_steps` is a recycle cap. Sutton: episodic vs continuing (3.3); a timeout is not a terminal of the original MDP. CleanRL ORs the flags; this change is GAE only.
- **Hypothesis.** Mean timeout `return` rises relative to 316355 (less “ending is good”). `reason=died` share does not jump (PEB must not become a death bonus). Died `return` stays ≤ 0.
- **Varied.** `_gae` bootstraps `V(s′)` on `truncated`, zeros only on `terminated`; λ-recursion still cuts at both. Left: Φ, depth encoding, entropy, RND, starts.
- **Log.** 48 episodes. Died 36 / timeout 12 (died share 75% vs e2 71%). Timeout `return` mean −0.76 (316355 −5.69, e2 −1.83). Died `return` mean −1.38; one died `return` +0.17 (gold 63 at y 193, not a Φ death farm). Died `y` mean 355, max **935**. `depth ≥ 2`: 8 episodes (6 died, 2 timeout). No `won`.
- **Claim.** Timeout-return **held**. Died-share “no jump” **held** (75% vs 71%). Died `return` ≤ 0 **did not** (1/36). Deepest occupancy of the night; still short of y ≥ 1024. One seed.

## 2026-12-22 · e4-mines-gamma-f (train, after e2 SHA)

- **Technique.** Potential-based shaping (Ng 1999): `F = γΦ(s′) − Φ(s)`. Grzes 2017: `Φ(s_N)=0` at the stop state (already the death clawback). Situation: e2’s live `F` is `Φ′ − Φ`. Combat `gamma = 0.995`. Sutton: shaping is a transform of `R`.
- **Hypothesis.** Died `return` stays ≤ 0 (γ discount of Φ′ is a smaller step bonus, not a death farm). Mean died `y` is not below e2.
- **Varied.** Lua `F = mines_gamma * phi - prev` with `mines_gamma = 0.995`. Left: GAE, entropy, counts, cap.
- **Log.** 20 episodes. Died 7 / timeout 13. Died `return` all ≤ 0 (mean **−14.2**). Died `y` mean 248 (e2 270). 11/13 timeouts `y<0` (mean timeout y −208). `depth ≥ 1` only 45% of episodes. Max y 538. No `won`.
- **Claim.** Died `return` ≤ 0 **held**. Mean died `y` not below e2 **did not**. `F = γΦ′ − Φ` leaks `−(1−γ)Φ` while sitting at depth, a living cost for being underground; timeouts fled to the forest. Do not stack this on e3.

## 2026-12-22 · e5-mines-entropy (train, after e2 SHA)

- **Technique.** Entropy bonus on the PPO objective (Mnih A3C; Cobbe et al. 2019 Procgen; Andrychowicz 2020 MuJoCo). Situation split: Cobbe measured extra entropy helping *generalization* on a small level set, not sparse-reward depth. Andrychowicz found **no** gain on MuJoCo. This tree is one vanilla mines map, on-policy PPO, `entropy_coef = 0.01` today. Sutton: entropy in the objective is a different \(J\) than expected return (compare SAC).
- **Hypothesis.** Mean died `y` does **not** exceed e2 (entropy is not directed down). `length` spread (std of died `length`) is higher than e2.
- **Varied.** `entropy_coef` 0.05 in `configs/ppo_mines.toml`. Left: Φ, GAE, RND, starts.
- **Log.** 28 episodes. Died 12 / timeout 16. Died `y` mean 295 (e2 270). Died `length` std 916 (e2 979). All 16 timeouts `y<0`. `depth ≥ 1` 36% of episodes. Max y 573. No `won`.
- **Claim.** “Died `y` does not exceed e2” **did not** (295 > 270). “`length` spread higher” **did not** (916 < 979). Timeouts are sky occupancy, same as e4’s forest collapse. Cobbe’s entropy fact was Procgen generalization, not mines depth.

## 2026-12-22 · 316536 · e6-mines-starts (train, on e3 PEB)

- **Run.** Worktree `/home/ad.msoe.edu/grayc/git/mentoring/noita-snaps/e6-mines-starts` at `3ed1099`. 16 envs, 200k, seed 0, `configs/ppo_mines_starts.toml`. 316524 cancelled; 316533 failed: mines `RESTART` called `load_agent_room` with no sidecar, so `start_room` never ran.
- **Technique.** Exploring starts / failure restarts (Sutton 5.3; Zero-Search STS2; AlphaDefect ~50% combat restarts). Situation: e3 dies at y ~900 after reaching `depth ≥ 2`, then the next episode is a new process at forest spawn, so GPI rarely sees the last 90 px. Skills already snapshot on death; mines was ignoring the snap and killing the process. Same-biome teleport is closer to AlphaDefect than Go-Explore (no guaranteed return-to-cell across seeds). Sutton: changing the start distribution changes `μ(s)`.
- **Hypothesis.** Some episode has `reason=won` or packet `depth ≥ 3` (y ≥ 1024). Episodes with `start=failure` are shorter than `start=live` (practice from the bottleneck). Died `return` stays ≤ 0 except gold (e3’s +0.17 pattern).
- **Varied.** `MinesStarts` `failure_p=0.5`, `start_min_depth=2`; keep process and teleport on those snaps. Left: counts, RND, γ-F, entropy, cap, Φ.
- **Log.** 37 episodes, 199424 steps. Died 25 / timeout 12. `start=failure` **1**. Max y **854** (that one failure, timeout, gold 57). Depth ≥ 2: 4. No `won`, no depth ≥ 3. Died `return` all ≤ 0. Failure length 7201 vs live mean 4236.
- **Claim.** won / depth ≥ 3 **did not**. Failure shorter than live **did not** (n=1, and it was the clock). Depth ≥ 2 deaths were too rare to feed the start distribution. Late occupancy drifted west of spawn. One seed.

## 2026-12-22 · 316537 · e7-mines-starts-door (train, on e3 PEB)

- **Run.** Worktree `/home/ad.msoe.edu/grayc/git/mentoring/noita-snaps/e7-mines-starts-door` at `3ed1099`. 16 envs, 200k, seed 0, `configs/ppo_mines_starts_door.toml`. 316525 failed and 316532 cancelled for the same missing-sidecar `RESTART`.
- **Technique.** Zero-Search allocation: restarts in proportion to where runs are lost. e3 lost most episodes at `depth=1` (y ~200–440). Same restore machinery as e6; the one variable is `start_min_depth=1`.
- **Hypothesis.** More `start=failure` rows at `depth=1` than e6. `depth ≥ 3` / `won` is not higher than e6 (door practice is not the 1024 px bottleneck). Died `return` ≤ 0 except gold.
- **Varied.** `start_min_depth=1`. Left: `failure_p`, PEB, Φ, counts.
- **Log.** 45 episodes, 196912 steps. Died 34 / timeout 11. `start=failure` **14** (6 at depth 1 vs e6’s 0). Max y **913** (failure death, gold 73). Depth ≥ 2: 13 (8 failure). No `won`, no depth ≥ 3. Failure mean length 1016 vs live 4706. Died `return` all ≤ 0.
- **Claim.** More failure at depth 1 than e6 **held**. won / depth ≥ 3 not higher than e6 **held** (both 0). Occupancy still moved: failure mean y 569 vs live 321; deepest three deaths are failure (913, 902, 845), 22 px short of e3. One seed.

## 2026-12-22 · e8-mines-counts (train, on e3 PEB)

- **Run.** Worktree `/home/ad.msoe.edu/grayc/git/mentoring/noita-snaps/e8-mines-counts` at `4b7633a`. 16 envs, 200k, seed 0, `configs/ppo_mines_counts.toml`. Job 316553.
- **Technique.** Tabular count bonus `β / √(n+1)` (Bellemare et al. 2016 unvisiting; Sutton 2.7 UCB). Situation: Bellemare’s CTS/PixelCNN was for 42×42 Atari pixels. This tree’s packet `y` is already tabular. e3 occupancy reaches y 935 (`depth` 2) and never `depth ≥ 3` (y ≥ 1024). Packet `depth` bins are 512 px, so the remaining 90 px would share one depth key; the table is `floor(max(0, y) / 64)` instead. Sutton: `i_t` is a different MDP (reward hypothesis 3.2); not PBRS.
- **Hypothesis.** Share of episodes with packet `depth ≥ 3` is above e3’s 0/48. Do not read `return` as success (`i_t` is not in `episodes.csv` `return`).
- **Varied.** `PpoAgent.count_coef = 0.05` on GAE reward only. Left: RE3, RND, `γ`, entropy, starts, Φ, cap.

## 2026-12-22 · e9-mines-gamma (train, on e3 PEB)

- **Run.** Worktree `/home/ad.msoe.edu/grayc/git/mentoring/noita-snaps/e9-mines-gamma` at `4b7633a`. 16 envs, 200k, seed 0, `configs/ppo_mines_gamma.toml`. Job 316554.
- **Technique.** Discount `γ` (Sutton 3.3–3.4; [reward.md](index/reward.md)). Situation: Atari/Procgen PPO often uses 0.99 (~100 steps). This tree’s combat default is 0.995 (~200 agent steps). e3’s deepest deaths are thousands of agent steps from spawn; win is y ≥ 1024. 0.999 is ~1000 agent steps — still shorter than the 8 min clock (7200 agent steps at `action_repeat=4`), longer than 0.995.
- **Hypothesis.** Mean died `y` is above e3’s 355. Watch `depth ≥ 3` / `won` but do not treat them as the named column (horizon change is not an exploration bonus).
- **Varied.** `[ppo] gamma = 0.999`. Left: counts, RE3, entropy, starts, Φ, `F = γΦ′ − Φ`.

## Backlog (one variable each)

| If the next bottleneck is | Technique (index) | Column to move |
| --- | --- | --- |
| Counts farm a 64 px bin (noisy-TV of `1/√n`) | NGU episodic k-NN (Badia 2020); or RE3 k-NN on `sensor_vector` (Seo 2021, A2C MiniGrid) | `depth ≥ 3` on long `length`; do not read `return` |
| Occupancy collapses to the door *within* an episode | NGU episodic k-NN; life-long RND goes to 0 on a small set | `depth ≥ 2` on long `length` |
| Forest tax already off and `y` still stuck | Keep Φ; do not add a death bonus (316281) | died `return` must stay ≤ 0 |
| Overfit one biome seed | Procgen pool size (Cobbe); this world is one vanilla map per process reset | held-out evaluate, not train `return` |
