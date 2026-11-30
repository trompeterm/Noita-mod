"""Downstream player-progress evaluation for rest-room decisions."""

from __future__ import annotations

import hashlib
import math
import random
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol

import numpy as np

from noita_rl.rest.catalog import perk_profile, spell_profile
from noita_rl.rest.domain import (
    AggregatedProgress,
    ProgressOutcome,
    RestDecision,
    RestState,
    decision_cost,
    validate_decision,
)


class ProgressionEvaluator(Protocol):
    """One checkpoint branch executed by the frozen player policy."""

    def evaluate_branch(
        self, state: RestState, decision: RestDecision, rollout_seed: int,
    ) -> ProgressOutcome: ...


class PlayerBranchRunner(Protocol):
    """Game integration needed for real checkpoint branching."""

    def restore(self, checkpoint_id: str, rollout_seed: int) -> None: ...

    def apply_rest_decision(self, decision: RestDecision) -> None: ...

    def run_player_policy(
        self, policy_checkpoint_id: str, max_rest_rooms: int,
    ) -> ProgressOutcome: ...


@dataclass(slots=True)
class CheckpointBranchEvaluator:
    """Production adapter: restore, apply a plan, then run the player agent."""

    runner: PlayerBranchRunner
    max_rest_rooms: int = 3

    def evaluate_branch(
        self, state: RestState, decision: RestDecision, rollout_seed: int,
    ) -> ProgressOutcome:
        errors = validate_decision(state, decision)
        if errors:
            raise ValueError("illegal rest decision: " + "; ".join(errors))
        self.runner.restore(state.checkpoint_id, rollout_seed)
        self.runner.apply_rest_decision(decision)
        return self.runner.run_player_policy(state.player.checkpoint_id, self.max_rest_rooms)


@dataclass(slots=True)
class CallbackBranchEvaluator:
    """Small adapter for an external agent worker or test harness."""

    callback: Callable[[RestState, RestDecision, int], ProgressOutcome]

    def evaluate_branch(
        self, state: RestState, decision: RestDecision, rollout_seed: int,
    ) -> ProgressOutcome:
        return self.callback(state, decision, rollout_seed)


class SurrogateProgressionEvaluator:
    """Pipeline-only stand-in when game checkpoint branches are unavailable.

    This model scores broad loadout affordances and player-policy compatibility over
    future biome transitions.  It has no enemy target, damage integration, DPS, or TTK.
    Results from it must be labelled surrogate and must not be presented as game evidence.
    """

    def __init__(self, horizon: int = 3) -> None:
        if horizon < 1:
            raise ValueError("progress horizon must be positive")
        self.horizon = horizon

    def evaluate_branch(
        self, state: RestState, decision: RestDecision, rollout_seed: int,
    ) -> ProgressOutcome:
        errors = validate_decision(state, decision)
        if errors:
            raise ValueError("illegal rest decision: " + "; ".join(errors))
        rng = random.Random(rollout_seed)
        capability = _capabilities(state, decision)
        hp_fraction = state.hp / state.max_hp
        rooms = 0
        elapsed = 0.0
        gold_delta = -decision_cost(state, decision)
        for offset in range(self.horizon):
            difficulty = min(0.34 + 0.075 * (state.biome_index + offset), 0.9)
            policy = state.player
            navigation = 0.55 * policy.evasion + 0.45 * policy.exploration
            compatibility = (
                capability["reliability"] * (0.35 + 0.65 * policy.aim)
                + capability["sustain"] * (0.4 + 0.6 * policy.resource_management)
                + capability["safety"] * (0.35 + 0.65 * policy.hazard_control)
                + capability["coverage"] * (0.4 + 0.6 * policy.exploration)
                + capability["defense"]
                + navigation
            ) / 6
            logit = 6.2 * (compatibility + 0.22 * hp_fraction - difficulty)
            survive_probability = 1 / (1 + math.exp(-logit))
            elapsed += rng.uniform(75, 210) * (1.15 - 0.3 * capability["mobility"])
            if rng.random() >= survive_probability:
                hp_fraction = 0.0
                return ProgressOutcome(
                    reached_next_rest=rooms >= 1,
                    rest_rooms_reached=rooms,
                    won=False,
                    died=True,
                    hp_fraction=0.0,
                    gold_delta=gold_delta,
                    elapsed_seconds=elapsed,
                    terminal_reason="death",
                )
            rooms += 1
            attrition = difficulty * (0.42 - 0.20 * capability["defense"])
            attrition += 0.16 * (1 - capability["safety"])
            hp_fraction = float(np.clip(hp_fraction - rng.uniform(0.35, 0.85) * attrition, 0.05, 1))
            gold_delta += round(
                rng.uniform(90, 230)
                * (0.65 + 0.35 * state.player.exploration)
                * (1 + 0.4 * capability["economy"])
            )
        won = state.biome_index + rooms >= 7
        return ProgressOutcome(
            reached_next_rest=True,
            rest_rooms_reached=rooms,
            won=won,
            died=False,
            hp_fraction=hp_fraction,
            gold_delta=gold_delta,
            elapsed_seconds=elapsed,
            terminal_reason="win" if won else "horizon",
        )


