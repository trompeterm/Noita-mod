"""Seeded rest-room states for pipeline development and held-out evaluation."""

from __future__ import annotations

import random
from collections.abc import Iterable

from noita_rl.rest.catalog import PERKS, SPELLS
from noita_rl.rest.domain import (
    OfferKind,
    PlayerPolicyProfile,
    RestState,
    ShopOffer,
    WandChassis,
    WandLoadout,
)

FAMILIES = ("early", "low_health", "rich_shop", "hazard", "mobility", "late_game")


def sample_state(family: str, seed: int, split: str = "train") -> RestState:
    if family not in FAMILIES:
        raise ValueError(f"unknown rest-state family: {family}")
    if split not in {"train", "validation", "test", "ood"}:
        raise ValueError(f"unknown split: {split}")
    salt = {"train": 0, "validation": 100_000, "test": 200_000, "ood": 300_000}[split]
    rng = random.Random(seed + salt)
    ood = split == "ood"
    biome = {
        "early": rng.randint(0, 1),
        "low_health": rng.randint(1, 4),
        "rich_shop": rng.randint(1, 4),
        "hazard": rng.randint(2, 5),
        "mobility": rng.randint(1, 5),
        "late_game": rng.randint(4, 6),
    }[family]
    max_hp = rng.choice([100, 125, 150, 175, 200])
    hp_fraction = rng.uniform(0.15, 0.42) if family == "low_health" else rng.uniform(0.45, 1.0)
    gold = rng.randint(700, 1_800) if family == "rich_shop" else rng.randint(80, 900)
    if ood:
        gold += rng.choice([0, 1_500])
        biome = min(6, biome + 1)

    spell_ids = list(SPELLS)
    rng.shuffle(spell_ids)
    inventory_spells = spell_ids[: rng.randint(6, 11)]
    wands = []
    cursor = 0
    for wand_index in range(rng.randint(2, 4)):
        capacity = rng.randint(3, 7 if not ood else 10)
        count = min(rng.randint(1, capacity), len(inventory_spells) - cursor)
        chassis = WandChassis(
            instance_id=f"{split}_{family}_{seed}_wand_{wand_index}",
            shuffle=rng.random() < (0.45 if ood else 0.25),
            spells_per_cast=rng.choice([1, 1, 2] if not ood else [1, 2, 3]),
            cast_delay=rng.uniform(0.08, 0.6),
            recharge_time=rng.uniform(0.2, 1.2),
            mana_max=rng.uniform(80, 350),
            mana_charge=rng.uniform(20, 180),
            capacity=capacity,
            spread=rng.uniform(-4, 14),
            speed_mult=rng.uniform(0.8, 1.25),
        )
        spells = tuple(inventory_spells[cursor : cursor + count])
        cursor += count
        wands.append(WandLoadout(chassis, spells))
    loose = tuple(inventory_spells[cursor:])

    shop: list[ShopOffer] = []
    shop_spells = rng.sample(spell_ids, k=min(4, len(spell_ids)))
    for index, spell in enumerate(shop_spells):
        shop.append(ShopOffer(
            id=f"{split}_{family}_{seed}_spell_{index}",
            price=rng.randrange(60, 420, 10),
            kind=OfferKind.SPELL,
            spell=spell,
        ))
    for index in range(2):
        chassis = WandChassis(
            instance_id=f"{split}_{family}_{seed}_shop_wand_{index}",
            shuffle=rng.random() < 0.25,
            spells_per_cast=rng.choice([1, 2]),
            cast_delay=rng.uniform(0.05, 0.45),
            recharge_time=rng.uniform(0.15, 0.8),
            mana_max=rng.uniform(120, 450),
            mana_charge=rng.uniform(50, 220),
            capacity=rng.randint(4, 9),
            spread=rng.uniform(-5, 8),
            speed_mult=rng.uniform(0.9, 1.3),
        )
        shop.append(ShopOffer(
            id=f"{split}_{family}_{seed}_wand_offer_{index}",
            price=rng.randrange(180, 760, 20),
            kind=OfferKind.WAND,
            wand=WandLoadout(chassis, tuple(rng.sample(spell_ids, k=2))),
        ))

    perk_ids = list(PERKS)
    if family == "hazard":
        perk_ids[:0] = ["EXPLOSION_IMMUNITY", "ELECTRICITY_IMMUNITY"]
    rng.shuffle(perk_ids)
    offered = tuple(dict.fromkeys(perk_ids[:3]))
    player = PlayerPolicyProfile(
        checkpoint_id=f"player_{'ood' if ood else 'core'}_{seed % 3}",
        aim=rng.uniform(0.35, 0.85 if not ood else 0.65),
        evasion=rng.uniform(0.35, 0.85),
        hazard_control=rng.uniform(0.15, 0.65 if family == "hazard" else 0.85),
        exploration=rng.uniform(0.35, 0.9),
        resource_management=rng.uniform(0.3, 0.85),
        aggression=rng.uniform(0.25, 0.9),
    )
    return RestState(
        id=f"rest_{split}_{family}_{seed:05d}",
        family=family,
        checkpoint_id=f"save_{split}_{family}_{seed:05d}",
        biome_index=biome,
        hp=max_hp * hp_fraction,
        max_hp=max_hp,
        gold=gold,
        wands=tuple(wands),
        loose_spells=loose,
        perks=(),
        offered_perks=offered,
        reroll_cost=200 + 50 * biome,
        shop=tuple(shop),
        player=player,
    )


def state_suite(
    split: str,
    seeds_per_family: int,
    families: Iterable[str] = FAMILIES,
    seed_offset: int = 0,
) -> list[RestState]:
    return [
        sample_state(family, seed_offset + seed, split)
        for family in families
        for seed in range(seeds_per_family)
    ]
