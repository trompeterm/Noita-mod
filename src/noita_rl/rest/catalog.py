"""Role-level spell and perk features for long-horizon loadout decisions.

The catalog intentionally contains no target damage, DPS, or time-to-kill formula.  It
describes affordances that a downstream player policy may exploit over future biomes.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class SpellProfile:
    id: str
    projectile: float = 0.0
    modifier: float = 0.0
    multicast: float = 0.0
    reach: float = 0.0
    reliability: float = 0.0
    sustain: float = 0.0
    control: float = 0.0
    digging: float = 0.0
    hazard: float = 0.0
    payload: float = 0.0
    timing: float = 0.0

    def vector(self) -> tuple[float, ...]:
        return (
            self.projectile,
            self.modifier,
            self.multicast,
            self.reach,
            self.reliability,
            self.sustain,
            self.control,
            self.digging,
            self.hazard,
            self.payload,
            self.timing,
        )


SPELLS: dict[str, SpellProfile] = {
    "LIGHT_BULLET": SpellProfile("LIGHT_BULLET", projectile=1, reach=.75, reliability=.9, sustain=.9),
    "LIGHT_BULLET_TRIGGER": SpellProfile("LIGHT_BULLET_TRIGGER", projectile=1, reach=.75, reliability=.85, sustain=.7, payload=1),
    "SPITTER": SpellProfile("SPITTER", projectile=1, reach=.4, reliability=.65, sustain=.95),
    "RUBBER_BALL": SpellProfile("RUBBER_BALL", projectile=1, reach=.8, reliability=.7, sustain=.9, control=.2),
    "CHAINSAW": SpellProfile("CHAINSAW", projectile=.5, reach=.05, reliability=.7, sustain=1, digging=.7, timing=1),
    "LUMINOUS_DRILL": SpellProfile("LUMINOUS_DRILL", projectile=.7, reach=.15, reliability=.8, sustain=.7, digging=1, timing=1),
    "BOMB": SpellProfile("BOMB", projectile=.8, reach=.25, reliability=.45, sustain=.2, control=.8, digging=1, hazard=.8),
    "NUKE": SpellProfile("NUKE", projectile=1, reach=.55, reliability=.25, sustain=.05, control=1, digging=1, hazard=1),
    "DAMAGE": SpellProfile("DAMAGE", modifier=1, reliability=.65, sustain=.65),
    "SPEED": SpellProfile("SPEED", modifier=1, reach=1, reliability=.7, sustain=.8),
    "HOMING": SpellProfile("HOMING", modifier=1, reliability=1, control=.45, sustain=.25),
    "RECHARGE": SpellProfile("RECHARGE", modifier=1, reliability=.7, sustain=.8, timing=1),
    "MANA_REDUCE": SpellProfile("MANA_REDUCE", modifier=1, reliability=.8, sustain=1, timing=.2),
    "BURST_2": SpellProfile("BURST_2", multicast=1, reliability=.7, sustain=.65, control=.5),
    "BURST_3": SpellProfile("BURST_3", multicast=1, reliability=.6, sustain=.5, control=.75),
}

SPELL_FEATURES = len(next(iter(SPELLS.values())).vector())


@dataclass(frozen=True, slots=True)
class PerkProfile:
    id: str
    defense: float = 0.0
    mobility: float = 0.0
    economy: float = 0.0
    exploration: float = 0.0
    wand_support: float = 0.0
    hazard_immunity: float = 0.0
    volatility: float = 0.0

    def vector(self) -> tuple[float, ...]:
        return (
            self.defense,
            self.mobility,
            self.economy,
            self.exploration,
            self.wand_support,
            self.hazard_immunity,
            self.volatility,
        )


PERKS: dict[str, PerkProfile] = {
    "EXTRA_HP": PerkProfile("EXTRA_HP", defense=.8),
    "SHIELD": PerkProfile("SHIELD", defense=1),
    "MOVEMENT_FASTER": PerkProfile("MOVEMENT_FASTER", mobility=.8, exploration=.3),
    "LOW_GRAVITY": PerkProfile("LOW_GRAVITY", mobility=.45, volatility=.15),
    "EXTRA_MONEY": PerkProfile("EXTRA_MONEY", economy=1),
    "ITEMS_ARE_FREE": PerkProfile("ITEMS_ARE_FREE", economy=1, wand_support=.2),
    "EDIT_WANDS_EVERYWHERE": PerkProfile("EDIT_WANDS_EVERYWHERE", exploration=.4, wand_support=1),
    "EXPLODING_CORPSES": PerkProfile("EXPLODING_CORPSES", defense=.25, hazard_immunity=.8),
    "EXPLOSION_IMMUNITY": PerkProfile("EXPLOSION_IMMUNITY", defense=.5, hazard_immunity=1),
    "ELECTRICITY_IMMUNITY": PerkProfile("ELECTRICITY_IMMUNITY", defense=.45, hazard_immunity=.7),
    "GLASS_CANNON": PerkProfile("GLASS_CANNON", wand_support=.8, volatility=1),
    "TELEPORTITIS": PerkProfile("TELEPORTITIS", mobility=.5, volatility=1),
}

PERK_FEATURES = len(next(iter(PERKS.values())).vector())


def spell_profile(spell_id: str) -> SpellProfile:
    return SPELLS.get(spell_id, SpellProfile(spell_id, reliability=.25))


def perk_profile(perk_id: str) -> PerkProfile:
    return PERKS.get(perk_id, PerkProfile(perk_id))
