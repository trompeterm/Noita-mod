# Ending

Last mountain → Laboratory → Sampo → Kolmisilmä → The Work. Packet ids 4 → 2 → 1. Mines `won` in this tree: `GameHasFlagRun("ending_game_completed")` **or** `BiomeMapGetName` contains `boss_victoryroom` ([agents.md](../../agents.md)).

## Last holy mountain

The portal at the bottom of the Temple of the Art is **red**. It does not drop you into another cave biome. It opens an odd holy mountain that exits **horizontally** onto a brick bridge. Pacifist chest does not spawn here.

## The Laboratory (`boss_arena`, id 2)

[The Laboratory](https://noita.wiki.gg/wiki/The_Laboratory). Long brick bridge over a **lava sea**. Kolmisilmä waits on two brick platforms to the east. The bridge is ordinary rock; the platforms are true brick. Four lava vats above the arena drain when the fight starts and cut off retreat.

The Sampo sits in front of the boss. **Picking it up starts the fight.** Kolmisilmä is passive (protection from all) until then.

Wiki world coords for The Work (End) are around `x = 6355`, `y = 15170` with **+y down**. The Laboratory is on that vertical stack, above the End.

## Kolmisilmä

[Kolmisilmä](https://noita.wiki.gg/wiki/Kolmisilm%C3%A4) (“Three-Eye”, Kolmi). Final boss. Base hp **1211** at 0 orbs; scales with orbs collected **at Sampo pickup** plus NG+ count. 0-orb is the New Game case this tree trains.

Behavior (once hostile):

- Crawls the arena; clears a radius of lava, sludge, acid, soil, rock, …
- Periodic shield / invulnerable phase that **captures projectiles** and throws them back
- Summons Kolmisilmän apuri (eye minions)
- Chase is global: leaving the biome does not end the fight

Defeat: body splits, **red portal** to The Work (End) spawns.

This tree’s loadout (`LIGHT_BULLET` + `BOMB`, 4 hp) cannot win this fight without mountain shops and perks along the path.

## The Work (End) (`boss_victoryroom`, id 1)

[The Work (End)](https://noita.wiki.gg/wiki/The_Work_(End)). One of three places named The Work (also Hell below the lava sea, Sky above). **This** room is the main-path credits.

Altar in the center. Slotting the Sampo runs `sampo_start_ending_sequence.lua`:

- `GameAddFlagRun("ending_game_completed")`
- `GameOnCompleted()`
- A gold wave turns the world to gold / gold vein and usually **kills** the player

`room_result` checks the flag **before** the hp death cutoff so a gold-kill still counts as `won`. Standing in `$biome_boss_victoryroom` also counts as `won` in this tree (reached the end room).

11 orbs: gold wave does not kill (pure ending). That is not the New Game default.

The Work (Hell) is **not** this terminal. Digging the lava sea under the Laboratory reaches Hell; `biome_id` would not be `boss_victoryroom`.

## Flags and packet

| Event | How we see it |
| --- | --- |
| Enter Laboratory | `biome_id` 2 |
| Hold Sampo / fight starts | not a packet field (wand/item kind may change) |
| Kolmisilmä dead, red portal | still id 2 until you take the portal |
| Enter The Work | `biome_id` 1 → `reason=won` |
| Sampo in the altar | `ending_game_completed` → `reason=won` even if hp then hits 0 |

`reason=won` at `biome_id` 4 is the **old** e10 holy-mountain terminal, not the campaign.
