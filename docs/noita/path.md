# Main path

Eight biomes stacked down, a [holy mountain](mountain.md) between each pair after the Mines. Forest has no mountain. Ending: [ending.md](ending.md). Packet ids: [README.md](README.md).

Progress for this tree is **deeper `y` and later `biome_id`**, not `reason=won` until The Work.

## Sequence

| Step | Place | `biome_id` | Enter how |
| --- | --- | --- | --- |
| 0 | Forest | 0 | spawn |
| 1 | Mines | 12 | east mountain hall, then down |
| — | Holy Mountain | 4 | portals at the **bottom** of the biome |
| 2 | Coal Pits | 5 | mountain exit tunnel (right) |
| — | Holy Mountain | 4 | |
| 3 | Snowy Depths | 7 | |
| — | Holy Mountain | 4 | |
| 4 | Hiisi Base | 6 | |
| — | Holy Mountain | 4 | |
| 5 | Underground Jungle | 8 | |
| — | Holy Mountain | 4 | |
| 6 | The Vault | 11 | |
| — | Holy Mountain | 4 | |
| 7 | Temple of the Art | 10 | |
| — | last Holy Mountain | 4 | **red** portal at the bottom of the temple |
| 8 | The Laboratory | 2 | last mountain → brick bridge |
| 9 | The Work (End) | 1 | red portal after Kolmisilmä |

Collapsed Mines (`coalmine_alt`, id 3) sit under/beside the spawn mountain, not on this chain. Magical Temple (`wandcave`, id 9) is a **side** biome (west of Snowy Depths / east of the Temple).

## Forest (`biome_id` 0, `depth` 0)

Every new game spawns here. Shortest route: **east** through the mountain hall, then down into the Mines. Hall often has a cart. West is the Giant Tree and Snowy Wasteland. East over the mountain is the Desert. Caves in the Forest can drop into the Mines.

This tree’s living cost (`per_step`) applies only while `y < 0`.

## Mines (`coalmine`, 12)

First main-path biome. Soil, rock, wood shafts, coal, oil barrels, explosive crates. Liquids: water, oil, toxic sludge in dips. Fire on wood is the local killer. Weak Hiisi / hounds / slimes; Stendari (fire mage) is the early spike.

Loot: early wands, extra max HP, gold under soil. Lava lake and a chasm sit to the **east** (can skip down toward Snowy Depths). Portals at the **bottom** are the first holy mountain.

## Coal Pits (`excavationsite`, 5)

Larger, more dead ends. Coal is easy to dig; grey rock is not. Toxic sludge at the mountain exit is common. Land mines and gunpowder tanks appear. Fungal Caverns is west (higher-tier wands, harder enemies). Gold veins are dense.

## Snowy Depths (`snowcave`, 7)

Open snow and ice. Ranged Hiisi shoot from off-screen. Propane tanks, acid in glass, explosives buried in snow. Frozen rock digs easier than rock. Chasm northeast returns toward the Mines / lava lake. Magical Temple west.

## Hiisi Base (`snowcastle`, 6)

Steel corridors in ice. Electric lights stun when broken. Shield generators, toxic tanks, unstable polymorphine. All wands here are tier 3. No biome boss. Shop can spawn in the east or west wall.

## Underground Jungle (`rainforest`, 8)

Soil, vertical shafts, plants that spray poison. Large spiders (Lukki) **dig**, including into holy-mountain brick (angers the gods). Dragoncave east. Lukki Lair west, connects down to the Vault. A Fungal Caverns pocket sits inside this biome.

## The Vault (`vault`, 11)

Rusted metal, vault rock, no natural water (bring it). Acid in glass. Explosives everywhere. Stronger robots and Hiisi. Fungal altar near the next mountain. Lukki Lair northwest.

## Temple of the Art (`crypt`, 10)

Maze of two brick types: outer brick like the mountain (hard to dig), inner brick closer to dense rock. Wall traps (arrows, electricity, acid, fire). Crystal colors: red earthquake, green cursed rock, pink homing fireball. Mages and polymorph. **Red portal at the bottom** → last holy mountain → Laboratory. Not a normal “next floor” portal.

## Side biomes (do not score as the path)

Fungal Caverns, Magical Temple, Lukki Lair, Dragoncave, Desert, Pyramid, parallel worlds, The Work (Hell) under the lava sea. Useful for orbs and wands. The campaign terminal in this tree is The Work **(End)** after Kolmisilmä, not Hell.
