# Play

What Minä can do, and which of those verbs this tree actually emits. Actions: [index/action.md](../index/action.md).

## Body

The player flies (levitate) with a limited bar, walks, jumps, kicks, and aims a wand. Kick moves physics objects (tablets, crates, potions) and damages at melee range. Stains on the cape (wet, oil, acid, fire) change physics: wet puts out fire and conducts electricity; oil ignites.

This tree’s episode start: **max hp 4**, **hp 4**, gold 0 unless a snapshot says otherwise. Vanilla New Game is 100 hp displayed (25 in engine units). Four hp is a short fight.

## Loadout

`noita_rl_apply_loadout` (`game/mod/files/env/run.lua`):

| Slot | Item |
| --- | --- |
| wand | `starting_wand`, the game's own |
| wand | `starting_bomb_wand`, the game's own |
| flask | `potion_water` |

Light bullet is a weak projectile. Bomb digs and kills the thrower at 4 hp. Water flask: douse fire, purify toxic sludge, cool lava to rock. Starting potion in vanilla is random; here it is always water.

Holy mountain shops sell better wands and spells for gold ([mountain.md](mountain.md)). That is the automatic teaching path if the episode is not cut at the first mountain.

## Combat heads (not in workshop)

`MultiDiscrete` in `combat.py`. Buttons the mod writes onto `ControlsComponent`: left, right, up, down, jump (also fly), fire, kick, interact, spray, throw, slots 1–4. Aim is **polar** (`aim_bin`, `aim_r`), not the unused `aim_left`/`aim_right` keys. `action_repeat = 4` (four physics frames per agent step).

Interact is the holy-mountain pickups, chests, and Sampo. Throw is flasks/tablets. Spray is the right-click flask sprinkle.

## Workshop heads (`in_workshop`)

Holy mountain shop and wand editing use a different action meaning (HiSTEVE: GUI vs world). Packet `in_workshop` switches the PPO head mask and the workshop value net. Gold in the shop is the same wallet as nuggets in the caves.

## Survival rules the path uses

| Rule | Why it matters on the path |
| --- | --- |
| Water puts out fire and cleans toxic sludge | Mines wood fire; Coal Pits sludge at the exit |
| Water + lava → rock | Laboratory lava sea; Mines lava lake |
| Electricity stuns | Hiisi Base lights; Vault |
| Polymorph (flask or mage) | Temple; mountain skip |
| Brick resists most digging | Mountains; Temple outer wall; Laboratory platforms |
| Acid eats most solids, not glass | Vault acid tanks; mountain brick (angers gods if you hit the shop) |
| Collapse curse ≈ 41 damage | Lethal at 4 hp if you stand in it |

Do not describe how a named enemy aims or pays. Entity files are not in this repo ([agents.md](../../agents.md) § Verification). Hazard **materials** and **structures** above are the laws.
