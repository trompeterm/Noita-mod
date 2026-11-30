from __future__ import annotations

from dataclasses import replace

import pytest

pytest.importorskip("torch")

from noita_rl.rest.candidates import CandidateGenerator
from noita_rl.rest.data import BranchRecord
from noita_rl.rest.domain import ProgressOutcome
from noita_rl.rest.experiment import ExperimentConfig, run_experiment
from noita_rl.rest.features import DECISION_FEATURES, STATE_FEATURES, decision_vector, state_vector
from noita_rl.rest.model import ProgressRanker
from noita_rl.rest.tasks import sample_state


def test_feature_contracts_cover_state_and_complete_decision():
    state = sample_state("rich_shop", 2)
    decision = CandidateGenerator(max_candidates=1).generate(state)[0]
    assert state_vector(state).shape == (STATE_FEATURES,)
    assert decision_vector(state, decision).shape == (DECISION_FEATURES,)


def test_progress_ranker_learns_downstream_perk_outcomes():
    state = sample_state("low_health", 11)
    base = CandidateGenerator(max_candidates=24).generate(state)[0]
    good = replace(base, perk_choice=state.offered_perks[0], reroll_perks=False)
    bad = replace(base, perk_choice=state.offered_perks[1], reroll_perks=False)
    records = []
    for seed in range(16):
        records.append(BranchRecord(
            state,
            good,
            seed,
            ProgressOutcome(True, 2, False, False, 0.8, 200, 120, "horizon"),
            "fixture",
        ))
        records.append(BranchRecord(
            state,
            bad,
            seed,
            ProgressOutcome(False, 0, False, True, 0.0, -100, 30, "death"),
            "fixture",
        ))
    ranker = ProgressRanker(seed=3, ensemble_size=1, hidden=32, uncertainty_penalty=0)
    ranker.fit(records, epochs=80, batch_size=32)
    selected, prediction = ranker.choose(state, (bad, good))
    assert selected == good
    assert prediction.next_rest_probability > 0.75


def test_progress_ranker_round_trip(tmp_path):
    state = sample_state("early", 13)
    decisions = CandidateGenerator(max_candidates=2).generate(state)
    records = [
        BranchRecord(
            state,
            decision,
            index,
            ProgressOutcome(True, 1, False, False, 0.5, 50, 90, "next_rest"),
            "fixture",
        )
        for index, decision in enumerate(decisions)
    ]
    ranker = ProgressRanker(seed=9, ensemble_size=1, hidden=16)
    ranker.fit(records, epochs=2)
    path = tmp_path / "ranker.pt"
    ranker.save(path)
    restored = ProgressRanker.load(path)
    original = ranker.predict(state, decisions)
    loaded = restored.predict(state, decisions)
    assert [item.score for item in loaded] == pytest.approx([item.score for item in original])


def test_smoke_experiment_writes_progress_artifacts(tmp_path):
    output = tmp_path / "rest-smoke"
    result = run_experiment(ExperimentConfig.smoke(), output)
    assert result["objective"] == "downstream_player_progress"
    assert result["evidence_level"] == "surrogate_pipeline_only"
    assert (output / "branch_records.jsonl").exists()
    assert (output / "plots" / "downstream_progress.png").exists()
    assert all(row["legal_rate"] == 1 for row in result["summary"])
