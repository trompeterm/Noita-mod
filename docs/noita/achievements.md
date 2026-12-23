# Achievements

Crafter-style first-unlock graph for the mines campaign. Detection is [src/noita_rl/achievements.py](../../src/noita_rl/achievements.py). Amounts stay in Lua ([agents.md](../../agents.md)); this page is **not** a second reward table. Win is still The Work ([ending.md](ending.md)). Holy mountain is a state ([mountain.md](mountain.md)).

Crafter (Hafner 2021) is 22 nodes on several branches — gather, craft, combat, survive — not a depth chain. First unlock is +1 and equal for every node; farming a kill after the first pays 0. The geometric-mean **score** (eval) is what makes a rare diamond matter more than more wood. Minecraft/VPT is the same shape. Moon et al. 2023 (achievement distillation) needs this graph in the rollout; the contrastive encoder loss is not in this tree yet.

This tree uses the graph as the **elite key** for own-trajectory mix: `(path rank, unlock count, y)`. Combat cannot outrank the campaign. Two mines lives, the one that edited a wand wins. Φ-farm depth is last.

The swarm viewer reconstructs the same graph from `trace.csv` and shows counts from `episodes.csv`.

## Branches

```mermaid
flowchart TD
  subgraph gather [Gather]
    gold[gold]
    gold50[gold_50]
    gold200[gold_200]
    gold --> gold50 --> gold200
  end
  subgraph wand [Wand]
    fire[fire]
    bombWand[bomb_wand]
    fireBomb[fire_bomb]
    newSpell[new_spell]
    shop[shop]
    buy[buy]
    wandEdit[wand_edit]
    threeSpells[three_spells]
    fire --> bombWand --> fireBomb
    fire --> newSpell --> threeSpells
    shop --> buy
    shop --> wandEdit --> threeSpells
    gold50 --> shop
    gold200 --> buy
  end
  subgraph flask [Flask]
    holdFlask[hold_flask]
    spray[spray]
    throwFlask[throw]
    wet[wet]
    douse[douse]
    holdFlask --> spray --> wet --> douse
    holdFlask --> throwFlask
  end
  subgraph combat [Combat]
    kick[kick]
    hurt[hurt_enemy]
    firstKill[first_kill]
    fire --> hurt --> firstKill
    kick --> firstKill
  end
  subgraph survive [Survive]
    fly[fly]
    extraHp[extra_hp]
    mountainHeal[mountain_heal]
  end
  subgraph path [Path]
    eastHall[east_hall]
    mines[enter_mines]
    m1[mountain_mines]
    pits[enter_coal_pits]
    snowy[enter_snowy]
    hiisi[enter_hiisi]
    jungle[enter_jungle]
    vault[enter_vault]
    temple[enter_temple]
    lastM[last_mountain]
    lab[enter_lab]
    work[the_work]
    eastHall --> mines --> m1 --> pits --> snowy --> hiisi --> jungle --> vault --> temple --> lastM --> lab --> work
    m1 --> shop
    m1 --> mountainHeal
    m1 --> extraHp
  end
```

Edges are the usual order in play, not a gate. Lava-lake skips still unlock the floor they enter ([path.md](path.md)).

## Catalog

First time this life. Packet fields only; no Agent version bump.

**Gather** (Crafter collect_wood → coal)

| id | Unlock |
| --- | --- |
| `gold` | wallet `gold > 0` |
| `gold_50` | `gold >= 50` |
| `gold_200` | `gold >= 200` |

Shop prices are seed-dependent; 50 and 200 cover a cheap spell and a wand ([play.md](play.md)).

**Wand** (Crafter table / pickaxe / sword)

| id | Unlock |
| --- | --- |
| `fire` | `fire` in buttons |
| `bomb_wand` | held slot 2, wand |
| `fire_bomb` | bomb wand and fire |
| `new_spell` | active `wand_spells` differ from the first snapshot of that slot (starter `LIGHT_BULLET` / `BOMB`) |
| `shop` | `in_workshop` |
| `buy` | workshop and gold drops |
| `wand_edit` | workshop and `wand_spells` change |
| `three_spells` | ≥3 distinct hashes on the active wand |

**Flask / stains** (Crafter drink / sapling / plant)

| id | Unlock |
| --- | --- |
| `hold_flask` | `held_kind` flask |
| `spray` | flask and spray |
| `throw` | flask and throw |
| `wet` | wet stain |
| `douse` | fire stain, then fire off while wet |

Water puts out mines wood fire ([play.md](play.md)).

**Combat** (Crafter zombie / skeleton — once)

| id | Unlock |
| --- | --- |
| `kick` | kick button |
| `hurt_enemy` | nearest packed enemy hp falls |
| `first_kill` | that enemy is gone, gold rose, and fire or kick was on |

Walking out of range is not a kill. Goldless kills are missed.

**Survive / mountain**

| id | Unlock |
| --- | --- |
| `fly` | fly bar `< 0.95` |
| `extra_hp` | `max_hp > 4` (heart or Extra Health) |
| `mountain_heal` | biome 4, hp rose, max hp unchanged |

Start hp is 4. Collapse curse is lethal at 4 ([mountain.md](mountain.md)).

**Path** (Steam biomes plus Mines, first mountain, Lab, Work)

| rank | id | Unlock |
| --- | --- | --- |
| 1 | `east_hall` | forest, `y < 0`, `200 < x < 900` |
| 2 | `enter_mines` | biome 12 |
| 3 | `mountain_mines` | biome 4 after mines, before later floors |
| 4 | `enter_coal_pits` | biome 5 |
| 5 | `enter_snowy` | biome 7 |
| 6 | `enter_hiisi` | biome 6 |
| 7 | `enter_jungle` | biome 8 |
| 8 | `enter_vault` | biome 11 |
| 9 | `enter_temple` | biome 10 |
| 10 | `last_mountain` | biome 4 after the temple, before Lab |
| 11 | `enter_lab` | biome 2 |
| 12 | `the_work` | biome 1 or `reason=won` |

Desert (`x > 900`), collapsed mines (id 3), Magical Temple (id 9), kill **count**, and The Work (Hell) are not achievements.

## Logs

`episodes.csv` column `achievements` is the comma-separated ids unlocked that life. `metrics.csv` has `elite_achievement` (path rank), `elite_unlocks` (count), `elite_y`. Mix is off until `enter_mines`.
