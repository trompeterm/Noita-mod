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

## Rooms to Mines transfer (night of Dec 23, local branch `overnight`)

All arms use the same commit, the same senses and the same learner (`configs/transfer_*.toml`), with 3 seeds of 16 games each. The commit also fixes the wand, which had never fired in any earlier run, so older rows are not a baseline.

| Arm | Technique | Situation | Sutton | Variable | Hypothesis |
| --- | --- | --- | --- | --- | --- |
| n1-real | PPO from scratch | the Mines only, 8M moves | on-policy control with approximation (ch. 13) | none, this is the reference | reaches the mine and gets deeper over training |
| n1-rooms | curriculum transfer (Narvekar 2020) | 3M moves in generated mine rooms, then 5M in the Mines | same task class, different start distribution | where the first 3M moves are spent | after 8M total moves it gets deeper than n1-real |
| n1-skills | same | 1.5M moves in the older skill rooms, then the Mines (first try with 3M stopped when its node ran out of memory) | same | which rooms | gains less than n1-rooms, because those rooms have goals the agent cannot see |
| n2-real_stall | shorter episodes | n1-real, but a life ends after 900 moves without a new 64 px cell | time limits as truncation (ch. 3.3) | `stall_limit` | gets deeper than n1-real at equal moves, because fewer moves are wasted |
| n3-real_stall | same as n2 | n2 with the inventory panel kept shut | same | whether perks can be taken | goes further once it reaches the Holy Mountain |
| n4-aim | invalid-action mask (Huang & Ontañón 2020) | n3, but while an enemy is in sight, shots go within one 15° step of the nearest one; each enemy also gets an in-sight input | the policy is only defined over useful actions | the mask and the in-sight input | gets deeper than n3 at equal moves, because in n2 shots were aimed almost at random |
| n4-range | curriculum transfer | n4-aim after 1M moves in firing ranges (`course = "range"`) | same task class, different start distribution | where the first 1M moves are spent | gets deeper than n4-aim at equal Mines moves |
| n4-range_mixed | mixed start distribution | n4-aim with 4 of the 16 games in firing ranges the whole time | exploring starts (ch. 5.3) | training the skill alongside the Mines instead of before | gets deeper than n4-range at equal Mines moves, because the skill is not forgotten |
| n6-fight | reward design | n4-aim, but only damage and kills by the agent's own hits pay, counting fire, toxic and poison damage for 10 s after a hit: 0.5 per hp and 0.5 per kill (`fight = true`) | reward says what, not how (ch. 3.2) | the combat reward | more kills per life than n4-aim at equal moves, at some cost in depth |
| n6-range_fight | curriculum transfer | n6-fight started from the n4-range agents after their 1M moves in firing ranges | same task class, different start distribution | where the first 1M moves are spent | more kills per life than n6-fight at equal Mines moves |
| n7-view | state design | n4-aim, but the state holds what each carried wand can do now (damage, blast radius, dig radius, reach, casts left) instead of the held wand's spell numbers | the state must hold what the choice depends on (ch. 3.5) | the wand part of the state | holds the bomb wand more often than n4-aim and gets at least as deep |
| n7-wand | mixed start distribution | n7-view with 4 of the 16 games in wand rooms (`course = "wand"`): far enemies, a group, or a rock floor, with one wand that suits and one that does not, in random slots | exploring starts (ch. 5.3) | where a quarter of the moves are spent | picks the right wand in unseen rooms, and in the Mines uses more than one wand and kills more per life than n7-view at equal Mines moves |
| n8-far | discount (ch. 3.3) | n7-view with `gamma` 0.999: rewards count for about 67 s instead of 13 s | the return should cover what the choice affects | `gamma` | gets deeper and dies less than n7-view at equal moves; e13 and e15 saw no gain, but those agents could not aim |
| n8-health | reward design | n7-view, but health is worth `2 * sqrt(hp / 4)`: losing all of it costs 2 instead of 0.8, the last quarter costs 1, and healing pays (`health = true`) | reward says what, not how (ch. 3.2) | the health part of the reward | dies less and kills more per life than n7-view, at some cost in depth early on |
| n8-memory | partial observability (ch. 17.3) | n7-view with a recurrent layer of 128 units for the policy and the value, trained on spans of 32 moves (`memory = true`) | state built from the history | the recurrent layer | gets deeper than n7-view at equal moves |
| n9-memory_far | partial observability and discount (ch. 17.3, 3.3) | n8-memory with `gamma` 0.999 (`transfer_memory_far.toml`) | a longer return only helps if the state holds what led up to it | `gamma` against n8-memory, the recurrent layer against n8-far | reaches the Holy Mountain as often as n8-memory and gets below it more often than n8-far at equal moves |
| n10-view, n10-memory | same as n7-view and n8-memory | two more seeds of each (3 and 4), trained to about 7M moves | same | the recurrent layer | n8-memory's gain in reaching the Holy Mountain holds with more seeds and more moves |
| n11-holy | exploring starts (ch. 5.3) | n7-view with 4 of the 16 games starting every life in the Holy Mountain, at one of two spots on the way to its exit (`holy_every = 4`) | the agent rarely sees the exit from a normal start | where a quarter of the lives start | from normal starts in unseen worlds, gets below the Holy Mountain more often than n7-view at equal moves, in every seed |
| n11-memory_holy | exploring starts and partial observability | n8-memory with the same starts (`transfer_memory_holy.toml`) | same | where a quarter of the lives start, against n8-memory | reaches the Holy Mountain as often as n8-memory and gets below it more often |
| n12-pickup | bug fix | n8-memory, but the interact button really picks a wand up. Before, Noita's screen for comparing wands paused the game, and the life ended as a crash (`transfer_memory.toml` at c85068b) | an action must do what the agent thinks it does | whether wands can be picked up | fewer lives end as a crash than in n8-memory, and it gets at least as deep |
| n13-state | state design | n12-pickup, and the state also holds the 6 nearest shots that can hurt us (own bombs included), the 6 nearest things on the ground, and one input per area (`transfer_memory.toml` at 4b52213) | the state must hold what the choice depends on (ch. 3.5) | the three state changes together; if they help, each one gets its own arm | dies less by shots and own bombs than n12-pickup, and carries more wands |
| n14-health | reward design | n13-state, but health is worth `2 * sqrt(hp / 4)` as in n8-health (`transfer_memory_health.toml`) | reward says what, not how (ch. 3.2) | the health part of the reward | loses less health per kill and dies less than n13-state at equal moves. If it hides instead, more lives end by stalling and kills drop (cowardice, Bakos & Davoudi 2022) |
| n14-foresight | auxiliary prediction (Dosovitskiy & Koltun 2017, Jaderberg 2017) | n13-state, and the shared layer also predicts the health lost, the damage dealt and the depth gained over the next 8, 32 and 64 moves (`transfer_memory_foresight.toml`) | many predictions about the future are knowledge about the world (ch. 17.1, 17.2) | the prediction loss | loses less health per kill than n13-state at equal moves |
| n14-holy | exploring starts (ch. 5.3) | n13-state with 4 of the 16 games starting every life in the Holy Mountain (`transfer_memory_holy.toml`). n11-memory_holy never got to train | the agent rarely sees the exit from a normal start | where a quarter of the lives start | from normal starts in unseen worlds, gets below the Holy Mountain more often than n13-state at equal moves |
| n15-map | state representation (ch. 9.5, 17.3) | n13-state plus a 32 by 32 map of solid and liquid cells, 8 px each, centred on the player (branch `night-map`, packet v12). The map's output starts at zero, so the actor starts equal to n13-state's with the same seed. The critic's first layer is wider, so its start differs | the rays stop at the first wall and the 5 by 5 patch reaches 32 px, so the way over the ledge before the Holy Mountain exit is not in the state | the map | from normal starts in unseen worlds, seeds 1 and 2 get below the Holy Mountain, which n13-state does not at equal moves |
| n16-mapholy | state representation with exploring starts (ch. 5.3, 9.5) | n15-map with 4 of the 16 games starting every life in the Holy Mountain (`transfer_memory_holy.toml` on branch `night-map`) | practice may teach the exit sooner when the way over the ledge is in the state | where a quarter of the lives start, against n15-map; the map, against n14-holy | from normal starts in unseen worlds, gets below the Holy Mountain more often than both n15-map and n14-holy at equal moves |
| n17-lowlr | step size (ch. 9.6, 13.7) | n15-map with `learning_rate` 1e-4 instead of 3e-4 (`transfer_memory_lowlr.toml` on `night-map`). In the n12 to n14 runs, 74 to 96% of the updates in the first 3M moves stopped early because the policy had moved past its limit | an update that stops early uses only part of its moves | `learning_rate` | fewer updates stop early than in n15-map, and in unseen worlds at 4M moves it gets past 512 and into the Holy Mountain more often |
| n17-loosekl | how far one update may move the policy (Schulman 2017) | n15-map with `target_kl` 0.03 instead of 0.015 (`transfer_memory_loosekl.toml`) | same | `target_kl` | same as n17-lowlr. If training turns unstable instead, entropy or depth drops suddenly |
| n18-all | combination | n15-map with Holy Mountain practice and look-ahead (`transfer_memory_all.toml`), 15M moves, seeds 0, 1 and 2. The learning rate falls over 15M moves instead of 8M, so its 4M save is not a matched comparison | each part helped with the exit in at least one seed | none, this is the long run | at 15M moves it reaches the Holy Mountain more often than at 4M |
| n19-fuse | state design | n15-map, but each live shot also carries the frames until it goes off and whether it is the agent's own (packet v14) | the state should hold what the next reward depends on (Markov state, ch. 3.5) | the two shot inputs | less damage from its own bombs, and more lives past the first Holy Mountain than n15-map at 4M. Own bombs were 61% of explosion damage |
| n19-fair | reward design | n15-map, but losing health costs 0.5 per hp instead of 0.2, the same as dealing damage earns, and only the agent's own damage pays (`fair = true`) | reward says what, not how (ch. 3.2) | the damage part of the reward | loses less health per life than n15-map at 4M, perhaps with fewer kills |
| n20-both | combination | n15-map with both n19 changes: the shot timer and the even damage reward (`transfer_memory_fair.toml` at 48c8090), 4M moves, seeds 0, 1 and 2 | the reward gives a reason to avoid its own blasts and the state shows them coming (ch. 3.2, 3.5) | the timer against n19-fair, the reward against n19-fuse | keeps using the bomb wand (median shots per life by seed: n19-fair 0, 1, 0; n15-map 3, 62, 5), with less damage from its own bombs than n15-map and fewer stalls than n19-fair |
| n21-holy | control | n15-map with Holy Mountain practice on packet v15 (`transfer_memory_holy.toml` at 21d6922), 4M moves, seeds 0, 1 and 2. v15 lets the agent see and use the shop: ground spells show their powers, the heart no longer looks like the spell refresh, bought spells can be loaded into the held wand, a fourth wand swaps with the held one, and shop wands cost gold | the state should hold what the next reward depends on (Markov state, ch. 3.5) | none, this is the control for the next two | rarely heals in the Holy Mountain, because healing earns nothing |
| n21-heal | reward design | n21-holy, but gaining health earns 0.2 per hp, the same as losing it costs, and practice starts are at 25, 50 or 75 health on the left of the heart (`heal = true`) | reward says what, not how (ch. 3.2); exploring starts (ch. 5.3) | healing is worth something | a larger share of Holy Mountain visits under 60% health end healed than in n21-holy, and more lives get past the second area |
| n21-shop | reward design | n21-heal, but the first pick-up of each perk earns 1.0 and each purchase 0.3, and practice starts have 0, 100, 200 or 300 gold (`shop = true`) | reward says what, not how (ch. 3.2). This one does say how, so it may buy without using what it buys | the perk and purchase rewards | takes a perk in most Holy Mountain visits, without getting less deep than n21-heal |
| n22-base | control | n21-shop without the purchase reward: healing earns 0.2 per hp and the first pick-up of each perk 1.0 (`transfer_memory_shop.toml` at bd393c5), 4M moves, seeds 0, 1 and 2 | reward says what, not how (ch. 3.2) | none, this is the control for the next two | heals and takes perks like n21-shop |
| n22-blast | reward design | n22-base, but health lost to its own explosions costs 0.5 per hp in total instead of 0.2 (`own_blast = 0.3`, `transfer_memory_blast.toml`). Other damage costs the same as before | reward says what, not how (ch. 3.2) | the cost of its own explosions | fewer self-hits per bomb than n22-base (30% in n21-heal) with about as many bombs per life (2.1 in the Mines). It has failed if bombs per life collapse and stalls rise, as in n19-fair and n20-both. Reaching the first Holy Mountain is secondary: 3 seeds of 48 worlds only show changes of about 15 points |
| n22-blast-high | reward design | n22-blast at 1.0 per hp in total (`own_blast = 0.8`, `transfer_memory_blast_high.toml`) | reward says what, not how (ch. 3.2) | the size of the cost | fewer self-hits than n22-blast, but more likely to stop using bombs |
| n23-kills | reward design | n22-base, but only the agent's own hits pay: 0.5 per hp and 0.5 per kill (`fight = true`, `transfer_memory_kills.toml`), 4M moves, seeds 0, 1 and 2. n22-base also pays for damage others do and nothing for kills | reward says what, not how (ch. 3.2) | the combat reward | more own kills per life than n22-base, without getting less deep |
| n23-kills_time | reward design | n23-kills, but dying costs 1.0 and each move 0.001 (`transfer_memory_kills_time.toml`) | reward says what, not how (ch. 3.2). A cost per move lowers every living state by about 0.001 / (1 - gamma) = 0.2, because a stalled life is cut off and still counts its future value | the death and move costs, against n23-kills | dies less than n23-kills. It has failed if more lives stall, which the move cost is not expected to prevent |
| n23-kills_stall | reward design | n23-kills, but dying costs 1.0 and stalling (900 moves without a new area) costs 1.0 (`transfer_memory_kills_stall.toml`) | reward says what, not how (ch. 3.2) | the stall cost, against n23-kills_time | dies less than n23-kills without stalling more |
| n24-base | control | n22-base again on the merged code (`transfer_memory_shop.toml`), 4M moves, seeds 0 to 4, tested in 96 unseen worlds per seed instead of 48. n22-base ran before the merge, so it is not the control for the next two | reward says what, not how (ch. 3.2) | none, this is the control for the next two | same depth and deaths as n22-base |
| n24-bomb | exploring starts | n24-base, but in 4 of the 16 games a live bomb leaves the agent in a random direction 1 s into the life and every 10 s after that, down to y=1000 (`bomb_every = 4`, `transfer_memory_bomb.toml`). It has the same fuse, blast, speed and owner as the agent's own bombs. The reward is unchanged | exploring starts (ch. 5.3) | practice at getting away from a bomb | a smaller share of its own bombs hit it in the Mines than in n24-base, with about as many bombs per life. It has failed if bombs per life collapse or stalls rise, as in n22-blast |
| n24-attention | state representation | n24-base, but the agent weighs the enemies, gold, shots and items it sees by what it is doing, instead of averaging each group (`attention = true`, `transfer_memory_attention.toml`). It starts out equal to the average | feature construction (ch. 9.5) | the learned weights | more lives reach the first Holy Mountain than in n24-base. Kills and self-hits are secondary |
| n24-base, n24-bomb, n24-attention, seeds 5 to 9 | replication | the same three runs again with five new seeds, same training code, moves and test worlds. Seeds 0 to 4 leaned towards both changes, but no main range excluded zero and the control looked weak | more seeds (Henderson 2018) | the seed | n24-bomb holds if a smaller share of its bombs hit it than in n24-base. n24-attention holds if more lives reach the first Holy Mountain. Each needs a 95% range that excludes zero over all 10 seeds and the same direction in seeds 5 to 9. The first five seeds suggested the question, so seeds 5 to 9 are also reported on their own. Otherwise it counts as not shown |
| n24-both | combination | practice bombs and attention together (`transfer_memory_both.toml`), seeds 5 to 9, trained next to the three runs above | exploring starts (ch. 5.3), feature construction (ch. 9.5) | both settings | more lives reach the first Holy Mountain than in n24-base, seeds 5 to 9. It has failed if bombs per life collapse or stalls rise |

