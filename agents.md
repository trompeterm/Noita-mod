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

After any change to the agent packet, loadout, env run/rules, builtins, or
`src/noita_rl/spaces.py`, run live dump-obs on all builtins:
`sbatch rosie dump-all` (flat, lava, water, enemies — 14 combat buttons + polar heads).
Packet version must match: `NoitaAgent.VERSION` in `agent.lua` and `AGENT_VERSION` in
`spaces.py` (v5: polar aim, ray materials, wand spells, depth; v9: what each carried wand can do; v12: 32 by 32 map of solid and liquid cells; v16: visible map cells carry material properties and each wand carries the durability it can break; v17: flask, wand wait, extra statuses, a seen portal, and explosive or burning props).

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
from `NoitaRun.start_room` with the hp, gold, and wand spell id written at that call.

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
in `EditorModel.goal_distance`, scaled by `EditorModel.goal_progress_scale`.

## Mines

Vanilla biomes, mountains, and the ending: [docs/noita/](docs/noita/README.md). `noita_rl.world = mines` keeps the vanilla biome map (`init.lua` does not replace biomes or freeze the world seed). The editor room is not stamped and the player is not teleported onto it. `left_room` is not used. Win is The Work: `GameHasFlagRun("ending_game_completed")` or `EditorModel.in_the_work` on `BiomeMapGetName` (`$biome_boss_victoryroom`). Holy mountains are states on the path, not terminals. Packet `biome_id` is the first match in `EditorModel.biome_keys`. Packet and `episodes.csv` `depth` is 0 for `y < 0` (forest) and `1 + floor(y / 512)` underground, so mines entry is `depth ≥ 1`. Shaping is potential-based: `Φ` is minus the distance to the mine entrance over 512 in the Forest, and the depth below the entrance over 512 in every other biome (`EditorModel.mines_phi`), `F = Φ(s′) − Φ(s)`. Death does not zero `Φ`. Mines `per_step` is 0; proximity is the potential, not a living-cost that fills a 40 min timeout. The 5×5 `material_patch` in mines is live `RaytraceSurfaces` occupancy (air / rock / liquid at 16 px), not editor tiles. The time cap stays in `EditorModel.mines_max_steps` and `mines_rewards` in `model.lua`. Live episode reset starts a new Noita process (fresh biome, forest spawn). `NoitaRl.heal` restores `max_hp` and `hp` to 4. The headless instance copies `game/mod` onto each env; the container SIF is not rebuilt for Lua.

While a result is on screen, `noita_editor_pre_update` releases the controls.
`NoitaAgent.HOLD_FRAMES` is how long that hold lasts.

`collect_gold` succeeds when the wallet reaches the sum of the `gold` fields
on the entities above. That sum is this mod's number.
