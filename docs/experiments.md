# Experiment log

One seed is a debug run. Jobs bind a git worktree. Technique pages: [index/](index/README.md). Amounts stay in Lua [agents.md](../agents.md) names.

Aborted (not results): 316320 disk-full; 316323 idle-table cancelled; 316328 old Python cancelled; 316524/316525/316532/316533 e6/e7 sidecar `RESTART`; 316553 e8 counts / 316554 e9 γ cancelled (goal was still y ≥ 1024).

| Job | Variable | Column | Claim |
| --- | --- | --- | --- |
| 316325 play | random occupancy | `reason`, `depth` | no `won`; `depth` 0 |
| 316337 e1 integer Φ | integer-depth PBRS + clawback | died `return` ≤ 0; `depth` ≥ 1 | return held; depth did not (bin 512 px) |
| 316355 e1 `Φ ∝ y` | continuous y-PBRS | `depth` not all 0; died `return` ≤ 0 | return held; `depth` still 0 (logger `floor(y/512)`) |
| 316376 e2 `49ac489` | packet `depth` 0 iff `y<0`; forest-only `per_step` | died `depth` ≥ 1; died `return` ≤ 0; mean died `y` | held; max y 713 |
| 316377 e3 `f724da4` | PEB on `truncated` | timeout `return`; not more `died` | held; deepest y **935**; no `won` |
| 316378 e4 `f2d3289` | `F = γΦ′ − Φ` on e2 | died `return` ≤ 0; mean died `y` | return held; occupancy collapsed to forest — do not stack on e3 |
| 316382 e5 `7daf38b` | `entropy_coef` 0.05 on e2 | mean died `y`; `length` spread | neither as written; timeouts in the sky |
| 316536 e6 `3ed1099` | exploring starts `depth ≥ 2` | `won` or `depth ≥ 3` | did not; 1 failure start, max y 854 |
| 316537 e7 `3ed1099` | same, `start_min_depth=1` | `depth ≥ 3` / `won`; more door failures | door count held; no win; max y 913 |
| 316553 e8 `4b7633a` | Bellemare `1/√n` on `y/64` | share `depth ≥ 3` | cancelled |
| 316554 e9 `4b7633a` | `gamma` 0.999 | mean died `y` vs e3 355 | cancelled |
| 316556 e10 `7942b78` | `won` = first holy mountain | `reason=won`; `biome_id` not all 0 | running (HM1 terminal; cannot be the campaign optimum) |
| **316560 e11** `e0f477e` | `won` = The Work (`ending_game_completed` / `$biome_boss_victoryroom`); mountains stay on the path | `biome_id` 4 (holymountain) with `reason` not `won`; later `biome_id` 5+; `reason=won` only at The Work | running dh-node4 |
| **316561 e12** `77bf89d` | mines 5×5 `RaytraceSurfaces` occupancy (air/rock/liquid); skills tiles unchanged | max died `y` vs e11; `biome_id` 4 without `won` | queued |
| **316562 e13** `e0f477e` | `gamma` 0.999 (`ppo_mines_gamma.toml`) | mean died `y` vs e11; timeout `length` | queued |
| **316563 e14** `66ac687` | `mines_max_steps` 40 min; `STEPS=1e6` so one env can use the clock | max `length`; max `y`; timeout share vs e11 | queued |

Keep every diverged run. Watch **316560** for mountain-as-state. e12–e14 are one-variable forks of `e0f477e` (The Work won). `reason=won` this afternoon is not expected. No death bonus (316281). No counts, γ-F, entropy 0.05, or starts restack.

## Campaign (one variable per run)

Vanilla path: Mines → HM → Coal Pits → HM → Snowy Depths → HM → Hiisi Base → HM → Jungle → HM → Vault → HM → Temple of the Art → Laboratory (`boss_arena`, Sampo, Kolmisilmä) → The Work (`boss_victoryroom`). Φ = y/512 already points down that chain if the episode is not cut at HM1. γ=0.995 horizon is ~13 s of game time; the 8 min cap with PEB is the practical objective until a later clock/γ run.

| Run | Technique | Variable | Leave |
| --- | --- | --- | --- |
| e11 316560 | Reward hypothesis / chess-captures (Sutton 3.2); PBRS y still on | terminal = The Work | timeout, γ, occupancy, entropy, starts |
| e12 316561 | Egocentric tiles (Mario WRAM); discrete cell class | mines 5×5 from `RaytraceSurfaces` | FFI `ChunkMap` |
| e13 316562 | Discount (Sutton 3.3) | `gamma` 0.999 | restack γ-F |
| e14 316563 | Timeout vs truncation (Pardo) | `mines_max_steps` 40 min + `STEPS=1e6` | treating timeout as death |
| later | Options (Sutton 17); HiSTEVE workshop split | HM shop as an option, not a terminal | skills-table idle |
| later | Exploring starts (Sutton 5.3) only after a restore that is not the e6 sidecar | failure snapshots *in* later biomes | MinesStarts as written |

200k PPO will not beat Kolmi. e11 is the first MDP whose optimum *is* the ending.