### n7 and n8 in unseen worlds (Dec 23)

Every checkpoint played the same Mines worlds that none of them trained in, sampling its actions, one life per world. The worlds are the ones all checkpoints of that row group finished before the job ended. Moves are total moves, so n7-wand has a quarter fewer Mines moves than the others. The interval is a 95% bootstrap over seeds and worlds against n7-view. With one to three seeds these intervals are rough.

| Moves | Arm | Seeds | Worlds | Past 512 | By seed | Reached Holy Mountain | Below it | Kills per life | Past 512 against n7-view | Holy Mountain against n7-view |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2M | n7-view | 3 | 69 | 69.1% | 46, 81, 80 | 11.1% | 0.5% | 3.9 | | |
| 2M | n7-wand | 3 | 69 | 41.5% | 61, 62, 1 | 2.4% | 0% | 2.3 | -27.5 [-65.2, +7.7] | -8.7 [-17.4, -1.0] |
| 2M | n8-far | 3 | 69 | 64.3% | 54, 74, 65 | 11.6% | 0% | 4.0 | -4.8 [-25.1, +18.4] | +0.5 [-10.6, +13.0] |
| 2M | n8-health | 2 | 69 | 80.4% | 81, 80 | 18.1% | 0% | 4.8 | +11.4 [-6.5, +33.3] | +7.0 [-3.6, +17.9] |
| 2M | n8-memory | 3 | 69 | 78.7% | 81, 83, 72 | 20.3% | 0% | 4.7 | +9.7 [-8.7, +31.9] | +9.2 [+0.0, +19.3] |
| 4M | n7-view | 3 | 84 | 76.6% | 75, 77, 77 | 12.3% | 2.4% | 4.5 | | |
| 4M | n7-wand | 3 | 84 | 36.9% | 48, 60, 4 | 2.4% | 0% | 2.1 | -39.7 [-73.0, -14.3] | -9.9 [-18.3, -2.8] |
| 4M | n8-far | 2 | 84 | 74.4% | 62, 87 | 16.1% | 11.3% | 4.9 | -2.2 [-22.2, +15.9] | +3.8 [-10.7, +19.0] |
| 4M | n8-health | 1 | 84 | 76.2% | 76 | 17.9% | 1.2% | 4.6 | -0.4 [-11.1, +9.9] | +5.6 [-5.2, +14.7] |
| 4M | n8-memory | 2 | 84 | 79.8% | 82, 77 | 25.6% | 0% | 5.5 | +3.2 [-7.1, +13.1] | +13.3 [+3.2, +24.2] |

