# Holy Mountain

Biome that **separates** main-path floors. Packet `biome_id` **4**. Not a win in this tree ([agents.md](../../agents.md) § Mines). Layout: [Holy Mountain](https://noita.wiki.gg/wiki/Holy_Mountain).

## Enter

Portals in a row at the **bottom** of a main-path biome. Only the player can use them in the usual case. Under each portal is an eye of brick filled with **teleportatium**; drain it or contaminate it and that portal dies until teleportatium (or unstable teleportatium) is put back.

Every portal on the **same floor** goes to the **same** shop. Re-entering does not reroll the shop, heal, or perks.

There are seven of these on the main path (after Mines, Coal Pits, Snowy Depths, Hiisi Base, Jungle, Vault, Temple). The last one, after the Temple’s red portal, opens onto the Laboratory bridge instead of a normal next biome.

## Inside (left to right, typical)

| Thing | What it does |
| --- | --- |
| Full health regeneration | One pickup, full heal |
| Spell refresher | Restores spell charges |
| Water pools | Wash stains; refill water flasks. One pool has fish (count = unique orbs on the **save**, max 36) |
| Shop | **5 wands** or **10 spells**, gold. Packet `in_workshop` is this GUI |
| Worm crystal (under shop) | Keeps worms off the shop. Break it → “you feel less safe” |
| Perk altar | Usually **1 of 3** perks; reroll machine beside it. Picking a perk: blood from the glyphs if you killed in the previous biome, water if you did not |
| Training statues | 30 000 hp; show damage numbers. Last mountain has one inert statue |
| Exit tunnel (right) | Slanted; this is the collapse trigger. Next biome is through here |

Wand **editing** (drag spells between wands) is allowed inside until collapse.

If the previous biome was cleared with **zero kills**, a pacifist chest can spawn above the altar (not in the last mountain).

## Collapse

Crossing the **upper slant of the exit tunnel**:

1. Ceiling above the perk altar falls and **blocks return**.
2. That side is cursed ~21 s (1240 frames): 2 curse damage/s, **41** total.
3. Wand editing in **that** mountain turns off.

The trigger is a volume, not “leaving the biome.” Teleport, polymorph, or digging around the volume can skip it (and keep editing). Unstable teleportatium can dump you into lava.

After collapse, lingering in the cursed zone is a death if hp is low. This tree heals to **4** max hp at episode start ([agents.md](../../agents.md)); 41 curse damage is lethal unless hp was raised in the run.

## Angering the gods

Damaging **brickwork around the shop** before collapse: “You have angered the gods” and a **Stevari** spawns. Then every later mountain in the run also gets one. After **three** Stevari kills: “The gods are enraged” and **Skoude** replace them.

Digging through the mountain **layer** away from the shop does not count. Collapse already happened → brick in that mountain can be broken without the anger message.

Lukki in the Jungle can dig into mountain brick from below and anger the gods without the player mining.

Peace with Gods (perk) stops future Stevari and pacifies existing ones.

## For the policy

`biome_id == 4` with `reason != won` is “entered a mountain.” `in_workshop` is the shop GUI ([play.md](play.md)). y-PBRS still pays for going **through** the exit (deeper `y` in the next biome). Sitting in the shop does not raise Φ. Collapse plus 4 hp is a trap if the agent loiters in the curse.
