"""ID-free features for downstream progress prediction."""

from __future__ import annotations

import numpy as np

from noita_rl.rest.catalog import PERK_FEATURES, SPELL_FEATURES, perk_profile, spell_profile
from noita_rl.rest.domain import OfferKind, RestDecision, RestState, decision_cost

STATE_FEATURES = 29
DECISION_FEATURES = 46


def state_vector(state: RestState) -> np.ndarray:
    player = state.player
    owned_perks = _aggregate_perks(state.perks, reducer="sum")
    offered_perks = _aggregate_perks(state.offered_perks, reducer="mean")
    prices = [offer.price for offer in state.shop]
    values = np.asarray([
        min(state.biome_index / 7, 1.5),
        state.hp / state.max_hp,
        min(state.gold / 2_000, 2),
        state.reroll_cost / max(state.gold, 1),
        len(state.wands) / max(state.max_wands, 1),
        len(state.loose_spells) / max(state.max_loose_spells, 1),
        player.aim,
        player.evasion,
        player.hazard_control,
        player.exploration,
        player.resource_management,
        player.aggression,
        *owned_perks,
        *offered_perks,
        sum(offer.kind == OfferKind.SPELL for offer in state.shop) / max(len(state.shop), 1),
        sum(offer.kind == OfferKind.WAND for offer in state.shop) / max(len(state.shop), 1),
        np.mean(prices) / 1_000 if prices else 0.0,
    ], dtype=np.float32)
    if values.shape != (STATE_FEATURES,):
        raise ValueError(f"rest-state feature contract changed: {values.shape}")
    return values


def decision_vector(state: RestState, decision: RestDecision) -> np.ndarray:
    cost = decision_cost(state, decision)
    selected_perk = _aggregate_perks(
        () if decision.perk_choice is None else (decision.perk_choice,), reducer="sum",
    )
    chassis = np.asarray([
        (
            float(wand.chassis.shuffle),
            wand.chassis.spells_per_cast / 4,
            wand.chassis.cast_delay / 2,
            wand.chassis.recharge_time / 3,
            wand.chassis.mana_max / 500,
            wand.chassis.mana_charge / 500,
            wand.chassis.capacity / 16,
            wand.chassis.spread / 30,
            wand.chassis.speed_mult / 2,
        )
        for wand in decision.final_wands
    ], dtype=np.float32)
    chassis_mean = chassis.mean(axis=0) if len(chassis) else np.zeros(9, dtype=np.float32)
    spells = [spell_profile(spell).vector() for wand in decision.final_wands for spell in wand.spells]
    spell_matrix = np.asarray(spells, dtype=np.float32)
    spell_mean = spell_matrix.mean(axis=0) if len(spell_matrix) else np.zeros(SPELL_FEATURES, dtype=np.float32)
    spell_max = spell_matrix.max(axis=0) if len(spell_matrix) else np.zeros(SPELL_FEATURES, dtype=np.float32)
    hazard_fraction = (
        float(np.mean([spell_profile(spell).hazard > 0 for wand in decision.final_wands for spell in wand.spells]))
        if spells else 0.0
    )
    role_coverage = min(float(np.count_nonzero(spell_max > 0.25)) / SPELL_FEATURES, 1.0)
    values = np.asarray([
        cost / max(state.gold, 1),
        (state.gold - cost) / 2_000,
        len(decision.purchases) / max(len(state.shop), 1),
        float(decision.reroll_perks),
        *selected_perk,
        len(decision.final_wands) / max(state.max_wands, 1),
        len(decision.loose_spells) / max(state.max_loose_spells, 1),
        *chassis_mean,
        *spell_mean,
        *spell_max,
        hazard_fraction,
        role_coverage,
    ], dtype=np.float32)
    if values.shape != (DECISION_FEATURES,):
        raise ValueError(f"rest-decision feature contract changed: {values.shape}")
    return values


def pair_vector(state: RestState, decision: RestDecision) -> np.ndarray:
    return np.concatenate((state_vector(state), decision_vector(state, decision)))


def _aggregate_perks(perks: tuple[str, ...], reducer: str) -> np.ndarray:
    if not perks:
        return np.zeros(PERK_FEATURES, dtype=np.float32)
    matrix = np.asarray([perk_profile(perk).vector() for perk in perks], dtype=np.float32)
    if reducer == "sum":
        return np.clip(matrix.sum(axis=0), 0, 2)
    return matrix.mean(axis=0)
