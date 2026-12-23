# Experiment log

One seed is a debug run. Jobs bind a git worktree. Technique pages: [index/](index/README.md). Amounts stay in Lua [agents.md](../agents.md) names. Vanilla path: [noita/](noita/README.md).

## Main stack (`caleb-agent`)

This is the log. Fork new jobs from **this** SHA, not from e3 / e10 / e12.

| Fact | Value |
| --- | --- |
| Terminal | The Work (`ending_game_completed` / `$biome_boss_victoryroom`) |
| Holy mountain | a state (`biome_id` 4), not `won` |
| Φ | `mines_depth_scale × y/512` (signed); `F = Φ′ − Φ`; death keeps `Φ` |
| Forest | same potential (y < 0 is below the door); `per_step` 0 |
| Geometry | mines 5×5 live `RaytraceSurfaces` occupancy |
| Clock | `mines_max_steps` 40 min, PEB on timeout |
| Train | `NUM_ENVS=16` `STEPS=1e6` `configs/ppo_mines.toml` `fast = true` `GamePool` |
| Learner | PPO clip + GAE, `gamma` 0.995, `entropy_coef` 0.01, `action_repeat` 4 |

Folded from **e11** `e0f477e` (The Work; max y **984**, 0 × id 4) and **e14** `66ac687` (40 min clock). e14 finished: 13 timeouts at 2400 s, max y **722**, 0 × id 4 — the clock worked; they did not pass e11’s 984 or the mountain.

Do not restack: death bonus (316281), γ-F (e4), entropy 0.05 (e5), MinesStarts (e6/e7), HM-as-won (e10). Live occupancy is back on this stack with signed Φ and no clawback — not e12’s 8 min / clawback MDP.

## Live (all saved latest, 0 × `biome_id` 4)

| Job | Variable | Column | Claim |
| --- | --- | --- | --- |
| 316563 e14 `66ac687` | first 40 min clock on The Work SHA | max `length`; max `y` | length held (13 × 2400 s timeout); max y **722** did not beat e11 984; 47 died / 13 timeout; 7 × depth ≥ 2 |
| **316571 e15** `8f0c42c` | `gamma` 0.999 on the 40 min clock | mean died `y`; max `y` vs e14 | did not; died mean y 311 vs e14 297, max y **706**; one died `return` +1.06 (gold 114) — proxy, not mountain |
| **316572 e16** `8f0c42c` | `action_repeat` 2 | max `y`; share `depth ≥ 2` vs e14 | max y **866** beat e14 (one death); depth ≥ 2 3/20 vs 7/60; saved at **620k** not 1e6; last lives `biome_id` 0 |
| **316573 e17** `8f0c42c` | `SEED=1` of the main stack | max `y` vs e14 seed 0 | **did not**; max y 416, **23/23 biome_id 0**, 4 forest timeouts at return −28.8 — e14 is not the stack |

SHA **`8f0c42c`**. One seed is a debug run. Nobody reached holy mountain. Do not restack e15 γ. e16’s 866 is one episode. e17 says seed 0 occupancy is luck.

## Round 1 (3 seeds each)

Started 2026-12-22. PPO, `configs/ppo_mines.toml`, 5M agent steps, 16 fast games per seed, one node per arm, on main after #16 and #17. Runs before #16 are not a baseline for these.

| Arm | Technique | Situation | Sutton | Variable | Hypothesis |
| --- | --- | --- | --- | --- | --- |
| A | none | 1M steps gave 20 to 23 finished attempts per seed (316666) | on-policy occupancy | none | more attempts than 316666; is 5M steps enough to leave the start? |
| B | Time limits (Pardo 2018) | 46 of 63 attempts in 316666 ended at the 40 min clock; e11 ran on 8 min | truncation, 3.3 | `mines_max_steps` 8 min (branch `round-1-clock`) | more attempts, larger share with depth ≥ 2 |
| C | Counts (Bellemare 2016) | e8 was the same variable but was cancelled | bonus changes R, 2.7 | `count_coef` 0.05 | larger share with depth ≥ 2, less time above ground |
| D | Frame skip (Machado 2018) | e16 reached y 866 with one seed | options, ch. 17 | `action_repeat` 2 | larger share with depth ≥ 2 |

Columns: deepest `y` per attempt (`trace.csv`), share of attempts with depth ≥ 2, `reason=timeout` share, share of steps above ground. 5M steps in D is half the game time of the others, and with the same `gamma` it also looks half as far ahead in game time. B sees more attempts for the same steps, which is the point of it, but its attempts are also shorter, so compare depth per game minute as well.

## Round 2: the new state (3 seeds)

Started 2026-12-22. Same as arm B (8 minute clock, `configs/ppo_mines.toml`, 5M steps, 16 fast games per seed). Arms A and C were stopped at 2.5M to 2.7M steps to free nodes: their agents were moving back to the surface.

| Arm | Technique | Situation | Sutton | Variable | Hypothesis |
| --- | --- | --- | --- | --- | --- |
| S | State the agent can act on (Markov property) | 138 of 146 round 1 deaths had the damage pattern of drowning, and the state had no air, flight energy or exact depth; stains, ray materials and enemy type never changed | state and observation, 3.1 and 17.3 | packet v6 (branch `agent-state`) | fewer drownings per attempt and a larger share with depth ≥ 2 than B |

The state changes as one block (new inputs, 512 px rays, repairs, removed ray materials), so a difference from B can't be credited to one input.

