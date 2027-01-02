# World

Coordinates, generation, and what the packet can see. Main path order: [path.md](path.md).

## Axes

Noita world pixels: **+x east, +y down**. Spawn is near `x ≈ 227`, `y ≈ −80` (Forest). Packet `y` uses the same sign. Wiki maps sometimes flip y for display; this repo does not.

The normal world is **35 840** pixels wide (70 biome-map pixels × 512). Vertical extent of the biome map is 48 pixels × 512 = 24 576 px, then sky/hell repeat.

## Biome map

`data/biome_impl/biome_map.png`: one pixel = one **512×512** chunk. Origin:

- `x = 0` is the **horizontal center** of the image
- `y = 0` is `biome_offset_y = 14` pixels down from the top of the image

Chunk for a world point: `floor(x / 512)`, `floor(y / 512)` relative to that origin. `BiomeMapGetName(wx, wy)` is the Lua name (`$biome_coalmine`, `$biome_holymountain`, …). Packet `biome_id` is the first substring hit in `EditorModel.biome_keys` ([README.md](README.md)).

Terrain is **Wang tiles** plus **pixel scenes** ([World generation](https://noita.wiki.gg/wiki/World_generation)). Layout is seed-dependent. `init.lua` freezes the seed in skills. In `world = mines` each launch gets its own seed (`CourseEnv`, column `seed` of `episodes.csv`), so a new process is a new mountain. Env `i` gets the same sequence of worlds in every run.

Many biome borders are **dense rock** / **extremely dense rock**. Holy Mountain interiors are **brickwork** that resists most digging ([mountain.md](mountain.md)).

## Packet depth

Mines encoding in `agent.lua`:

| Condition | `depth` |
| --- | --- |
| `y < 0` (Forest / sky) | 0 |
| underground | `1 + floor(y / 512)` |

So `depth ≥ 1` is “in the mountain.” `depth` is **not** “which biome.” Coal Pits, Snowy Depths, and The Work all have large positive `y`. Use `biome_id` for which biome.

Shaping Φ is the depth below the mine entrance over 512, and minus the distance to the entrance in the Forest ([reward.md](../index/reward.md)). That potential keeps increasing down the whole main path if the episode is not cut at a holy mountain.

## What the packet does not see

| Fact in the game | In the packet? |
| --- | --- |
| 16 rays, range 512, to rock and to liquid | yes (`rays`, `liquid_rays`) |
| What a ray hits | no: see the `ChunkMap` row |
| Air left, flight energy | yes (`air`, `flight`) |
| Nearby enemies / gold (slots) | yes, player-relative `dx, dy` |
| Shots in flight within 160 px, and our own bombs | yes, the 6 nearest: relative `dx, dy`, velocity and blast radius |
| Things on the ground within 160 px | yes, the 6 nearest: relative `dx, dy`, price, whether we can pay it, kind (wand, flask, perk, spell, heal, other), and for a wand what it can do |
| `biome_id`, `depth`, `y`, hp, gold, mana, stains | yes |
| `in_workshop` | yes (holy mountain shop) |
| Held wand spell ids (hashed) | yes |
| Cave topology beyond 512 px | no |
| Live 5×5 world materials | mines: `RaytraceSurfaces` air/rock/liquid at 16 px. Skills: editor `room.tiles`. No FFI `ChunkMap` |
| ChunkMap material ids | no (Lua has no cheap cell read; `CellFactory_GetType` takes a **name**, not `(x,y)`) |
| Which holy mountain (1st vs 7th) | not a field; infer from `y` / `biome_id` sequence |
| Which perk or spell lies there, collapse curse | no |

`LuaJIT` FFI `ChunkMap` (Entangled Worlds) is how mods read a dense grid. This tree does not.

## Materials (packet classes)

`Material` in `spaces.py`: air 1, rock 2, wood 3, steel 4, water 5, lava 6, snow 7, gold 8. The game has hundreds of materials (toxic sludge, acid, teleportatium, brick, …). Rays only give distances.

Water + toxic sludge → water (purify). Water + lava → rock. Fire eats wood and coal. Those reactions are the physics; the policy only sees stains.
