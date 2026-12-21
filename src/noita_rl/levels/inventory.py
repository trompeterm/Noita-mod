"""Random starting inventories: any of those a new game of Noita can start with.

Vanilla starts with a Bolt staff (data/scripts/gun/procedural/starting_wand.lua), a Bomb
wand (starting_bomb_wand.lua) and a flask (data/scripts/items/potion_starting.lua). Their
stats are random in fixed ranges. After the player's first death, each wand's spell is
replaced 49% of the time and the flask's water is replaced by a random liquid;
starting_inventory() draws from all of those (after_death=True) or only the first-run
ones (after_death=False). The mod loads the same wand entities, removes their randomizing
scripts and applies these values (mod/files/editor/loadout.lua).
"""

from __future__ import annotations

import random

from noita_rl.levels.level import Wand

BOLT_STAFF = "data/entities/items/starting_wand_rng.xml"
BOMB_WAND = "data/entities/items/starting_bomb_wand_rng.xml"
BOLT_SPELLS = ("SPITTER", "RUBBER_BALL", "BOUNCY_ORB")
BOMB_SPELLS = ("BOMB", "DYNAMITE", "MINE", "ROCKET", "GRENADE")
ODD_LIQUIDS = ("acid", "magic_liquid_polymorph", "magic_liquid_random_polymorph", "magic_liquid_berserk",
               "magic_liquid_charm", "magic_liquid_movement_faster")


def bolt_staff(rng: random.Random, after_death: bool = True) -> Wand:
    capacity = rng.randint(2, 3)
    spell = rng.choice(BOLT_SPELLS) if after_death and rng.randint(1, 100) < 50 else "LIGHT_BULLET"
    stats = {"capacity": capacity, "reload": rng.randint(20, 28), "delay": rng.randint(9, 15),
             "charge": rng.randint(25, 40), "mana": rng.randint(80, 130), "shuffle": 0, "spread": 0, "per_round": 1}
    return Wand(BOLT_STAFF, [spell] * min(rng.randint(1, 3), capacity), stats)


def bomb_wand(rng: random.Random, after_death: bool = True) -> Wand:
    spell = rng.choice(BOMB_SPELLS) if after_death and rng.randint(1, 100) < 50 else "BOMB"
    stats = {"capacity": 1, "reload": rng.randint(1, 10), "delay": rng.randint(3, 8),
             "charge": rng.randint(5, 20), "mana": rng.randint(80, 110), "shuffle": 1, "spread": 0, "per_round": 1}
    return Wand(BOMB_WAND, [spell], stats)


def starting_flask(rng: random.Random, after_death: bool = True) -> str:
    if not after_death:
        return "water"
    roll = rng.randint(1, 100)
    if roll <= 65:
        roll = rng.randint(1, 100)
        for limit, material in ((10, "mud"), (20, "water_swamp"), (30, "water_salt"), (40, "swamp"), (50, "snow")):
            if roll <= limit:
                return material
        return "water"
    if roll <= 70:
        return "blood"
    if roll <= 99:
        return rng.choice(ODD_LIQUIDS)
    roll = rng.randint(0, 100_000)
    if roll == 666:
        return "urine"
    if roll == 79:
        return "gold"
    return rng.choice(("slime", "gunpowder_unstable"))


def starting_inventory(rng: random.Random, after_death: bool = True) -> tuple[list[Wand], list[str]]:
    """(wands, flask materials) of one possible start of a game."""
    return [bolt_staff(rng, after_death), bomb_wand(rng, after_death)], [starting_flask(rng, after_death)]
