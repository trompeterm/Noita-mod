from __future__ import annotations

import json
from dataclasses import asdict

import pytest

pytest.importorskip("torch")

from noita_rl.rest.candidates import CandidateGenerator
from noita_rl.rest.cli import main
from noita_rl.rest.data import decision_document, state_document
from noita_rl.rest.domain import ProgressOutcome
from noita_rl.rest.tasks import sample_state


def test_real_branch_cli_workflow(tmp_path):
    state = sample_state("early", 23)
    decision = CandidateGenerator(max_candidates=1).generate(state)[0]
    state_path = tmp_path / "state.json"
    decision_path = tmp_path / "decision.json"
    outcome_path = tmp_path / "outcome.json"
    candidates_path = tmp_path / "candidates.json"
    dataset_path = tmp_path / "branches.jsonl"
    model_path = tmp_path / "ranker.pt"
    chosen_path = tmp_path / "chosen.json"
    state_path.write_text(json.dumps(state_document(state)), encoding="utf-8")
    decision_path.write_text(json.dumps(decision_document(decision)), encoding="utf-8")
    outcome_path.write_text(json.dumps(asdict(
        ProgressOutcome(True, 1, False, False, 0.6, 100, 90, "next_rest")
    )), encoding="utf-8")

    assert main([
        "candidates", "--state", str(state_path), "--output", str(candidates_path),
        "--max-candidates", "4",
    ]) == 0
    assert main([
        "record", "--state", str(state_path), "--decision", str(decision_path),
        "--outcome", str(outcome_path), "--rollout-seed", "31",
        "--evaluator", "player_checkpoint_fixture", "--dataset", str(dataset_path),
    ]) == 0
    assert main([
        "train", "--dataset", str(dataset_path), "--model", str(model_path),
        "--epochs", "2",
    ]) == 0
    assert main([
        "choose", "--state", str(state_path), "--model", str(model_path),
        "--output", str(chosen_path), "--max-candidates", "4",
    ]) == 0
    chosen = json.loads(chosen_path.read_text(encoding="utf-8"))
    assert chosen["state_id"] == state.id
    assert chosen["candidates_considered"] == 4
    assert chosen["decision"]["schema_version"] == 1