- n7-wand does worse in the Mines, including the two seeds that did not get stuck. Seed 2 almost never gets past 512.
- n8-memory reaches the Holy Mountain about twice as often as n7-view at both points, and none of its lives got out of the bottom of it.
- All 19 n8-far lives below the Holy Mountain at 4M come from seed 2 (23% of its lives). Seed 0 has none.
- n8-far s1, n8-health s0 and n8-memory s1 stopped at 2.1M to 2.2M moves when their node ran out of memory. n8-health s2 ran on Dec 24, see below.

### n9 and the third n8-health seed in unseen worlds (Dec 24)

Jobs 317380 to 317383 (training, 7.3M to 7.6M moves) and 317486 to 317488 (tests). Same worlds and method as above, so the 2M and 4M rows compare with that table. The 7M rows use 112 worlds and have no n7-view or n8-memory to compare with. One world fewer at 2M because five lives are missing there.

| Moves | Arm | Seeds | Worlds | Past 512 | Reached Holy Mountain | Below it | Kills per life | Holy Mountain against n7-view |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2M | n8-health | 3 | 68 | 78.9% | 17.2% | 1.5% | 4.7 | +5.9 [-4.4, +16.7] |
| 2M | n9-memory_far | 3 | 68 | 71.1% | 12.7% | 0% | 4.5 | +1.5 [-7.4, +11.3] |
| 4M | n8-health | 2 | 84 | 73.2% | 16.7% | 4.8% | 4.4 | +4.4 [-6.0, +14.1] |
| 4M | n9-memory_far | 3 | 84 | 79.4% | 19.0% | 0.4% | 4.9 | +6.7 [-3.2, +17.1] |
| 7M | n8-health (s2) | 1 | 112 | 85.7% | 30.4% | 25.9% | 5.9 | |
| 7M | n9-memory_far | 3 | 112 | 81.5% | 26.2% | 0.3% | 5.9 | |

- At 7M, 29 of the 34 n8-health s2 lives that reached the Holy Mountain got out of the bottom, and 8 got past y=2700. For n9-memory_far it was 1 of 88. One n8-health seed is not enough to credit the reward: single seeds of n7-view and n8-far also learned the exit.
- n9-memory_far is not better than n8-memory at 2M or 4M, so the hypothesis is not supported.
- The exit is about 800 px to the right of where agents arrive (x near 120 to 200). In training, n9-memory_far s2 spent most of its time there to the left, near x=-750. No reward points to the exit before the drop, apart from new cells.
| n1-mixed | mixed start distribution | half the games in mine rooms, half in the Mines, from the first move | exploring starts (ch. 5.3) | mixing the two instead of ordering them | gets as deep as n1-rooms at equal moves |

