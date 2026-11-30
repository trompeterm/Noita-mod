"""Constrained generation of complete rest-room plans."""

from __future__ import annotations

import itertools
from collections import Counter
from dataclasses import replace

from noita_rl.rest.catalog import perk_profile, spell_profile
from noita_rl.rest.domain import (
    OfferKind,
    RestDecision,
    RestState,
    ShopOffer,
    WandLoadout,
    decision_cost,
    validate_decision,
)


class CandidateGenerator:
    """Generate legal, diverse plans before a learned long-term ranker scores them."""

    def __init__(self, max_candidates: int = 64, max_purchase_items: int = 2) -> None:
        if max_candidates < 1 or max_purchase_items < 0:
            raise ValueError("candidate generator limits must be positive")
        self.max_candidates = max_candidates
        self.max_purchase_items = max_purchase_items

    def generate(self, state: RestState) -> tuple[RestDecision, ...]:
        purchase_sets = self._purchase_sets(state)
        perk_branches: list[tuple[str | None, bool]] = [(None, False), *[
            (perk, False) for perk in state.offered_perks
        ]]
        if state.reroll_cost <= state.gold:
            perk_branches.append((None, True))

        decisions: dict[tuple, RestDecision] = {}
        for purchases in purchase_sets:
            if sum(self._offer(state, offer_id).price for offer_id in purchases) > state.gold:
                continue
            layouts = self._layouts(state, purchases)
            for final_wands, loose in layouts:
                for perk_choice, reroll in perk_branches:
                    decision = RestDecision(
                        final_wands=final_wands,
                        loose_spells=loose,
                        purchases=purchases,
                        perk_choice=perk_choice,
                        reroll_perks=reroll,
                    )
                    if decision_cost(state, decision) <= state.gold and not validate_decision(state, decision):
                        decisions.setdefault(decision.key, decision)

        # Preserve coverage across perk branches before filling by low-cost plans.
        ordered = sorted(
            decisions.values(),
            key=lambda decision: (
                decision_cost(state, decision),
                decision.reroll_perks,
                decision.perk_choice or "",
                decision.key,
            ),
        )
        selected: list[RestDecision] = []
        seen_branches: set[tuple[str | None, bool]] = set()
        for decision in ordered:
            branch = (decision.perk_choice, decision.reroll_perks)
            if branch not in seen_branches:
                selected.append(decision)
                seen_branches.add(branch)
        seen_purchases = {decision.purchases for decision in selected}
        for decision in ordered:
            if decision.purchases not in seen_purchases:
                selected.append(decision)
                seen_purchases.add(decision.purchases)
        selected.extend(decision for decision in ordered if decision not in selected)
        return tuple(selected[: self.max_candidates])

    def _purchase_sets(self, state: RestState) -> list[tuple[str, ...]]:
        affordable = [offer for offer in state.shop if offer.price <= state.gold]
        sets: list[tuple[str, ...]] = [()]
        for count in range(1, min(self.max_purchase_items, len(affordable)) + 1):
            for group in itertools.combinations(affordable, count):
                if sum(offer.price for offer in group) <= state.gold:
                    sets.append(tuple(offer.id for offer in group))
        return sets

    def _layouts(
        self, state: RestState, purchases: tuple[str, ...],
    ) -> tuple[tuple[tuple[WandLoadout, ...], tuple[str, ...]], ...]:
        offers = [self._offer(state, offer_id) for offer_id in purchases]
        wands = list(state.wands)
        spell_pool = list(state.loose_spells)
        for wand in state.wands:
            spell_pool.extend(wand.spells)
        for offer in offers:
            if offer.kind == OfferKind.SPELL and offer.spell is not None:
                spell_pool.append(offer.spell)
            elif offer.wand is not None:
                wands.append(offer.wand)
                spell_pool.extend(offer.wand.spells)

        wands.sort(key=_chassis_quality, reverse=True)
        wands = wands[: state.max_wands]
        variants = [
            self._preserved_layout(state, wands, offers),
            self._redistribute(wands, spell_pool, "safe", state.max_loose_spells),
            self._redistribute(wands, spell_pool, "coverage", state.max_loose_spells),
            self._redistribute(wands, spell_pool, "concentrated", state.max_loose_spells),
        ]
        unique: dict[tuple, tuple[tuple[WandLoadout, ...], tuple[str, ...]]] = {}
        for final_wands, loose in variants:
            key = (tuple((wand.chassis.instance_id, wand.spells) for wand in final_wands), loose)
            unique[key] = (final_wands, loose)
        return tuple(unique.values())

    @staticmethod
    def _preserved_layout(
        state: RestState, selected_wands: list[WandLoadout], offers: list[ShopOffer],
    ) -> tuple[tuple[WandLoadout, ...], tuple[str, ...]]:
        selected_ids = {wand.chassis.instance_id for wand in selected_wands}
        original = {wand.chassis.instance_id: wand for wand in state.wands}
        purchased = {
            offer.wand.chassis.instance_id: offer.wand
            for offer in offers
            if offer.wand is not None
        }
        final = tuple(
            original[wand.chassis.instance_id]
            if wand.chassis.instance_id in original
            else purchased[wand.chassis.instance_id]
            for wand in selected_wands
            if wand.chassis.instance_id in selected_ids
        )
        loose = list(state.loose_spells)
        for offer in offers:
            if offer.kind == OfferKind.SPELL and offer.spell is not None:
                loose.append(offer.spell)
        return final, tuple(loose[: state.max_loose_spells])

    @staticmethod
    def _redistribute(
        wands: list[WandLoadout], spell_pool: list[str], strategy: str, max_loose: int,
    ) -> tuple[tuple[WandLoadout, ...], tuple[str, ...]]:
        ordered = sorted(spell_pool, key=lambda spell: _spell_priority(spell, strategy), reverse=True)
        if strategy == "safe":
            usable = [spell for spell in ordered if spell_profile(spell).hazard < 0.65]
            held_back = [spell for spell in ordered if spell_profile(spell).hazard >= 0.65]
        else:
            usable, held_back = ordered, []

        allocations: list[list[str]] = [[] for _ in wands]
        if strategy == "coverage":
            # Seed each chassis with a reliable action before adding support spells.
            projectiles = [spell for spell in usable if spell_profile(spell).projectile > 0]
            for index, _wand in enumerate(wands):
                if projectiles:
                    spell = projectiles.pop(0)
                    allocations[index].append(spell)
                    usable.remove(spell)

        wand_order = range(len(wands))
        if strategy == "coverage":
            for spell in usable:
                eligible = [
                    index for index in wand_order
                    if len(allocations[index]) < wands[index].chassis.capacity
                ]
                if not eligible:
                    held_back.append(spell)
                    continue
                index = min(eligible, key=lambda item: len(allocations[item]))
                allocations[index].append(spell)
        else:
            cursor = 0
            for spell in usable:
                while cursor < len(wands) and len(allocations[cursor]) >= wands[cursor].chassis.capacity:
                    cursor += 1
                if cursor >= len(wands):
                    held_back.append(spell)
                else:
                    allocations[cursor].append(spell)

        final_wands = tuple(
            replace(wand, spells=tuple(_order_wand_spells(spells)))
            for wand, spells in zip(wands, allocations, strict=True)
        )
        return final_wands, tuple(held_back[:max_loose])

    @staticmethod
    def _offer(state: RestState, offer_id: str) -> ShopOffer:
        return next(offer for offer in state.shop if offer.id == offer_id)


