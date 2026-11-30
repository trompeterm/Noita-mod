from __future__ import annotations

from dataclasses import replace

from noita_rl.rest.candidates import CandidateGenerator
from noita_rl.rest.data import (
    BranchDataset,
    BranchRecord,
    decision_document,
    state_document,
)
from noita_rl.rest.domain import ProgressOutcome, RestDecision, validate_decision
from noita_rl.rest.evaluation import CheckpointBranchEvaluator, ProgressBenchmark
from noita_rl.rest.tasks import sample_state
from noita_rl.schema import validate_document


def test_rest_state_and_decisions_validate_and_conserve_inventory():
    state = sample_state("rich_shop", 7)
    candidates = CandidateGenerator(max_candidates=24).generate(state)
    assert candidates
    assert all(not validate_decision(state, decision) for decision in candidates)
    assert any(decision.purchases for decision in candidates)
    assert {
        decision.perk_choice for decision in candidates if not decision.reroll_perks
    } == {None, *state.offered_perks}
    assert any(decision.reroll_perks for decision in candidates)
    assert validate_document("rest_state", state_document(state)) == []
    assert validate_document("rest_decision", decision_document(candidates[0])) == []


def test_validator_rejects_created_spell_and_unavailable_perk():
    state = sample_state("early", 3)
    decision = CandidateGenerator(max_candidates=1).generate(state)[0]
    invalid = replace(
        decision,
        loose_spells=(*decision.loose_spells, "MADE_UP_SPELL"),
        perk_choice="MADE_UP_PERK",
        reroll_perks=False,
    )
    errors = validate_decision(state, invalid)
    assert any("creates unavailable spells" in error for error in errors)
    assert any("perk choice" in error for error in errors)


class _FakeBranchRunner:
    def __init__(self) -> None:
        self.calls = []

    def restore(self, checkpoint_id: str, rollout_seed: int) -> None:
        self.calls.append(("restore", checkpoint_id, rollout_seed))

    def apply_rest_decision(self, decision: RestDecision) -> None:
        self.calls.append(("apply", decision.key))

    def run_player_policy(self, policy_checkpoint_id: str, max_rest_rooms: int) -> ProgressOutcome:
        self.calls.append(("run", policy_checkpoint_id, max_rest_rooms))
        return ProgressOutcome(True, 1, False, False, 0.6, 120, 90, "next_rest")


def test_checkpoint_evaluator_restores_applies_and_runs_frozen_player():
    state = sample_state("early", 4)
    decision = CandidateGenerator(max_candidates=1).generate(state)[0]
    runner = _FakeBranchRunner()
    outcome = CheckpointBranchEvaluator(runner).evaluate_branch(state, decision, 99)
    assert outcome.reached_next_rest
    assert runner.calls[0] == ("restore", state.checkpoint_id, 99)
    assert runner.calls[-1] == ("run", state.player.checkpoint_id, 3)


def test_progress_benchmark_uses_downstream_branches_and_counts_them():
    state = sample_state("mobility", 5)
    decision = CandidateGenerator(max_candidates=1).generate(state)[0]
    runner = _FakeBranchRunner()
    benchmark = ProgressBenchmark(CheckpointBranchEvaluator(runner), rollout_seeds=3)
    result = benchmark.evaluate(state, decision)
    assert result.reached_next_rest_rate == 1
    assert result.mean_rest_rooms == 1
    assert benchmark.evaluator_calls == 3
    assert not hasattr(result, "ttk")
    assert not hasattr(result, "sustained_dps")


def test_branch_dataset_round_trip(tmp_path):
    state = sample_state("hazard", 8)
    decision = CandidateGenerator(max_candidates=1).generate(state)[0]
    record = BranchRecord(
        state,
        decision,
        17,
        ProgressOutcome(True, 2, False, False, 0.7, 250, 180, "horizon"),
        "fake_player_agent",
    )
    path = tmp_path / "branches.jsonl"
    BranchDataset((record,)).write_jsonl(path)
    restored = BranchDataset.read_jsonl(path).records[0]
    assert restored == record
