"""Auditable contracts for decisions made at a Noita rest room."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from enum import StrEnum


class OfferKind(StrEnum):
    SPELL = "spell"
    WAND = "wand"


@dataclass(frozen=True, slots=True)
class WandChassis:
    instance_id: str
    shuffle: bool = False
    spells_per_cast: int = 1
    cast_delay: float = 0.25
    recharge_time: float = 0.5
    mana_max: float = 100.0
    mana_charge: float = 50.0
    capacity: int = 4
    spread: float = 0.0
    speed_mult: float = 1.0

    def __post_init__(self) -> None:
        if not self.instance_id:
            raise ValueError("wand instance_id cannot be empty")
        if not 1 <= self.capacity <= 66:
            raise ValueError("wand capacity must be between 1 and 66")
        if self.spells_per_cast < 1:
            raise ValueError("spells_per_cast must be positive")
        if self.mana_max < 0 or self.mana_charge < 0 or self.speed_mult <= 0:
            raise ValueError("wand mana and speed values are invalid")


@dataclass(frozen=True, slots=True)
class WandLoadout:
    chassis: WandChassis
    spells: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if len(self.spells) > self.chassis.capacity:
            raise ValueError(f"{self.chassis.instance_id} exceeds its capacity")


@dataclass(frozen=True, slots=True)
class ShopOffer:
    id: str
    price: int
    kind: OfferKind
    spell: str | None = None
    wand: WandLoadout | None = None

    def __post_init__(self) -> None:
        if not self.id or self.price < 0:
            raise ValueError("shop offer requires an id and non-negative price")
        if self.kind == OfferKind.SPELL and (self.spell is None or self.wand is not None):
            raise ValueError("spell offer must contain exactly one spell")
        if self.kind == OfferKind.WAND and (self.wand is None or self.spell is not None):
            raise ValueError("wand offer must contain exactly one wand")


@dataclass(frozen=True, slots=True)
class PlayerPolicyProfile:
    """Capabilities of the frozen player policy that will use the selected loadout."""

    checkpoint_id: str
    aim: float = 0.5
    evasion: float = 0.5
    hazard_control: float = 0.5
    exploration: float = 0.5
    resource_management: float = 0.5
    aggression: float = 0.5

    def __post_init__(self) -> None:
        for name in (
            "aim",
            "evasion",
            "hazard_control",
            "exploration",
            "resource_management",
            "aggression",
        ):
            if not 0 <= getattr(self, name) <= 1:
                raise ValueError(f"player policy {name} must be in [0, 1]")


@dataclass(frozen=True, slots=True)
class RestState:
    id: str
    family: str
    checkpoint_id: str
    biome_index: int
    hp: float
    max_hp: float
    gold: int
    wands: tuple[WandLoadout, ...]
    loose_spells: tuple[str, ...] = ()
    perks: tuple[str, ...] = ()
    offered_perks: tuple[str, ...] = ()
    reroll_cost: int = 0
    shop: tuple[ShopOffer, ...] = ()
    player: PlayerPolicyProfile = field(
        default_factory=lambda: PlayerPolicyProfile(checkpoint_id="unknown")
    )
    max_wands: int = 4
    max_loose_spells: int = 16

    def __post_init__(self) -> None:
        if not self.id or not self.family or not self.checkpoint_id:
            raise ValueError("rest state, family, and checkpoint ids are required")
        if self.biome_index < 0 or self.max_hp <= 0 or not 0 < self.hp <= self.max_hp:
            raise ValueError("rest state health or biome is invalid")
        if self.gold < 0 or self.reroll_cost < 0:
            raise ValueError("rest state gold values cannot be negative")
        if len(self.wands) > self.max_wands or len(self.loose_spells) > self.max_loose_spells:
            raise ValueError("rest inventory exceeds configured slots")
        ids = [wand.chassis.instance_id for wand in self.wands]
        ids.extend(
            offer.wand.chassis.instance_id
            for offer in self.shop
            if offer.kind == OfferKind.WAND and offer.wand is not None
        )
        if len(ids) != len(set(ids)):
            raise ValueError("wand instance ids must be unique within a rest state")
        offer_ids = [offer.id for offer in self.shop]
        if len(offer_ids) != len(set(offer_ids)):
            raise ValueError("shop offer ids must be unique")


@dataclass(frozen=True, slots=True)
class RestDecision:
    """Complete inventory state to leave the rest room with."""

    final_wands: tuple[WandLoadout, ...]
    loose_spells: tuple[str, ...] = ()
    purchases: tuple[str, ...] = ()
    perk_choice: str | None = None
    reroll_perks: bool = False

    @property
    def key(self) -> tuple:
        return (
            tuple((wand.chassis.instance_id, wand.spells) for wand in self.final_wands),
            self.loose_spells,
            tuple(sorted(self.purchases)),
            self.perk_choice,
            self.reroll_perks,
        )


@dataclass(frozen=True, slots=True)
class ProgressOutcome:
    """Observed downstream result after the frozen player policy uses a decision."""

    reached_next_rest: bool
    rest_rooms_reached: int
    won: bool
    died: bool
    hp_fraction: float
    gold_delta: int
    elapsed_seconds: float
    terminal_reason: str

    def __post_init__(self) -> None:
        if self.rest_rooms_reached < 0 or not 0 <= self.hp_fraction <= 1:
            raise ValueError("progress outcome values are invalid")
        if self.won and self.died:
            raise ValueError("a branch cannot both win and die")
        if self.reached_next_rest != (self.rest_rooms_reached >= 1):
            raise ValueError("next-rest flag must match rest_rooms_reached")


@dataclass(frozen=True, slots=True)
class AggregatedProgress:
    legal: bool
    long_term_return: float
    reached_next_rest_rate: float
    mean_rest_rooms: float
    win_rate: float
    death_rate: float
    mean_hp_fraction: float
    mean_gold_delta: float
    lower_tail_rooms: float
    outcomes: tuple[ProgressOutcome, ...] = ()
    reason: str = ""


def decision_cost(state: RestState, decision: RestDecision) -> int:
    offers = {offer.id: offer for offer in state.shop}
    purchase_cost = sum(offers[offer_id].price for offer_id in decision.purchases if offer_id in offers)
    return purchase_cost + (state.reroll_cost if decision.reroll_perks else 0)


def validate_decision(state: RestState, decision: RestDecision) -> list[str]:
    """Validate legality and conservation without judging combat quality."""

    errors: list[str] = []
    offers = {offer.id: offer for offer in state.shop}
    if len(decision.purchases) != len(set(decision.purchases)):
        errors.append("a shop offer can be purchased only once")
    unknown = sorted(set(decision.purchases) - set(offers))
    if unknown:
        errors.append(f"unknown shop offers: {', '.join(unknown)}")
    if decision_cost(state, decision) > state.gold:
        errors.append("decision costs more gold than available")
    if decision.reroll_perks and decision.perk_choice is not None:
        errors.append("a reroll decision cannot also select an unseen perk")
    if decision.perk_choice is not None and decision.perk_choice not in state.offered_perks:
        errors.append("perk choice is not available")
    if len(decision.final_wands) > state.max_wands:
        errors.append("too many final wands")
    if len(decision.loose_spells) > state.max_loose_spells:
        errors.append("too many loose spells")

    available_wands = {wand.chassis.instance_id for wand in state.wands}
    available_spells: Counter[str] = Counter(state.loose_spells)
    for wand in state.wands:
        available_spells.update(wand.spells)
    for offer_id in decision.purchases:
        offer = offers.get(offer_id)
        if offer is None:
            continue
        if offer.kind == OfferKind.SPELL and offer.spell is not None:
            available_spells[offer.spell] += 1
        elif offer.wand is not None:
            available_wands.add(offer.wand.chassis.instance_id)
            available_spells.update(offer.wand.spells)

    final_ids = [wand.chassis.instance_id for wand in decision.final_wands]
    if len(final_ids) != len(set(final_ids)):
        errors.append("the same wand instance appears more than once")
    if not set(final_ids).issubset(available_wands):
        errors.append("decision contains an unavailable wand")
    used_spells: Counter[str] = Counter(decision.loose_spells)
    for wand in decision.final_wands:
        used_spells.update(wand.spells)
        if len(wand.spells) > wand.chassis.capacity:
            errors.append(f"{wand.chassis.instance_id} exceeds capacity")
    created = used_spells - available_spells
    if created:
        errors.append("decision creates unavailable spells: " + ", ".join(sorted(created.elements())))
    return errors