Changes in the shared commit, so they are not measured one by one: reward for a new deepest point instead of signed depth, 0.5 per enemy hp lost nearby, 0.03 per new 64 px cell, 26 memory inputs (cells visited nearby, distance below the deepest point), batches of 8192, `entropy_coef` 0.003, a floor in the input normaliser, and a starting bias towards keeping the held wand.

### What kills the agent, and a freeze on wands (Dec 24)

n8-health s2 at 7M moves, 32 lives in unseen worlds, with every hit logged. Last 100 hp of damage per life:

| Main cause of death | Lives (of 27 deaths) |
| --- | --- |
| Own explosion | 9 |
| Enemy shot, fire shots included | 6 |
| Explosion, not our own | 3 |
| Toxic or radioactive liquid | 3 |
| Melee | 2 |
| Drowning, lava, fire, freezing vapour | 4 |

The other 5 lives ended as 4 crashes and 1 stall. One agent and one seed, so the shares are rough.

Pressing interact on a wand on the ground opened Noita's compare screen ("press E again to pick the wand"). The game is paused there, so the mod never ran again and after 10 s the life was counted as a crash. This happened every time, in every version up to 883911d, in fast mode and without it, so no agent before n12 could ever pick up or buy a wand. About 10% of the test lives of n8-health s2 ended as a crash; how many of those were wands is not known. Interact now calls `GamePickUpInventoryItem`, which also takes the price in gold and refuses a wand that costs too much. With four wands in the bag nothing is picked up.

### Results

Each trained agent and stage played 288 lives (3 seeds, 96 each) in the same 96 Mines worlds, none of them used in training. Lives last at most 8 minutes. Square brackets are 95% intervals that resample seeds and lives; with 3 seeds they are rough.

| Agent | Moves in rooms | Moves in the Mines | Past y=512 | Reached the Holy Mountain |
| --- | --- | --- | --- | --- |
| random buttons (96 lives) | 0 | 0 | 0% | 0% |
| untrained network (96 lives) | 0 | 0 | 0% | 0% |
| n1-rooms | 3M | 0 | 46% [35, 56] | 4% [2, 7] |
| n1-real | 0 | 0.75M | 50% [44, 56] | 3% [1, 6] |
| n1-real | 0 | 1.5M | 63% [57, 69] | 3% [1, 7] |
| n1-real | 0 | 3M | 74% [69, 80] | 12% [8, 16] |
| n1-real | 0 | 4.5M | 72% [63, 82] | 8% [5, 13] |
| n1-real | 0 | 5.5M | 73% [68, 78] | 11% [7, 16] |
| n1-rooms | 3M | 1.5M | 59% [46, 75] | 10% [4, 18] |
| n1-rooms | 3M | 2.5M | 66% [56, 77] | 14% [9, 18] |
| n1-rooms | 3M | 3M | 69% [64, 75] | 14% [10, 18] |
| n1-skills | 1.5M | 1.5M | 63% [53, 72] | 5% [1, 9] |
| n1-skills | 1.5M | 3M | 69% [62, 77] | 10% [6, 15] |
| n1-mixed | half of 3M | half of 3M | 38% [5, 58] | 2% [1, 5] |
| n2-real_stall | 0 | 0.75M | 60% [42, 75] | 5% [2, 8] |
| n2-real_stall | 0 | 1.5M | 65% [58, 73] | 6% [2, 10] |

- Rooms transfer: with no Mines practice at all, the room agents do about as well as 0.75M moves of Mines practice.
- Rooms do not save practice: 3M room moves are worth about 0.75M Mines moves, and after equal Mines practice the arms cannot be told apart. The n1-rooms hypothesis is not supported up to 5.5M total moves.
- n1-real stops improving after about 3M moves.
- Reaching the Holy Mountain is where most deep lives stop. No n1-real (0 of 1440) or n1-rooms (0 of 1152) life got below y=1500. n1-skills did in 14 of 576 lives, 12 of them through the Holy Mountain (all from seeds 0 and 1) and 2 that ran out of time at y=3277 without entering it, which is probably a fault rather than progress. n2-real_stall did in 2 of 576. Why n1-skills gets through is not known.
- 26 to 28% of n1-real's training moves (seeds 0 and 2, about 6M moves) came after more than 900 moves, one minute, without a new area. n2-real_stall (`stall_limit = 900`) ends those lives early. Its gain at 0.75M and 1.5M is within the noise. Evaluation never ends lives early.

n1-mixed was stopped at about 4M moves and n1-skills at about 5M to free nodes for n2 and n3. Between 5 and 22 of every 288 lives ended early because the game crashed; they are counted as they stood.

Not controlled: n1-rooms and n1-skills restart the learning rate when they enter the Mines, n1-skills had a shorter room phase than n1-rooms, and n1-mixed ran one commit later.

Every agent above played with the inventory panel stuck open from the end of the Holy Mountain shop onwards, so none could take a perk. The panel is now kept shut. n3-real_stall repeats n2-real_stall with that fix.

### n12 and n13 at 2M moves, and how the agents lose health (Dec 24)

Every agent played the same 48 unseen Mines worlds, one life per world, sampling its actions, with `stall_limit = 900`. Jobs 317515 to 317518. The n8-memory row holds n8-memory s0, s1, s2 and n10-memory s4. n12-pickup and n13-state have two seeds each. Health is on the shown scale, 100 at the start.

| Arm | Lives | Past 512 | Reached Holy Mountain | Below it | Kills per life | Health lost per life | Per kill | Own explosions, share of damage |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| n8-memory | 192 | 68% | 12.5% | 0.5% | 3.8 | 77 | 20 | 19% |
| n12-pickup | 96 | 76% | 20% | 6% | 5.0 | 94 | 19 | 17% |
| n13-state | 96 | 70% | 16% | 6% | 4.3 | 83 | 19 | 11% |

- n13-state against n12-pickup: past 512 -6 [-23, +10], Holy Mountain -4 [-18, +9], kills -0.7 [-1.9, +0.6]. The new state shows no gain at 2M. All lives below the Holy Mountain in both arms come from seed 0.
- n12-pickup against n8-memory: past 512 +8 [-5, +22], Holy Mountain +7 [-5, +20], kills +1.1 [-0.1, +2.4]. Not settled either.
- Fire deals 21% of all damage and the last hit in 120 of 273 deaths. Toxic sludge (radioactive damage) has 42, drowning 14. The last hit is not always the main cause.
- 95% of the moves that fire use the same wand slot, and lives with more than the two starting wands are rare (18 of 384).
- Memory cleared before every move, same agents and 24 worlds (90 pairs of lives, n12 and n13 together): deaths +10 points [+1, +19], moves survived -131 [-268, -2], Holy Mountain -3 [-12, +4], kills +0.7 [-0.4, +1.7]. The agents use their memory a little, to stay alive longer.

n12-pickup was also replayed without eyes: the same moves in the same 72 unseen worlds, but chosen for another life. At 1.25M to 1.5M moves the agents got past 512 in 76% of lives, the blind replay in 22%, random buttons in 0%. The gap of 54 points [42, 67] shows the moves depend on what the agent sees.

n14 runs keep the 14 px wand reach of n12 and n13 (`overnight` has 24 px since 0733984), so about 1% of lives still end in Noita's compare screen.

