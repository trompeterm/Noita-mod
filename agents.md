# Game laws

This file lists the entities and episode events in the mod. Amounts that move
(reward tables, time limits, the goal-progress scale, how long a result is held)
stay in the Lua named below. A claim that is not in this file and not in that
Lua is not a law.

## Verification

`noita-rl verify` is manufactured truth: packet fixture, `SimGame`, file-channel
lockstep, and gym shapes. It never starts `noita.exe` and does not read what the
mod actually puts on the wire. Green verify does not mean the game agrees.

The real system check is headless **`dump-obs`**: live `noita.exe`, the mod
channel in `game/mod/files/agent/agent.lua`, and Python `parse_packet` /
`sensor_vector` on the same bytes. That is the gate for packet version, legal
buttons, wand slots, materials, stains, and room-specific builtins.

| Check | Command | Proves |
| --- | --- | --- |
| Layout only | `uv run noita-rl dump-obs --self-check` | Python fixture matches `spaces.py` |
| Manufactured stack | `uv run noita-rl verify` | Sim + fixture + channel math |
| Real game | `uv run noita-rl dump-obs --course flat --workdir …` | End-to-end mod ↔ Python |
| Real game video | `dump-obs --video`, or `dump-obs-all` / `verify --headless` (`{run}/dump.mp4` next to `dump.json` under `output/runs/`) | Same checks, playable Xvfb capture (`ffmpeg` required) |
| Mines | `WORLD=mines sbatch rosie dump EXTRA='--video'` or `noita-rl play --world mines --steps 200 --video` | Vanilla biome spawn, +y depth in packet |
| Cluster | `sbatch rosie dump` (`EXTRA='--video'` for one course), `dump-all`, `verify` | Same on Rosie (GPU by default); `dump-all` and `verify` record video by default |

`dump-obs` checks each combat-wire button in one episode: echo, polar aim when fired,
combat-head sweeps, and position deltas vs the prior packet (`action/state_ok`).
First step compares to reset (e.g. `left` moves x left on flat); `polar_aim` echoes bin/r.
Aim is the polar heads (`aim_bin`, `aim_r`), not `aim_left` / `aim_right` buttons.
The Fire press is stamped for the physics frame after `OnWorldPreUpdate` reports its frame.
On a slot change, `NoitaAgent.select_slot` requests a native inventory refresh so the newly selected wand can cast.

After any change to the agent packet, loadout, env run/rules, builtins, or
`src/noita_rl/spaces.py`, run live dump-obs on all builtins:
`sbatch rosie dump-all` (flat, lava, water, enemies — 14 combat buttons + polar heads).
Packet version must match: `NoitaAgent.VERSION` in `agent.lua` and `AGENT_VERSION` in
`spaces.py` (v5: polar aim, ray materials, wand spells, depth).

`data/entities/...` files are not in this repository. Do not describe how a
slime, zombie, or nugget moves, shoots, or pays.

## Hooks

`game/mod/init.lua` registers these callbacks and no others:

- `OnMagicNumbersAndWorldSeedInitialized` calls `SetWorldSeed(1337)` and `AutosaveDisable()`.
- `OnWorldPreUpdate` calls `noita_editor_pre_update`.
- `OnPlayerSpawned` calls `noita_editor_spawn`.
- `OnWorldPostUpdate` calls `noita_editor_update`.

After spawn, `game/mod/files/editor/editor.lua` runs one setup stage per frame and
records it in `noita_rl.debug_stage` and `noita_rl.debug_trace`, in this order:
`setup_damage`, `setup_room`, `setup_controls`, `setup_position`,
`setup_camera`, `setup_library`, `setup_editor`.

## Entities

`EditorModel.entities` in `game/mod/files/editor/model.lua`. Role is the flag this
mod branches on (`enemy` or `gold`).

| Name | Path | Role |
| --- | --- | --- |
| Slime shooter | `data/entities/animals/slimeshooter_weak.xml` | enemy |
| Zombie | `data/entities/animals/zombie.xml` | enemy |
| Gold pickup | `data/entities/items/pickup/goldnugget_50.xml` | gold |

Each attempt calls `noita_rl_apply_loadout` (`game/mod/files/editor/loadout.lua`)
from `NoitaRun.start_room`. Ordinary skills attempts use the game's starting
wands and water flask. With `noita_rl.fixed_wand_spells` enabled, these attempts
and their snapshot restarts use the experiment wands with `LIGHT_BULLET` and
`BOMB`. The loadout removes generated cards before adding the specified spells.
Generated levels supply their own inventory.

## Objectives

`EditorModel.objectives`, in order: `reach_goal`, `kill_all`, `collect_gold`,
`survive`.

## Episode events

`NoitaRules.room_result` in `game/mod/files/env/rules.lua` ends the attempt. The codes are
`NoitaAgent.REASON` in `game/mod/files/agent/agent.lua`.

