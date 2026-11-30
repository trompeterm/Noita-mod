"""Auditable controls for rest-room decision evaluation."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

from noita_rl.rest.catalog import perk_profile, spell_profile
from noita_rl.rest.domain import RestDecision, RestState, decision_cost
from noita_rl.rest.evaluation import ProgressBenchmark


class NoEditBaseline:
    name = "no_edit"

    def choose(self, state: RestState, candidates: Sequence[RestDecision]) -> RestDecision:
        def changed_wands(decision: RestDecision) -> int:
            original = {
                wand.chassis.instance_id: wand.spells
                for wand in state.wands
            }
            return sum(
                original.get(wand.chassis.instance_id) != wand.spells
                for wand in decision.final_wands
            ) + abs(len(decision.final_wands) - len(state.wands))

        return min(
            candidates,
            key=lambda decision: (
                bool(decision.purchases),
                changed_wands(decision),
                decision.reroll_perks,
                -_perk_fallback(state, decision),
            ),
        )


class ProgressHeuristic:
    name = "progress_heuristic"

    def choose(self, state: RestState, candidates: Sequence[RestDecision]) -> RestDecision:
        return max(candidates, key=lambda decision: _heuristic_score(state, decision))


class DownstreamOracle:
    """Small-set reference that spends real downstream branches while choosing."""

    name = "downstream_oracle"

    def choose(
        self,
        state: RestState,
        candidates: Sequence[RestDecision],
        benchmark: ProgressBenchmark,
    ) -> RestDecision:
        best = candidates[0]
        best_return = -float("inf")
        for decision in candidates:
            if not benchmark.can_evaluate():
                break
            result = benchmark.evaluate(state, decision)
            if result.long_term_return > best_return:
                best, best_return = decision, result.long_term_return
        return best


def _perk_fallback(state: RestState, decision: RestDecision) -> float:
    if decision.perk_choice is None:
        return -0.1 if decision.reroll_perks else 0.0
    perk = perk_profile(decision.perk_choice)
    policy = state.player
    return (
        perk.defense * (1 - state.hp / state.max_hp)
        + perk.mobility * policy.exploration
        + perk.economy * policy.resource_management
        + perk.exploration * policy.exploration
        + perk.wand_support * 0.5
        + perk.hazard_immunity * (1 - policy.hazard_control)
        - perk.volatility * (1 - policy.hazard_control)
    )


def _heuristic_score(state: RestState, decision: RestDecision) -> float:
    profiles = [spell_profile(spell) for wand in decision.final_wands for spell in wand.spells]
    if profiles:
        reliability = np.mean([profile.reliability for profile in profiles])
        sustain = np.mean([profile.sustain for profile in profiles])
        coverage = max(profile.reach + profile.control + profile.digging for profile in profiles)
        hazard = np.mean([profile.hazard for profile in profiles])
    else:
        reliability = sustain = coverage = 0.0
        hazard = 1.0
    cost_fraction = decision_cost(state, decision) / max(state.gold, 1)
    return float(
        0.9 * reliability
        + 0.75 * sustain
        + 0.45 * coverage
        + 0.8 * _perk_fallback(state, decision)
        - 0.9 * hazard * (1 - state.player.hazard_control)
        - 0.12 * cost_fraction
        - 0.08 * decision.reroll_perks
    )