## Position stopped at 3276.7 (Dec 25)

Packets up to v12 (v5 on `main`) sent x and y as 16-bit tenths of a pixel, so y never read more than 3276.7, about where the Snowy Depths start. Below that the y input stood still, the memory of visited cells mixed up places, and a move straight up or down did not count as new ground, so `stall_limit` could end a life that was still moving. The depth reward and the `depth` column come from the game and were right. In a test with the player at y=6024, v5 read 3276.7, and v13 (and v6, the same fix on `main`) read 6024.0.

All runs up to n18 have this fault, so the `y` in their logs is wrong below 3276.7. Use `depth` there. It rarely mattered: 27 of about 6,500 n15-map lives got below y=3584. The deepest life so far, n14-holy s3 from a normal start, died in the Hiisi Base at `depth` 12 (y between 5632 and 6144) or just above it.

## The Holy Mountain exit, and fire (Dec 25)

**The exit.** To leave, the player walks to the right end (x about 138), flies about 90 px up a shaft, goes over a ledge at y about 1340 and drops at x about 170 to 200. Training logs from 2.5M moves on, stays that ended by leaving or dying (stalled lives are not counted):

| Agent | Left | Died inside | Of those, reached x >= 128 |
|---|---|---|---|
| n13-state s0 | 149 | 8 | 4 |
| n13-state s1 | 2 | 166 | 113 |
| n13-state s2 | 0 | 164 | 143 |
| n12-pickup s1 | 2 | 166 | 160 |

- In the 48 unseen worlds at 4M, seed 0 runs left in 45 of 50 lives that arrived, seeds 1 and 2 in 0 of 27.
- In a recorded life, n13-state s1 stood at x=142 with 3 px free above it. The open shaft was about 5 px to its left. From the foot of the shaft no ray reaches the opening at the top.
- The climb earns no depth reward.

**Fire.** n13-state (3 seeds) in the same 48 worlds, 144 lives per column, with some actions blocked. 95% intervals for the difference to normal come from resampling worlds.

| | Normal | No bombs | No shooting |
|---|---|---|---|
| Caught fire at least once | 73% | 66% [-17, +4] | 37% [-48, -23] |
| Health lost while burning | 28 | 24 [-10, +2] | 15 [-19, -6] |
| Died | 72% | 47% [-35, -15] | 79% [0, +13] |
| Stalled | 26% | 49% | 20% |
| Kills per life | 5.4 | 4.7 [-1.3, +0.1] | 0 |

- The agents' own shooting causes much of the fire. Lives without shooting are also shorter and end less deep, which explains part of the gap.
- A lantern, barrel or other prop broke within 150 px in the 10 s before 49% of the fires in normal play and 15% without shooting. What lit each fire was not recorded.
- Bombs raise the death rate, but agents without them stall about twice as often. The agents never trained this way.

### Results of n24, seeds 5 to 9 and both changes together (Dec 29)

Same setup and 96 test worlds as the first five seeds, which are below. 13 of the 20 tests were run again: their nodes ran out of memory and Slurm killed games. A test was repeated if more than 4 of its 96 lives had broken. In the final tests 1 to 4 lives per seed ended in a crash.

| Run | Seeds | Reaches the first Holy Mountain (by seed) | Gets past it | Reaches the second | Dies | Stalls | Kills | Bombs | Self-hits per bomb |
|---|---|---|---|---|---|---|---|---|---|
| n24-base | 5 to 9 | 21% (18, 22, 20, 17, 27) | 19% | 6% | 77% | 20% | 5.0 | 2.0 | 21% |
| n24-bomb | 5 to 9 | 23% (24, 22, 17, 24, 29) | 21% | 8% | 80% | 16% | 5.4 | 1.9 | 21% |
| n24-attention | 5 to 9 | 23% (29, 23, 24, 19, 20) | 21% | 8% | 77% | 21% | 5.5 | 2.3 | 21% |
| n24-both | 5 to 9 | 19% (12, 22, 23, 15, 25) | 17% | 7% | 81% | 16% | 5.0 | 2.0 | 26% |
| n24-base | 0 to 9 | 18% | 17% | 5% | 76% | 22% | 4.9 | 1.8 | 23% |
| n24-bomb | 0 to 9 | 22% | 19% | 7% | 77% | 20% | 5.4 | 2.0 | 20% |
| n24-attention | 0 to 9 | 22% | 19% | 7% | 76% | 22% | 5.3 | 2.4 | 20% |

- n24-bomb is not shown by the rule set before the runs. Self-hits per bomb change by -2 points [-8, +2] over ten seeds and by +1 point [-4, +6] in the new ones, so the direction did not hold.
- n24-attention is not shown. Lives that reach the first Holy Mountain change by +3 points [-3, +10] over ten seeds and by +2 points [-5, +10] in the new ones. The extra bombs of the first five seeds also shrink, to +0.6 per life [-0.0, +1.3].
- n24-both does not reach the first Holy Mountain more often than n24-base: -1 point [-9, +7]. Bombs per life and stalls did not get worse.
- Every range of every measure includes zero, over ten seeds and in the new ones. A small gain of a few points is still possible for either change alone.
- The control of the first five seeds was low (16% against 21% in the new ones). That explains part of the earlier gains.

### Results of n24 (Dec 28)

96 unseen worlds per seed at 4M moves, 5 seeds, 480 lives per run. Changes against n24-base are given with 95% ranges that resample worlds and seeds. "Bombs" and "self-hits" are per life in the Mines.

| Run | Reaches the first Holy Mountain (by seed) | Gets past it | Reaches the second | Dies | Stalls | Kills | Bombs | Self-hits per bomb |
|---|---|---|---|---|---|---|---|---|
| n24-base | 16% (8, 14, 24, 16, 19) | 15% | 4% | 74% | 23% | 4.9 | 1.6 | 26% |
| n24-bomb | 21% (26, 25, 19, 22, 12) | 18% | 7% | 74% | 24% | 5.3 | 2.0 | 20% |
| n24-attention | 21% (26, 25, 20, 19, 14) | 18% | 7% | 74% | 23% | 5.2 | 2.5 | 19% |

- n24-bomb: self-hits per bomb change by -6 points [-16, +2], bombs per life by +0.5 [-0.4, +1.4] and stalls by +1 point [-14, +14]. This is the direction it was meant to go, without the collapse in bombs of n22-blast, but it is not a clear improvement.
- n24-attention: lives that reach the first Holy Mountain change by +5 points [-4, +13]. It throws 0.9 more bombs per life [+0.1, +1.8]. That is the only range out of 18 that excludes zero.
- n24-base looks weaker than n22-base (16% against 22% reach the first Holy Mountain, 48 worlds and 3 seeds there), so part of both gains may be an unlucky control.
- The deepest lives reached y=4143 (n24-base), 5834 (n24-bomb) and 7754 (n24-attention).
- The two changes have not been tried together.

### Results of n22 and n23 (Dec 28)

48 unseen worlds per seed at 4M moves, 144 lives per run. Changes are given with 95% ranges that resample worlds and seeds. "Bombs" and "self-hits" are per life in the Mines.