class ProgressBenchmark:
    """Charge and aggregate matched downstream player-agent branches."""

    def __init__(
        self,
        evaluator: ProgressionEvaluator,
        rollout_seeds: int = 4,
        seed_stride: int = 7_919,
    ) -> None:
        if rollout_seeds < 1:
            raise ValueError("rollout_seeds must be positive")
        self.evaluator = evaluator
        self.rollout_seeds = rollout_seeds
        self.seed_stride = seed_stride
        self.evaluator_calls = 0
        self.call_limit: int | None = None

    def can_evaluate(self) -> bool:
        return self.call_limit is None or self.evaluator_calls + self.rollout_seeds <= self.call_limit

    def evaluate(self, state: RestState, decision: RestDecision) -> AggregatedProgress:
        errors = validate_decision(state, decision)
        if errors:
            return AggregatedProgress(
                legal=False,
                long_term_return=-1.0,
                reached_next_rest_rate=0.0,
                mean_rest_rooms=0.0,
                win_rate=0.0,
                death_rate=1.0,
                mean_hp_fraction=0.0,
                mean_gold_delta=0.0,
                lower_tail_rooms=0.0,
                reason="; ".join(errors),
            )
        if not self.can_evaluate():
            raise RuntimeError("progress evaluator call limit exhausted")
        outcomes = tuple(
            self.evaluator.evaluate_branch(
                state,
                decision,
                (stable_state_seed(state.id) + self.seed_stride * seed) % 2_147_483_647,
            )
            for seed in range(self.rollout_seeds)
        )
        self.evaluator_calls += self.rollout_seeds
        return aggregate_progress(outcomes)


def aggregate_progress(outcomes: Sequence[ProgressOutcome]) -> AggregatedProgress:
    if not outcomes:
        raise ValueError("at least one downstream branch is required")
    next_rest = np.asarray([outcome.reached_next_rest for outcome in outcomes], dtype=float)
    rooms = np.asarray([outcome.rest_rooms_reached for outcome in outcomes], dtype=float)
    wins = np.asarray([outcome.won for outcome in outcomes], dtype=float)
    deaths = np.asarray([outcome.died for outcome in outcomes], dtype=float)
    hp = np.asarray([outcome.hp_fraction for outcome in outcomes], dtype=float)
    gold = np.asarray([outcome.gold_delta for outcome in outcomes], dtype=float)
    lower_count = max(1, math.ceil(len(rooms) * 0.25))
    lower_tail = float(np.sort(rooms)[:lower_count].mean())
    horizon = max(float(rooms.max()), 1.0)
    resource_term = float(np.tanh(gold.mean() / 500))
    long_term_return = (
        0.38 * next_rest.mean()
        + 0.28 * (rooms.mean() / max(horizon, 3.0))
        + 0.12 * (lower_tail / max(horizon, 3.0))
        + 0.12 * hp.mean()
        + 0.08 * wins.mean()
        + 0.02 * resource_term
        - 0.35 * deaths.mean()
        - 0.04 * rooms.std()
    )
    return AggregatedProgress(
        legal=True,
        long_term_return=float(np.clip(long_term_return, -1, 1)),
        reached_next_rest_rate=float(next_rest.mean()),
        mean_rest_rooms=float(rooms.mean()),
        win_rate=float(wins.mean()),
        death_rate=float(deaths.mean()),
        mean_hp_fraction=float(hp.mean()),
        mean_gold_delta=float(gold.mean()),
        lower_tail_rooms=lower_tail,
        outcomes=tuple(outcomes),
    )


def stable_state_seed(state_id: str) -> int:
    """Stable per-checkpoint random-number block for paired branch comparisons."""

    return int.from_bytes(hashlib.sha256(state_id.encode("utf-8")).digest()[:4], "little")


def _capabilities(state: RestState, decision: RestDecision) -> dict[str, float]:
    spell_profiles = [spell_profile(spell) for wand in decision.final_wands for spell in wand.spells]
    if spell_profiles:
        reliability = float(np.mean([profile.reliability for profile in spell_profiles]))
        sustain = float(np.mean([profile.sustain for profile in spell_profiles]))
        reach = max(profile.reach for profile in spell_profiles)
        control = max(profile.control for profile in spell_profiles)
        digging = max(profile.digging for profile in spell_profiles)
        hazard = float(np.mean([profile.hazard for profile in spell_profiles]))
        payload = max(profile.payload for profile in spell_profiles)
    else:
        reliability = sustain = reach = control = digging = hazard = payload = 0.0

    selected_perks = [*state.perks]
    if decision.perk_choice is not None:
        selected_perks.append(decision.perk_choice)
    perks = [perk_profile(perk) for perk in selected_perks]
    defense = min(sum(perk.defense for perk in perks), 1.5) / 1.5
    mobility = min(sum(perk.mobility for perk in perks), 1.0)
    economy = min(sum(perk.economy for perk in perks), 1.0)
    immunity = min(sum(perk.hazard_immunity for perk in perks), 1.0)
    volatility = min(sum(perk.volatility for perk in perks), 1.0)
    safety = float(np.clip(1 - hazard * (1 - immunity) - volatility * 0.35, 0, 1))
    coverage = float(np.clip((reach + control + digging + payload) / 3, 0, 1))
    chassis_reliability = np.mean([
        (not wand.chassis.shuffle) * 0.25
        + min(wand.chassis.mana_charge / 150, 1) * 0.35
        + min(wand.chassis.capacity / 8, 1) * 0.20
        + min(wand.chassis.mana_max / 300, 1) * 0.20
        for wand in decision.final_wands
    ]) if decision.final_wands else 0.0
    return {
        "reliability": float(np.clip(0.7 * reliability + 0.3 * chassis_reliability, 0, 1)),
        "sustain": sustain,
        "safety": safety,
        "coverage": coverage,
        "defense": defense,
        "mobility": mobility,
        "economy": economy,
    }
