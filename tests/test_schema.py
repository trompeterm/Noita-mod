from dataclasses import asdict
from pathlib import Path

from noita_rl.rest.candidates import CandidateGenerator
from noita_rl.rest.data import decision_document, state_document
from noita_rl.rest.domain import ProgressOutcome
from noita_rl.rest.tasks import sample_state
from noita_rl.schema import load_and_validate_json, validate_document


def test_example_scenarios_validate():
    root = Path(__file__).resolve().parents[1]
    for name in ("movement_basics", "combat_arena"):
        load_and_validate_json(root / "examples" / "scenarios" / f"{name}.json", "scenario")


def test_curriculum_validates():
    root = Path(__file__).resolve().parents[1]
    load_and_validate_json(root / "examples" / "curricula" / "starter.json", "curriculum")


def test_invalid_scenario_reports_path():
    errors = validate_document("scenario", {"schema_version": 1})
    assert any("<root>" in error for error in errors)


def test_rest_room_state_and_decision_schemas():
    state = sample_state("early", 19)
    decision = CandidateGenerator(max_candidates=1).generate(state)[0]
    assert validate_document("rest_state", state_document(state)) == []
    assert validate_document("rest_decision", decision_document(decision)) == []
    outcome = ProgressOutcome(True, 1, False, False, 0.5, 100, 90, "next_rest")
    assert validate_document("progress_outcome", asdict(outcome)) == []