| Run | Reaches the first Holy Mountain | Gets past it (by seed) | Dies | Stalls | Kills | Bombs | Self-hits | Self-hits per bomb |
|---|---|---|---|---|---|---|---|---|
| n22-base | 22% | 22% (25, 21, 19) | 78% | 18% | 5.3 | 2.2 | 0.47 | 21% |
| n22-blast | 15% | 15% (6, 21, 17) | 64% | 33% | 5.1 | 0.6 | 0.20 | 32% |
| n22-blast-high | 17% | 15% (17, 10, 17) | 57% | 38% | 5.2 | 0.2 | 0.05 | 27% |
| n23-kills | 16% | 11% (19, 4, 10) | 78% | 17% | 4.6 | 2.3 | 0.71 | 31% |
| n23-kills_time | 13% | 12% (10, 8, 19) | 75% | 23% | 5.4 | 1.1 | 0.24 | 22% |
| n23-kills_stall | 15% | 13% (15, 10, 15) | 69% | 29% | 5.4 | 1.2 | 0.31 | 27% |

- n22-blast and n22-blast-high failed by the rule set before the runs. Bombs per life fall by 1.6 [0.9, 2.3] and 2.0 [1.5, 2.6] against n22-base, and stalls rise by 15 points [0, 32] and 20 points [4, 35]. The bombs still thrown do not miss the agent more often. A higher cost teaches it to stop throwing.
- n23-kills missed its target: own kills change by -0.7 [-2.2, +0.7] against n22-base.
- n23-kills_time and n23-kills_stall show no clear change in deaths against n23-kills: -3 points [-19, +10] and -9 points [-24, +6]. Stalls change by +6 [-7, +18] and +12 [-2, +27]. Both throw about half as many bombs.
- No run gets clearly further or less far than its control. n22-base has the highest share past the first Holy Mountain, but every range includes zero.

### Results of n20 and n21 (Dec 27)

48 unseen worlds per seed at 4M moves, the same worlds as below. No ranges were computed.

| Run | Reaches the first Holy Mountain | Gets past it (by seed) | Dies | Stalls | Kills | Own blast |
|---|---|---|---|---|---|---|
| n20-both | 24% | 20% (17, 25, 19) | 61% | 38% | 4.8 | 5.1 |
| n21-holy | 22% | 19% (25, 12, 19) | 80% | 18% | 4.9 | 20.4 |
| n21-heal | 21% | 20% (29, 17, 15) | 86% | 12% | 4.4 | 30.5 |
| n21-shop | 18% | 17% (10, 17, 23) | 84% | 14% | 4.4 | 21.9 |

What the n21 lives did in the Holy Mountain. Practice lives (24 per seed) start there at 25, 50 or 75 health with 0 to 300 gold. "Hurt" is under 60% health on arrival. "Reaches the second" is y > 2600.

| | n21-holy | n21-heal | n21-shop |
|---|---|---|---|
| Hurt and then healed, normal lives | 6 of 21 (0/11, 3/4, 3/6) | 20 of 21 | 19 of 20 |
| Hurt and then healed, practice | 26 of 49 (1/17, 16/17, 9/15) | 49 of 49 | 47 of 47 |
| Took a perk, normal lives | 1 of 29 | 0 of 27 | 24 of 25 |
| Took a perk, practice | 1 of 72 | 3 of 72 | 71 of 72 |
| Bought something, practice | 7 of 72 | 3 of 72 | 44 of 72 |
| Loaded a bought spell, practice | 2 of 72 | 2 of 72 | 6 of 72 |
| Reaches the second Holy Mountain, normal lives | 6 of 144 (1, 3, 2) | 12 of 144 (3, 4, 5) | 10 of 144 (1, 4, 5) |

- Paying for health and perks works in every seed: the agents heal and take perks almost every time.
- With the fixed inputs alone, two of three seeds learned to heal in part.
- More n21-heal lives reach the second Holy Mountain than n21-holy lives, in every seed, but the counts are small and n16-mapholy also had 12 of 144.
- Paying for purchases teaches buying, not using: n21-shop made 125 purchases in practice lives and loaded 7 spells.
- Nothing here gets more lives to the first Holy Mountain. That is decided in the Mines.
- n20-both missed its targets: it stalls more than n19-fair and gets no further than n15-map. Two of three seeds stopped using the bomb wand (median shots per life 4, 0 and 0).

### One cause of damage switched off (Dec 27)

The three n21-heal agents at 4M moves in the same 48 worlds, with no retraining. "Nothing" pools two runs of the unchanged agents (288 lives), the others have 144 lives. 95% ranges resample worlds and seeds.

| Switched off | Reaches the first Holy Mountain | Change | Gets past it | Dies | Stalls |
|---|---|---|---|---|---|
| Nothing | 18% | | 17% | 88% | 11% |
| Own explosions | 35% (38, 40, 27 by seed) | +17 [+7, +27] | 31% | 76% | 22% |
| Fire | 26% | +8 [-3, +22] | 22% | 75% | 22% |
| Toxic sludge | 22% | +4 [-5, +15] | 22% | 84% | 15% |
| Own explosions and fire | 38% | +19 [+6, +32] | 35% | 68% | 29% |

- Damage from its own explosions costs the agent about half of its trips to the first Holy Mountain. Fire and sludge alone show no clear effect.
- Unchanged, the agents throw about 2 bombs per life in the Mines and 30% of them hit the agent. 58% of lives have at least one self-hit.
- The agent had moved a median of 31 px since the throw when the bomb hit it, and 101 px when it missed. The blast reaches 60 px.
- A self-hit takes 44 of 100 health but cost only 0.35 reward, about 180 px of depth.

### Results of n18 and n19 (Dec 26)

48 unseen worlds per seed. n15-map to n19 at 4M moves, n18-all at 15M. 95% ranges resample worlds and seeds. "Own blast" is health lost per life to the agent's own explosions.

| Run | Reaches the first Holy Mountain | Gets past it (by seed) | Dies | Stalls | Kills | Own blast |
|---|---|---|---|---|---|---|
| n15-map | 24% | 22% (23, 19, 25) | 83% | 12% | 5.3 | 18.8 |
| n18-all | 34% | 31% (46, 21, 24) | 82% | 16% | 6.0 | not computed |
| n19-fuse | 22% | 19% (8, 25, 23) | 81% | 17% | 5.3 | 15.2 |
| n19-fair | 24% | 19% (15, 23, 19) | 66% | 33% | 5.4 | 3.5 |

- n18-all against n15-map: +8 points past the Holy Mountain [-9, +27]. One seed carries the gain. 11 of the 48 lives of seed 2 looked unreadable from the login node and are missing here. The file is intact when read from a compute node.
- n19-fair loses less health to its own explosions (-15 [-23, -8]) and dies less (-17 points [-31, -4]), but stalls more (+21 points [+8, +34]). It fires fewer shots with the second slot, where the bomb wand starts, in every seed: median per life 0, 1 and 0, against 3, 62 and 5 for n15-map. The means are 2 and 44, but seed 1 carries the 44.
- n19-fuse shows no clear difference from n15-map.
- In the finished n15-map agents, their own `bomb.xml` caused 61% of explosion damage. With bombs blocked and no retraining, 63% instead of 84% of lives got past y=512.

