# Experiment log

One seed is a debug run. Jobs bind a git worktree. Technique pages: [index/](index/README.md). Amounts stay in Lua [agents.md](../agents.md) names. Vanilla path: [noita/](noita/README.md).

## Main stack (`caleb-agent`)

This is the log. Fork new jobs from **this** SHA, not from e3 / e10 / e12.

| Fact | Value |
| --- | --- |
| Terminal | The Work (`ending_game_completed` / `$biome_boss_victoryroom`) |
| Holy mountain | a state (`biome_id` 4), not `won` |
| Φ | `y/512` plus east of x=200 (`mines_east_scale`); `F = Φ′ − Φ`; death keeps `Φ` |
| Forest | same potential (y < 0 is below the door); `per_step` 0 |
| Geometry | mines 13×13 live `RaytraceSurfaces` occupancy, conv encoder |
| Clock | `mines_max_steps` 40 min, PEB on timeout |
| Train | `NUM_ENVS=16` `STEPS=1e6` `configs/ppo_mines.toml` `fast = true` `GamePool` |
| Learner | PPO clip + GAE, `gamma` 0.995, `entropy_coef` 0.01, `action_repeat` 4 |

Folded from **e11** `e0f477e` (The Work; max y **984**, 0 × id 4) and **e14** `66ac687` (40 min clock). e14 finished: 13 timeouts at 2400 s, max y **722**, 0 × id 4 — the clock worked; they did not pass e11’s 984 or the mountain.

Do not restack: death bonus (316281), γ-F (e4), entropy 0.05 (e5), MinesStarts (e6/e7), HM-as-won (e10). Live occupancy is back on this stack with signed Φ and no clawback — not e12’s 8 min / clawback MDP.

## Live (saved latest)

| Job | Variable | Column | Claim |
| --- | --- | --- | --- |
| 316563 e14 `66ac687` | first 40 min clock on The Work SHA | max `length`; max `y` | length held (13 × 2400 s timeout); max y **722** did not beat e11 984; 47 died / 13 timeout; 7 × depth ≥ 2 |
| **316571 e15** `8f0c42c` | `gamma` 0.999 on the 40 min clock | mean died `y`; max `y` vs e14 | did not; died mean y 311 vs e14 297, max y **706**; one died `return` +1.06 (gold 114) — proxy, not mountain |
| **316572 e16** `8f0c42c` | `action_repeat` 2 | max `y`; share `depth ≥ 2` vs e14 | max y **866** beat e14 (one death); depth ≥ 2 3/20 vs 7/60; saved at **620k** not 1e6; last lives `biome_id` 0 |
| **316573 e17** `8f0c42c` | `SEED=1` of the main stack | max `y` vs e14 seed 0 | **did not**; max y 416, **23/23 biome_id 0**, 4 forest timeouts at return −28.8 — e14 is not the stack |
| **316676** `9ca081b` | main stack, `count_coef` 0 | max `y`; `depth ≥ 2`; `biome_id` | 13 died / 14 timeout; max y **260**; **0 × depth ≥ 2**; 27 × `biome_id` 0; second-half y worse (260 → 171) |
| **316680 e18** `acb4c2f-modified` | kitchen sink vs 316676 | max `y`; share `depth ≥ 2`; `kl_stop` | max y **held** (468 vs 260, one timeout); `depth ≥ 2` **did not** (0/24); `kl_stop` not every update (200/488, late 0); 8 died / 16 timeout; **0 × biome_id 4**. Do not restack the kitchen sink as a unit |
| **316743 e19** `9a5ff82-modified` | 13×13 crop + conv; fly/gold/kinds in obs; east Φ | east-of-spawn share; `biome_id` 12; max `y`; `depth ≥ 2` vs 316680 | **held**: last-10% east 100% vs 0%; `biome_id` 12 on 86/99 episodes (0/24); `depth ≥ 2` 40/99 (0/24); max y **1074** / trace **1101** vs 468; **1 × biome_id 4** (ep 36 died y 1074 gold 55). Gold>0 on 80/99. One seed |
| **316848 e22** `86f1bc4-modified` | mines-only dump/train/reset (no skills, no SIL) | last-10% east; `biome_id` 12; `reason=crash` vs 316743 | **held**: last-10% east **100%**, biome 12 **93%** steps / 57/71 eps; 0 crash (55 died / 16 timeout). max y **1159** is desert (biome 0, x=2154), not mountain: **0 × biome 4** (e19 had 1). `depth≥2` 23/71 vs e19 40/99. 13/16 envs reached y≥500; the three deepest deaths are all x>2000 biome 0. One seed |