| Code | Name | When |
| --- | --- | --- |
| 0 | none | The attempt is still going. |
| 1 | success | The objective is met. For `survive`, meeting the time limit is success. |
| 2 | died | Player `DamageModelComponent` hp is at or below the cutoff in `room_result`. Checked first. |
| 3 | left_room | `EditorModel.outside` is true for the player. |
| 4 | timeout | Steps reach `EditorModel.max_steps` (or `mines_max_steps` in mines) and the objective is not `survive`. |
| 5 | won | Mines: `GameHasFlagRun("ending_game_completed")` or `BiomeMapGetName` is The Work (`$biome_boss_victoryroom`). |

`NoitaRules.agent_reward` in `rules.lua` adds, from `EditorModel.rewards` in `model.lua` for that
objective: the per-step term, an hp drop, a gold increase, an alive-count drop
for spawned enemies, and the success term. `reach_goal` also adds the change
in `EditorModel.goal_distance`, scaled by `EditorModel.goal_progress_scale`. The `noita_rl.exit_only_reward` setting suppresses
that distance term for reach-goal rooms and leaves the terminal reward in place.

When `noita_rl.contextual_rewards` is enabled in a skills attempt outside the workshop,
the reward adds combat credit for room-spawned enemy kills and gold credit for wallet
increases. The combat weight rises with the prior frame's nearby enemy count. Gold is
weighted when gold was nearby and there were no nearby enemies. `EditorModel.contextual_rewards`
sets the weights. Proximity uses the agent's sensing radius.

When `noita_rl.aimed_shot_bonus` is enabled in an agent skills room with enemies,
`wand_shot.lua` records the frame of the player's wand projectile callback. A shot can
earn credit when the applied aim points toward a previously sensed nearby enemy and
the terrain ray is clear before the projectile spawns. `EditorModel.aimed_shot_bonus` sets the aim threshold,
cooldown, reward amount, and per-attempt cap.

With `noita_rl.projectile_damage_bonus` enabled, `run.lua` attaches `enemy_damage.lua`
to spawned enemies in agent skills attempts outside the workshop. The callback
counts positive damage with a projectile ID and the player as the responsible entity.
`NoitaRules.agent_reward` pays the increase in capped credit for the attempt.
`EditorModel.projectile_damage_bonus` sets the rate and cap.

With `noita_rl.combat_stall_penalty` enabled in a skills combat attempt, the reward
includes a per-frame cost after staying within a small radius while an enemy is
nearby. Leaving that radius moves the anchor. Losing enemy proximity clears it.
`EditorModel.combat_stall_penalty` sets the radius, grace period and cost.

With `noita_rl.counterattack_bonus` enabled, `recent_attacker.lua` records the
most recent entity that damaged the player. `enemy_damage.lua` counts direct
player projectile damage to that enemy within the configured time window.
`EditorModel.counterattack_bonus` sets the window, rate and per-attempt cap.

## Mines

Vanilla biomes, mountains, and the ending: [docs/noita/](docs/noita/README.md). `noita_rl.world = mines` keeps the vanilla biome map (`init.lua` does not replace biomes or freeze the world seed). The editor room is not stamped and the player is not teleported onto it. `left_room` is not used. Win is The Work: `GameHasFlagRun("ending_game_completed")` or `EditorModel.in_the_work` on `BiomeMapGetName` (`$biome_boss_victoryroom`). Holy mountains are states on the path, not terminals. Packet `biome_id` is the first match in `EditorModel.biome_keys`. Packet and `episodes.csv` `depth` is 0 for `y < 0` (forest) and `1 + floor(y / 512)` underground, so mines entry is `depth ≥ 1`. Shaping is potential-based: `Φ = mines_depth_scale × y / 512` (signed, so forest `y < 0` is below the mines door), `F = Φ(s′) − Φ(s)`. Death does not zero `Φ`. Mines `per_step` is 0; proximity is the potential, not a living-cost that fills a 40 min timeout. The 5×5 `material_patch` in mines is live `RaytraceSurfaces` occupancy (air / rock / liquid at 16 px), not editor tiles. The time cap stays in `EditorModel.mines_max_steps` and `mines_rewards` in `model.lua`. Live episode reset starts a new Noita process (fresh biome, forest spawn). `NoitaRl.heal` restores `max_hp` and `hp` to 4. The headless instance copies `game/mod` onto each env; the container SIF is not rebuilt for Lua.

While a result is on screen, `noita_editor_pre_update` releases the controls.
`NoitaAgent.HOLD_FRAMES` is how long that hold lasts.

`collect_gold` succeeds when the wallet reaches the sum of the `gold` fields
on the entities above. That sum is this mod's number.

With `noita_rl.forest_progress_reward` enabled, Mines training adds the change in
a bounded eastward potential until the first Mines or Collapsed Mines entry.
At entry the eastward term reaches its ceiling and stays fixed.
`EditorModel.forest_progress` sets the bounds and scale.
