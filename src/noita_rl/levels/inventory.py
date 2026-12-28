from typing import TYPE_CHECKING

from noita_rl.levels.level import Wand

if TYPE_CHECKING:
    import random

BOLT_STAFF = "data/entities/items/starting_wand_rng.xml"
BOMB_WAND = "data/entities/items/starting_bomb_wand_rng.xml"
BOLT_SPELLS = ("SPITTER", "RUBBER_BALL", "BOUNCY_ORB")
BOMB_SPELLS = ("BOMB", "DYNAMITE", "MINE", "ROCKET", "GRENADE")
ODD_LIQUIDS = (
    "acid",
    "magic_liquid_polymorph",
    "magic_liquid_random_polymorph",
    "magic_liquid_berserk",
    "magic_liquid_charm",
    "magic_liquid_movement_faster",
)
ROLL_MAX = 100
SPECIAL_CHANCE = 50
COMMON_FLASK = 65
BLOOD_FLASK = 70
ODD_FLASK = 99
RARE_ROLL_MAX = 100000
URINE_ROLL = 666
GOLD_ROLL = 79
COMMON_FLASKS = (
    (10, "mud"),
    (20, "water_swamp"),
    (30, "water_salt"),
    (40, "swamp"),
    (50, "snow"),
)


def bolt_staff(rng: "random.Random", *, after_death: bool = True) -> Wand:
    capacity = rng.randint(2, 3)
    special = after_death and rng.randint(1, ROLL_MAX) < SPECIAL_CHANCE
    spell = rng.choice(BOLT_SPELLS) if special else "LIGHT_BULLET"
    stats = {
        "capacity": capacity,
        "reload": rng.randint(20, 28),
        "delay": rng.randint(9, 15),
        "charge": rng.randint(25, 40),
        "mana": rng.randint(80, 130),
        "shuffle": 0,
        "spread": 0,
        "per_round": 1,
    }
    return Wand(BOLT_STAFF, [spell] * min(rng.randint(1, 3), capacity), stats)


def bomb_wand(rng: "random.Random", *, after_death: bool = True) -> Wand:
    special = after_death and rng.randint(1, ROLL_MAX) < SPECIAL_CHANCE
    spell = rng.choice(BOMB_SPELLS) if special else "BOMB"
    stats = {
        "capacity": 1,
        "reload": rng.randint(1, 10),
        "delay": rng.randint(3, 8),
        "charge": rng.randint(5, 20),
        "mana": rng.randint(80, 110),
        "shuffle": 1,
        "spread": 0,
        "per_round": 1,
    }
    return Wand(BOMB_WAND, [spell], stats)


def _common_flask(rng: "random.Random") -> str:
    roll = rng.randint(1, ROLL_MAX)
    for limit, material in COMMON_FLASKS:
        if roll <= limit:
            return material
    return "water"


def _rare_flask(rng: "random.Random") -> str:
    roll = rng.randint(0, RARE_ROLL_MAX)
    if roll == URINE_ROLL:
        return "urine"
    if roll == GOLD_ROLL:
        return "gold"
    return rng.choice(("slime", "gunpowder_unstable"))


def starting_flask(rng: "random.Random", *, after_death: bool = True) -> str:
    if not after_death:
        return "water"
    roll = rng.randint(1, ROLL_MAX)
    if roll <= COMMON_FLASK:
        return _common_flask(rng)
    if roll <= BLOOD_FLASK:
        return "blood"
    if roll <= ODD_FLASK:
        return rng.choice(ODD_LIQUIDS)
    return _rare_flask(rng)


def starting_inventory(
    rng: "random.Random", *, after_death: bool = True
) -> tuple[list[Wand], list[str]]:
    return (
        [
            bolt_staff(rng, after_death=after_death),
            bomb_wand(rng, after_death=after_death),
        ],
        [starting_flask(rng, after_death=after_death)],
    )