SHA **`86f1bc4-modified`**. One seed is a debug run. e19 entered the Mines (`biome_id` 12) and one life reached holy mountain (`biome_id` 4). Do not restack e15 γ. e16’s 866 is one episode. e19’s 1074 is one death in the first mountain — not The Work.

Dump **316840** was a live forest spawn scored as a skills cave: v6, 297-dim, 169 cells (87 air / 82 rock), spawn `x=227 y=-79` `biome_id` 0 `fly=1.0` `checks=[]`; east Φ paid and fly drained. Eight restarts were mines `reset()` per cave probe; `living_cost` NOs are cave-room checks (`per_step` 0); hold-right at `x≈720 y=-88` is the mountain face, not a freeze. e19 entered coalmine at `x≈879 y≈-30`.
## Next (one variable off the main stack)

| Run | Technique | Situation | Sutton | Variable | Leave | Hypothesis |
| --- | --- | --- | --- | --- | --- | --- |
| e15 316571 | Discount (Sutton 3.3) | e13 was γ=0.999 on an **8 min** clock; horizon ~1000 agent steps could not use the new episode length | discount / episodic vs continuing | `gamma` 0.999 (`ppo_mines_gamma.toml`) | RE3, counts, occupancy | mean died `y` and max `y` vs e14 |
| e16 316572 | Frame skip (Mnih 2015; Machado 2018); degenerate option of length k | Atari k=4; mines shafts and barrels can need a shorter hold than 4 frames | options (ch. 17) | `action_repeat` 2 (`ppo_mines_repeat.toml`) | entropy, γ, occupancy | max `y`; share `depth ≥ 2` vs e14 |
| e17 316573 | Second seed (Henderson 2018) | e14 is seed 0 of this MDP | on-policy occupancy variance, not a new technique | `SEED=1`, same toml as main | any other knob | max `y` in the same band as e14 — if it is not, e14 is not the stack |
| **e18 316680** `acb4c2f-modified` | Markov `y` in obs (Sutton 3); Huang & Ontañón 2020 mask; AR fire\|aim ([action.md](index/action.md)); Bellemare `1/√n` on `y/64`; epoch-mean KL; GAE `next_info` | 316676/316674: critic fits, `kl_stop` often 1, occupancy stuck at depth 0–1 | Markov obs; on-policy GPI; counts change `R` | kitchen sink (not one knob): `x/512` `y/512` `shop_legal` in `sensor_vector`; shop mask; aim after fire; `count_coef` 0.05; KL epoch-mean; bootstrap `next_info` | Lua Φ amounts, γ, entropy, `action_repeat`, The Work terminal | vs 316676: max `y` held (468 vs 260); `depth ≥ 2` did not (0/24); `kl_stop` not every update; `reason` died/timeout |
| **e19 316743** `9a5ff82-modified` | Egocentric tile crop (Mario WRAM 2026); PBRS east (Ng 1999); fly / wallet gold / enemy filename ids (Sutton Markov) | e18: 95% of steps `x<100`, unpaid `Δx`, 5×5 keyhole | Markov obs; reward hypothesis | not one knob: packet v6 13×13 + conv; fly; wallet gold; enemy kinds; Φ east of x=200 | γ, entropy, `action_repeat`, The Work terminal | vs 316680: east share **held** (57% steps / 89% episodes vs 0.6% / 0%); `biome_id` 12 **held** (86/99 vs 0/24); max `y` **held** (1074 vs 468); `depth ≥ 2` **held** (40/99 vs 0). Last 10% 100% east, 98% id 12. One HM visit. Do not treat as an isolated crop |
| **e20 316843** | Fast-mode particle freeze / mines seed / empty-slot encoder | cancelled before a claim | — | — | — | not a result |
| **e21 316844/316845** | SIL (Oh 2018) | cancelled; overengineered reuse of e19 lives | — | — | — | not a result |
| **e22 316848** dump **316847** | Mines-only dump/train/reset (no skills world, no SIL) | 316840 looked dead because dump ran cave probes on a live mines spawn; SIL copied good lives without restore | on-policy PPO; MinesStarts by process kill | drop skills catalog, dump-all, SIL knobs | Φ, crop, γ, entropy, `action_repeat`, death bonus, MinesStarts restore | vs 316743: last-10% east and `biome_id` 12 stay high; `reason=crash` does not rise. One seed is a debug run. Dump 316847: spawn `x=227 y=-80` depth 0 biome 0 fly 1.0, 169 cells, `checks=[]` |
| **e23 316854** | Own elite mix (Oh 2018 situation, not the SIL loss) | 316848: env 7 reached y≈1019 more than once; other envs stayed ≤598; PPO discards that life after one batch; Lua `return` ranks the desert walk | on-policy μ(s) (Sutton ch. 9) | `elite_mix = 1` (deepest finished life, `num_steps` slice, MC \(G-V\)) | Φ, counts, γ, entropy, `action_repeat`, SIL loss, east-cap, MinesStarts | vs 316848: **count of envs** with max y≥500 and share of deaths with `depth≥2` rise; Lua `return` does not collapse. One seed. Mid-run: locked `elite_y`=784 at collapsed mines (id 3); 0 biome 12 |
| **e24** | Crafter achievement graph (Hafner 2021) as elite key; Oh 2018 mix unchanged | e23 cloned west alt-mines by max y; 316848 Φ-farmed desert; Crafter/VPT pay named first-unlocks on several branches, not max depth | on-policy μ(s) (Sutton ch. 9); selection is not R | elite key `(path rank, unlock count, y)`; graph in [achievements.md](noita/achievements.md) | Φ, Lua +1, Moon aux, east-cap, packet v6, Agent CLI | vs 316854: champion is `enter_mines` (metric `elite_achievement`), never id 3 / desert; vs 316848: among biome-12 lives, `elite_unlocks` includes wand/gold nodes. `reason=won` not expected. One seed |
| **e25** | Markov obs (Sutton 3.5); include the hidden timer ([state.md](index/state.md) partial observability) | drowning is `air_in_lungs` then suffocation; v6 had wet/water/hp but not remaining air, so “surface” was not Markov | Markov observation | packet `air` (`air_in_lungs / air_in_lungs_max`, v7) on `sensor_vector` | Lua +1, drown achievement, Φ, elite key, Moon aux, east-cap, γ, entropy | vs e24: share of `reason=died` with last `air` < 0.2 falls (episodes.csv `air`); mean died `y` holds. One seed |
| **e26** | PPO trust region / epoch-mean `target_kl` (Schulman 2017; Huang 2022) | e25: `kl_stop=1` every update, entropy 8→1.2; elite actions from a frozen champion explode k1 and abort GPI | on-policy GPI; clip/KL is for the sampling π | `target_kl` halt on live rows only; `elite_mix=1` stays in the clip loss | Φ, counts, γ, entropy 0.01, Lua, air, elite key, `action_repeat` | vs e25: `kl_stop` fraction < 1; last-10% `entropy` > ~3; share of `died` with `y≥800` rises. One seed |
| **e27** | Invalid-action mask (Huang & Ontañón 2020); AR fire\|aim ([action.md](index/action.md)) | e26 env 10: fire ~50%, aim aligned <30° on 10% of fire, 17 min on one 0.4 hp enemy; enemy `dx,dy` already in the packet; mines `enemy_kill` is 0 and unused | Markov obs already has the target; mask redefines π(aim\|s, fire) | `aim_bin` logits masked to ±1 bin of nearest packed enemy when fire is on | Lua `enemy_kill`, fire/wand cast, Φ, air, elite, KL live, `action_repeat` | vs e26: among `fire=1` and `enemies_alive>0` trace rows, circular `|aim_bin − atan2 bin| ≤ 1` rises from ~10% to >80%. Episode `first_kill` / gold is not expected to rise while mana stays at max (fire still a dry click). One seed |
| **e28** | Issued action is the MDP action (Sutton 3.1; [action.md](index/action.md) lockstep) | e26/e25/e24: fire ~50% of steps, `mana == mana_max` on every row; agent set `ControlsComponent.enabled=false` then wrote `mButtonDownFire` | if $A_t$ does not change $S'$, fire is not in the MDP | wand use: `enabled=true`, `mForceRefresh` on slot, `mButtonFrameFire` each hold frame | Lua `enemy_kill`, aim mask already in tree, Φ, elite, KL live | **did not**; 16/16 frozen at spawn x=227 biome 0, 0 mana spend. `enabled=true` let the engine eat buttons. Cancelled 316886 |
| **e29** | Same Sutton 3.1: fire must change $S'$ | e28 freeze; e26 dry click with `enabled=false` | lockstep $A_t$ | Lua `GameShootProjectile` for loadout `LIGHT_BULLET`/`BOMB` + mana subtract; `enabled` stays false | Lua `enemy_kill`, Φ, elite | dump **316958**: some `kind=fire` frame had `mana < mana_max` (wand recharge fills the last row); walk `x` 227→267. Train next: share of `fire=1` trace rows with `mana < mana_max` > 0 and agents leave x=227. One seed |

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