def _chassis_quality(wand: WandLoadout) -> float:
    chassis = wand.chassis
    return (
        0.22 * min(chassis.capacity / 10, 1)
        + 0.20 * min(chassis.mana_charge / 200, 1)
        + 0.12 * min(chassis.mana_max / 500, 1)
        + 0.15 * min(chassis.spells_per_cast / 4, 1)
        + 0.12 * min(1 / max(chassis.cast_delay + 0.15, 0.05), 4) / 4
        + 0.12 * min(1 / max(chassis.recharge_time + 0.15, 0.05), 4) / 4
        + 0.07 * (not chassis.shuffle)
    )


def _spell_priority(spell_id: str, strategy: str) -> float:
    profile = spell_profile(spell_id)
    base = (
        1.2 * profile.reliability
        + profile.sustain
        + 0.7 * profile.reach
        + 0.6 * profile.control
        + 0.7 * profile.digging
        + 0.5 * profile.payload
        + 0.45 * profile.timing
    )
    if strategy == "safe":
        return base - 2.0 * profile.hazard
    if strategy == "coverage":
        return base + 0.5 * profile.projectile + 0.3 * profile.digging
    return base + 0.35 * profile.modifier + 0.35 * profile.multicast


def _order_wand_spells(spells: list[str]) -> list[str]:
    # Modifiers and multicast draw the actions that follow them; payload-capable actions
    # precede hazards.  This is ordering syntax, not a local damage score.
    return sorted(
        spells,
        key=lambda spell: (
            -spell_profile(spell).modifier,
            -spell_profile(spell).multicast,
            -spell_profile(spell).payload,
            spell_profile(spell).hazard,
            spell,
        ),
    )


def perk_branch_value(perk_id: str, state: RestState) -> float:
    """Auditable fallback used only to ensure candidate diversity."""

    profile = perk_profile(perk_id)
    player = state.player
    volatility_cost = profile.volatility * (1 - player.hazard_control)
    return (
        profile.defense * (1 - state.hp / state.max_hp)
        + profile.mobility * player.exploration
        + profile.economy * (1 - player.resource_management / 2)
        + profile.exploration * player.exploration
        + profile.wand_support * 0.5
        + profile.hazard_immunity * (1 - player.hazard_control)
        - volatility_cost
    )


def spell_conservation(state: RestState, decision: RestDecision) -> Counter[str]:
    """Return spells deliberately left behind, useful for audit logs."""

    available = Counter(state.loose_spells)
    for wand in state.wands:
        available.update(wand.spells)
    offers = {offer.id: offer for offer in state.shop}
    for offer_id in decision.purchases:
        offer = offers[offer_id]
        if offer.spell is not None:
            available[offer.spell] += 1
        if offer.wand is not None:
            available.update(offer.wand.spells)
    used = Counter(decision.loose_spells)
    for wand in decision.final_wands:
        used.update(wand.spells)
    return available - used