## n25: what the agent sees of materials (Dec 29)

Every arm uses packet v16 and `transfer_memory_shop.toml` with `materials` picking which properties reach the policy and the critic. 4M moves, seeds 0 to 4, 16 games per run, trained by `rosie pool` on 4 nodes, 8 runs at a time. Tested in 96 unseen worlds per seed as in n24. Checkpoints from packet v15 do not load into the new layout.

| Arm | Technique | Situation | Sutton | Variable | Hypothesis |
| --- | --- | --- | --- | --- | --- |
| n25-base | control | n24-base on packet v16 (`materials = "shape"`). The map shows only visible, solid and liquid cells | Markov state (ch. 3.5) | none, this is the control | about the depth and deaths of n24-base, though the map no longer sees through walls |
| n25-hazards | discrete cell class on an egocentric map ([state](index/state.md): cellular automata, Mario tiles) | water and lava look alike on the map. Fire is 21% of damage in n12 and n13. The cited work is on world models and Mario, not Noita | a fact the dynamics depend on is missing from the observation (ch. 3.5, 17.3) | `materials = "hazards"` (`transfer_memory_hazards.toml`) | more lives reach the first Holy Mountain than in n25-base. `damage_taken` and lives that catch fire are secondary |
| n25-digging | same, with digging properties | soft ground looks like steel, and the wand's `dig` value is a radius | same | `materials = "digging"` (`transfer_memory_digging.toml`) | more lives reach the first Holy Mountain than in n25-base. Its difference to n25-hazards and stalls are secondary |

**Material map.** `game/mod/files/agent/materials.lua` reads the game's world memory and samples four pixels in each 8 px cell of the 32 by 32 map. The cell keeps the most dangerous material sampled. Cells behind a solid cell or outside the 242 px screen height are unseen. The properties come from the game's material table and the player's `materials_that_damage` list:

- shape: visible, solid, liquid
- hazards: shape plus water, harmful liquid (lava, acid, toxic sludge, poison, polymorphine, molten metal), fire, and harmful or flammable gas
- digging: hazards plus flammable, the solid's durability, and whether its hp is at least 20000

In the digging arm each wand also carries the highest durability its spells can break (`max_durability_to_destroy`). The current `dig` value is a radius: a bomb has 60 and breaks durability 11, Luminous Drill has 4 and breaks 14. The critic reads the same properties as the policy, averaged over 4 by 4 cells.

**Existing inputs a player would not have.** Every n25 arm keeps these. Removing them is its own test.

- enemies, gold, shots and items within 160 px are listed through walls
- rays reach 512 px, past the edge of the view
- exact `x` and `y`, time left, and the fuse time of each shot

**Before training.** The reader was checked in fast mode on the `lava` and `water` rooms and in Mines, and its material fields match `data/materials.xml`. The spray action, which sets `mButtonDownRightClick`, was not checked.

**Reading the result.** The main measure is the share of lives that reach the first Holy Mountain. An arm holds if the 95% range of its difference to n25-base, resampling worlds and seeds, excludes zero. `episodes.csv` columns `reason`, `return`, `length`, `depth` and `damage_taken` are reported for every arm. Each group changes several inputs at once, so a gain is credited to the group. If a group helps, its parts get their own arms.

### Job 318154 is not the n25 test (Dec 30)

The 15 play jobs finished, 96 lives each. Every life spawned at `x=-677`, `y=1340`, the Holy Mountain practice start. Play loaded `holy_every = 4` from the training config, and a play job has one game, so `index % 4 == 0` starts every life in the mountain. Those lives also played greedy actions and recorded video. They are not the n24 test.

### Results of n25 (Dec 31)

Job **318309**: same protocol as n24 Dec 28. Each checkpoint plays 96 unseen Mines worlds per training seed, forest spawn, sampling actions, `stall_limit = 900`, 480 lives per arm pooled over five seeds. Play clears `holy_every` and `bomb_every`, uses `--stochastic`, and skips video. Pool: `output/jobs/n25-eval-pool.txt`. Metrics come from `play.csv`: **reaches the first Holy Mountain** is the `holy` flag (ever `biome_id` 4); **gets past it** is `max_y > 1024`; **reaches the second** is `max_y > 2600`; **died** and **stalled** are `reason`. Changes against n25-base use 95% ranges that resample worlds and seeds. The `bombs` column counts rising edges on wand slot 1 while firing, which does not match the n24 bomb column, so bombs and self-hits are omitted here.

| Run | Reaches the first Holy Mountain (by seed) | Gets past it | Reaches the second | Dies | Stalls | Kills |
|---|---|---|---|---|---|---|
| n25-base | 29% (27, 24, 39, 25, 29) | 29% | 9% | 80% | 18% | 6.3 |
| n25-hazards | 28% (36, 28, 26, 26, 22) | 28% | 6% | 78% | 21% | 6.3 |
| n25-digging | 28% (20, 29, 25, 38, 27) | 28% | 9% | 79% | 20% | 5.8 |

- n25-hazards: lives that reach the first Holy Mountain change by −1 point [−7, +5]. Past the mountain −1 [−6, +5], second mountain −3 [−6, +1], deaths −2 [−7, +3], stalls +3 [−2, +7]. No range excludes zero.
- n25-digging: reach −1 [−7, +5], past −1 [−7, +5], second 0 [−4, +4], deaths −2 [−7, +4], stalls +2 [−3, +7], kills −0.4 [−1, +0]. Digging does not beat hazards on reach or second-mountain share.
- n25-base reaches the first Holy Mountain more often than n24-base on the same test size (29% against 16%, Dec 28), even though both are `materials = "shape"` on the shop rewards. Packet v16 drops through-wall map cells and may explain part of the gap; not a matched ablation.
- Deepest lives: y=8149 (n25-base), 5696 (n25-hazards), 5246 (n25-digging).
- None of the material arms holds. n26 keeps **n25-base** as the control (`materials = "shape"`).

**Left as they are (n25).**

- The map resolution, 8 px cells over 256 px.
- The 8 minute clock. In n24-base 74% of lives die and 23% stall, so few reach it.
- Rewards and the aim rules.
- The 160 px enemy range. The reward uses the same `TARGET_RANGE`, so a wider sensor needs its own radius.
- The 5 by 5 patch and the rays, which overlap the map. Removing them is a separate test.
- Goal fields, `shop_legal`, the running score and kill count stay out of the state. In Mines the goal fields describe the unused `flat` room, and `shop_legal` is only set in `workshop_` rooms.

## n26: player-visible facts in the packet (implemented, not trained)

Train on the same stack as n25 (`transfer_memory_shop.toml` rewards, `materials = "shape"`, `memory = true`, `hidden = 128`, 4M moves, seeds 0 to 4, 16 games, `rosie pool`). Packet **v17** carries the fact fields on every run. Job 318309 found no gain for hazards or digging over n25-base on reach the first Holy Mountain, so **n26-control is n25-base retrained on v17** with `facts = false` (the shop config default). n25-base checkpoints do not load.

