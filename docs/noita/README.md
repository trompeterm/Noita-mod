# Noita (vanilla)

This folder is the **game**, not the mod. Episode codes, reward amounts, and packet layout stay in [agents.md](../../agents.md) and the Lua it names. Techniques stay in [index/](../index/README.md).

Read this when changing rooms, scoring, observations, or a campaign terminal. Open one page. Do not invent a biome, a shop rule, or a win condition that is not on these pages or in `agents.md`.

Facts are from the [Noita Wiki](https://noita.wiki.gg/) (CC BY-NC-SA 3.0) and walkthroughs of the main path. Names in the packet are `EditorModel.biome_keys` substrings of `BiomeMapGetName`.

## How to read

| Question | Page |
| --- | --- |
| +y, spawn, biome map, packet `depth` / `biome_id` | [world.md](world.md) |
| Forest → Mines → … → Laboratory, in order | [path.md](path.md) |
| Shop, heal, perks, collapse, “angered the gods” | [mountain.md](mountain.md) |
| Sampo, Kolmisilmä, The Work, `ending_game_completed` | [ending.md](ending.md) |
| Fly, wands, flasks, kick, stains vs our heads | [play.md](play.md) |
| Crafter-style first-unlock DAG (elite key, swarm viewer) | [achievements.md](achievements.md) |

## Packet `biome_id`

First match in `EditorModel.biome_keys` (`game/mod/files/editor/model.lua`). `0` = no key (Forest, side biomes, unknown).

| id | key | English |
| --- | --- | --- |
| 1 | `boss_victoryroom` | The Work (End) |
| 2 | `boss_arena` | The Laboratory |
| 3 | `coalmine_alt` | Collapsed Mines |
| 4 | `holymountain` | Holy Mountain |
| 5 | `excavationsite` | Coal Pits |
| 6 | `snowcastle` | Hiisi Base |
| 7 | `snowcave` | Snowy Depths |
| 8 | `rainforest` | Underground Jungle |
| 9 | `wandcave` | Magical Temple (side) |
| 10 | `crypt` | Temple of the Art |
| 11 | `vault` | The Vault |
| 12 | `coalmine` | Mines |

Holy mountain is a **state** on the path. Mines `won` is The Work ([ending.md](ending.md), [agents.md](../../agents.md) § Mines).

## Main path (one screen)

```
Forest (y < 0, biome_id 0)
  → Mines (12)
  → Holy Mountain (4)
  → Coal Pits (5)
  → Holy Mountain (4)
  → Snowy Depths (7)
  → Holy Mountain (4)
  → Hiisi Base (6)
  → Holy Mountain (4)
  → Underground Jungle (8)
  → Holy Mountain (4)
  → The Vault (11)
  → Holy Mountain (4)
  → Temple of the Art (10)
  → Holy Mountain (4)  [red portal]
  → The Laboratory (2)  [Sampo → Kolmisilmä]
  → The Work (1)        [won]
```

There is **no** holy mountain between Forest and Mines. Every later pair has one. All portals on a floor lead to the **same** mountain.

## This tree

`world = mines` keeps the vanilla biome map. Spawn is the Forest, east through the mountain hall, then down. Loadout: `LIGHT_BULLET`, `BOMB`, water flask, `hp = 4`. The editor room is not stamped.

## Sources

- [Biomes](https://noita.wiki.gg/wiki/Biomes)
- [Holy Mountain](https://noita.wiki.gg/wiki/Holy_Mountain)
- [Mines](https://noita.wiki.gg/wiki/Mines), [Forest](https://noita.wiki.gg/wiki/Forest)
- [The Laboratory](https://noita.wiki.gg/wiki/The_Laboratory), [Kolmisilmä](https://noita.wiki.gg/wiki/Kolmisilm%C3%A4)
- [The Work (End)](https://noita.wiki.gg/wiki/The_Work_(End)), [Sampo](https://noita.wiki.gg/wiki/Sampo)
- [World generation](https://noita.wiki.gg/wiki/World_generation), [Modding: custom environment](https://noita.wiki.gg/wiki/Modding:_Making_a_custom_environment)