## Round 3: entrance reward (3 seeds)

Started 2026-12-22. Same as arm S (packet v6, 8 minute clock, `configs/ppo_mines.toml`, 5M steps, 16 fast games per seed).

| Arm | Technique | Situation | Sutton | Variable | Hypothesis |
| --- | --- | --- | --- | --- | --- |
| E | Potential-based shaping (Ng 1999) with a different Φ | The agents go west into a valley without a mine: in 8 of 9 runs 95 to 99% of the steps are west of x 150. `Φ = y / 512` pays for that, and charges for the climb at the start of the hall to the mine. Every attempt past x 713 reached the mine | the reward has to say what we want, 3.2 | `Φ` is minus the distance to the entrance in the Forest and the depth below it elsewhere (branch `entrance-reward`) | a larger share of attempts reach the mine (`biome_id` not 0) and depth ≥ 2 than S |

`Φ` depends on `x`, so the state also gets `x` from the entrance. The two change together. Returns can't be compared with S; use the share that reach the mine, the deepest `y` in the mine and depth ≥ 2.

## Next (one variable off the main stack)

| Run | Technique | Situation | Sutton | Variable | Leave | Hypothesis |
| --- | --- | --- | --- | --- | --- | --- |
| e15 316571 | Discount (Sutton 3.3) | e13 was γ=0.999 on an **8 min** clock; horizon ~1000 agent steps could not use the new episode length | discount / episodic vs continuing | `gamma` 0.999 (`ppo_mines_gamma.toml`) | RE3, counts, occupancy | mean died `y` and max `y` vs e14 |
| e16 316572 | Frame skip (Mnih 2015; Machado 2018); degenerate option of length k | Atari k=4; mines shafts and barrels can need a shorter hold than 4 frames | options (ch. 17) | `action_repeat` 2 (`ppo_mines_repeat.toml`) | entropy, γ, occupancy | max `y`; share `depth ≥ 2` vs e14 |
| e17 316573 | Second seed (Henderson 2018) | e14 is seed 0 of this MDP | on-policy occupancy variance, not a new technique | `SEED=1`, same toml as main | any other knob | max `y` in the same band as e14 — if it is not, e14 is not the stack |

Log for every job: `episodes.csv` columns `reason`, `return`, `length`, plus `y` / `biome_id` / `depth`. `reason=won` is not expected until The Work. One seed is a debug run; a claim that the stack reaches the mountain needs ≥3 seeds.

FFI `ChunkMap`, HM shop-as-option, and exploring starts wait on a restore that is not the e6 sidecar.

## Archive (keep the runs, do not restack)

Aborted (not results): 316320 disk-full; 316323 idle-table cancelled; 316328 old Python cancelled; 316524/316525/316532/316533 e6/e7 sidecar `RESTART`; 316553 e8 counts / 316554 e9 γ cancelled (goal was still y ≥ 1024).

| Job | Variable | Column | Claim |
| --- | --- | --- | --- |
| 316325 play | random occupancy | `reason`, `depth` | no `won`; `depth` 0 |
| 316337 e1 integer Φ | integer-depth PBRS + clawback | died `return` ≤ 0; `depth` ≥ 1 | return held; depth did not (bin 512 px) |
| 316355 e1 `Φ ∝ y` | continuous y-PBRS | `depth` not all 0; died `return` ≤ 0 | return held; `depth` still 0 (logger `floor(y/512)`) |
| 316376 e2 `49ac489` | packet `depth` 0 iff `y<0`; forest-only `per_step` | died `depth` ≥ 1; died `return` ≤ 0; mean died `y` | held; max y 713 |
| 316377 e3 `f724da4` | PEB on `truncated` | timeout `return`; not more `died` | held; deepest y **935**; no `won` |
| 316378 e4 `f2d3289` | `F = γΦ′ − Φ` on e2 | died `return` ≤ 0; mean died `y` | return held; occupancy collapsed to forest — do not stack |
| 316382 e5 `7daf38b` | `entropy_coef` 0.05 on e2 | mean died `y`; `length` spread | neither as written; timeouts in the sky |
| 316536 e6 `3ed1099` | exploring starts `depth ≥ 2` | `won` or `depth ≥ 3` | did not; 1 failure start, max y 854 |
| 316537 e7 `3ed1099` | same, `start_min_depth=1` | `depth ≥ 3` / `won`; more door failures | door count held; no win; max y 913 |
| 316553 e8 `4b7633a` | Bellemare `1/√n` on `y/64` | share `depth ≥ 3` | cancelled |
| 316554 e9 `4b7633a` | `gamma` 0.999 | mean died `y` vs e3 355 | cancelled |
| 316556 e10 `7942b78` | `won` = first holy mountain | `reason=won`; `biome_id` not all 0 | no `won`; `biome_id` 12 worked; max y 691 |
| 316560 e11 `e0f477e` | `won` = The Work | `biome_id` 4 without `won` | no id 4; max y **984** (ep 31 died, still coalmine) — beat e3 935 |
| 316561 e12 `77bf89d` | mines 5×5 `RaytraceSurfaces` occupancy | max `y` vs e11 | did not; 6 forest timeouts at return −5.76 — do not restack |
| 316562 e13 `e0f477e` | `gamma` 0.999 on 8 min clock | mean died `y` vs e11 | did not; max y 652, later timeouts near the door |