Judgment calls: portal and props are searched within 256 px and kept only with a clear `RaytraceSurfaces` line from the player; the portal is the nearest `teleport_liquid_powered` or `teleport_boss_arena`; props are filenames with `barrel`, `explosive`, `propane` or `lantern`, eight slots like enemies. Flask is the first potion in the quick inventory: main material id and fill out of 1000. Wand wait is frames until `max(mNextFrameUsable, mReloadNextFrameUsable)`. Poison and slime are stains; polymorph, stun (`ELECTROCUTION`), frozen and any `PROTECTION_*` effect are game effects. Gold, hp and max_hp were already on the packet and enter `sensor_vector` only when `facts` is on. After training, `EXTRA='--mask-facts'` zeros the fact inputs on a facts checkpoint.

Facts are one group in the first pass, like n13-state and n25 materials. A single arm adds every field below to the policy and the critic. Splitting into wallet, flask, wand timing, statuses, portal and props is for a later round only if n26-facts beats n26-control on the main measure. Do not widen `hidden` or extend steps in the same run as the facts arm; capacity is a separate follow-up.

| Arm | Technique | Situation | Sutton | Variable | Hypothesis |
| --- | --- | --- | --- | --- | --- |
| n26-control | control | n25-base after job 318309, retrained on packet v17 (`transfer_memory_shop.toml`, `facts = false`) | Markov state (ch. 3.5) | none, this is the control | about 29% reach the first Holy Mountain and the deaths of n25-base at equal moves |
| n26-facts | discrete body facts on a structured packet ([state](index/state.md): RAM / content tables) | the packet already carries gold, hp, stains and wand powers, but the actor hides wallet gold behind item affordance, collapses health to a ratio, and omits flask, fire timing and extra status effects. Holy Mountain shop, heal and perks already trained under n22-base rewards | a fact the dynamics or return depend on is missing from the observation (ch. 3.5, 17.3) | the facts group together (`transfer_memory_facts.toml`) | more lives reach the first Holy Mountain than in n26-control. Shop buys, heals and `damage_taken` are secondary |

**Facts group (one bump, policy and critic).** All are player-visible in principle; none leak the Holy Mountain portal through walls.

- wallet gold and absolute `hp` / `max_hp` (not only `hp / max_hp` and `gold >= price`)
- what the flask holds and how full it is
- per-wand cooldown or time until the next shot can fire (not only remaining charges in `casts`)
- poison, slime, polymorph, stun, frozen and protection, beside the four stains already sent
- a portal in line of sight
- explosive or burning props in sight (oil barrels, explosive crates, lanterns), in the same style as the eight enemy slots

Implement on one packet version with every candidate field wired in Lua; `sensor_vector` and the critic read them only when `facts` is on, the same way `materials` gates the map planes.

**Held-out test.** Same as n25 job 318309: `rosie play` with `holy_every = 0`, `EXTRA='--stochastic'`, `VIDEO=0`, `EPISODES=96`, one seed per training seed. Read `play.csv`: `holy` or max `biome_id` 4 for reach the first Holy Mountain, `max_y > 2600` for the second, `reason` for died and stalled, `bombs` and `own_damage` for self-hits per bomb. An arm holds if the 95% range of its difference to n26-control, resampling worlds and seeds, excludes zero.

**After training, before splitting the group.** Run the n26-facts checkpoint with the new fields zeroed at eval (`EXTRA='--stochastic --mask-facts'`). If reach the first Holy Mountain does not drop, the policy did not use the facts; a larger network is unlikely to help. If it drops, the facts mattered even when the Mines rate barely moved.

**Mines eval and late statuses.** Polymorph, freeze and similar bits will be rare in 96-world Mines lives. Include them anyway: the Mines test still checks whether extra inputs hurt depth and Holy Mountain share now; their payoff is later biomes, not the primary column in this round.

**Follow-ups (not in the first n26 pool).**

| Name | When | Variable | Hypothesis |
| --- | --- | --- | --- |
| n26-facts256 | n26-facts wins or ablation shows use, and control still lags | `hidden = 256` only | same reach with no regression on deaths |
| n26-wallet, n26-flask, … | n26-facts wins the group comparison | one subgroup of the facts list | that subgroup alone matches most of the group gain |
| n26-both | n26-facts wins and the n25 winner is not digging | `materials = "digging"` plus facts | more reach than either alone without bomb or stall collapse |

**Before training.** `dump-obs` on Mines and in a Holy Mountain practice life for each new field; spray (`mButtonDownRightClick`) still unchecked. Checkpoints from before the packet bump do not load. Live dump was not run on this implementation branch.

`dump-obs` and `play` both start Mines lives at the forest spawn (`play` clears `holy_every`). A Holy Mountain practice life is only available from training, where `holy_every = 4` starts env 0 in the mountain. After the Mines dump, read the new fields from the first packets of an n26 train, or from `dump.json` of `WORLD=mines sbatch rosie dump`.

From the Rosie clone on `state-exp` after merge:

```bash
mkdir -p output/jobs
GPU=0 EXTRA='--fast' sbatch --gres=none rosie dump-all
GPU=0 WORLD=mines EXTRA='--fast' sbatch --gres=none rosie dump

cat > output/jobs/n26-pool.txt <<'END'
GPU=0 NAME=n26-control SEED=0 NUM_ENVS=16 STEPS=4000000 EXTRA='--fast' CONFIG=configs/transfer_memory_shop.toml
GPU=0 NAME=n26-control SEED=1 NUM_ENVS=16 STEPS=4000000 EXTRA='--fast' CONFIG=configs/transfer_memory_shop.toml
GPU=0 NAME=n26-control SEED=2 NUM_ENVS=16 STEPS=4000000 EXTRA='--fast' CONFIG=configs/transfer_memory_shop.toml
GPU=0 NAME=n26-control SEED=3 NUM_ENVS=16 STEPS=4000000 EXTRA='--fast' CONFIG=configs/transfer_memory_shop.toml
GPU=0 NAME=n26-control SEED=4 NUM_ENVS=16 STEPS=4000000 EXTRA='--fast' CONFIG=configs/transfer_memory_shop.toml
GPU=0 NAME=n26-facts SEED=0 NUM_ENVS=16 STEPS=4000000 EXTRA='--fast' CONFIG=configs/transfer_memory_facts.toml
GPU=0 NAME=n26-facts SEED=1 NUM_ENVS=16 STEPS=4000000 EXTRA='--fast' CONFIG=configs/transfer_memory_facts.toml
GPU=0 NAME=n26-facts SEED=2 NUM_ENVS=16 STEPS=4000000 EXTRA='--fast' CONFIG=configs/transfer_memory_facts.toml
GPU=0 NAME=n26-facts SEED=3 NUM_ENVS=16 STEPS=4000000 EXTRA='--fast' CONFIG=configs/transfer_memory_facts.toml
GPU=0 NAME=n26-facts SEED=4 NUM_ENVS=16 STEPS=4000000 EXTRA='--fast' CONFIG=configs/transfer_memory_facts.toml
END
sbatch -N4 --ntasks-per-node=1 --cpus-per-task=72 --mem=100G --time=1-00:00:00 --wrap 'srun bash rosie pool output/jobs/n26-pool.txt'
```

**Left as they are (n26).**

- Rewards, clock, `hidden = 128`, step count, `materials = "shape"`, through-wall enemy list and rays
- Map resolution and the n25 material reader
- Goal fields and kill count out of the actor
