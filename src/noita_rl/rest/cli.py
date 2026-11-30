"""Command-line workflow for real rest-room branch data and decisions."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from noita_rl.rest.candidates import CandidateGenerator
from noita_rl.rest.data import (
    BranchDataset,
    BranchRecord,
    decision_document,
    decision_from_document,
    state_from_document,
)
from noita_rl.rest.domain import ProgressOutcome, validate_decision
from noita_rl.rest.model import ProgressRanker
from noita_rl.rest.service import RestRoomOptimizer
from noita_rl.schema import load_and_validate_json, validate_document


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="noita-rest")
    subparsers = parser.add_subparsers(dest="command", required=True)

    candidates = subparsers.add_parser("candidates", help="generate legal complete plans")
    candidates.add_argument("--state", type=Path, required=True)
    candidates.add_argument("--output", type=Path, required=True)
    candidates.add_argument("--max-candidates", type=int, default=64)

    record = subparsers.add_parser("record", help="add one completed player-agent branch")
    record.add_argument("--state", type=Path, required=True)
    record.add_argument("--decision", type=Path, required=True)
    record.add_argument("--outcome", type=Path, required=True)
    record.add_argument("--rollout-seed", type=int, required=True)
    record.add_argument("--evaluator", required=True, help="player-policy/checkpoint runner identity")
    record.add_argument("--dataset", type=Path, required=True)

    train = subparsers.add_parser("train", help="train the downstream progress ranker")
    train.add_argument("--dataset", type=Path, required=True)
    train.add_argument("--model", type=Path, required=True)
    train.add_argument("--epochs", type=int, default=60)
    train.add_argument("--seed", type=int, default=0)
    train.add_argument("--allow-surrogate", action="store_true")

    choose = subparsers.add_parser("choose", help="choose a rest-room plan")
    choose.add_argument("--state", type=Path, required=True)
    choose.add_argument("--model", type=Path, required=True)
    choose.add_argument("--output", type=Path, required=True)
    choose.add_argument("--max-candidates", type=int, default=64)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "candidates":
        state = _load_state(args.state)
        decisions = CandidateGenerator(args.max_candidates).generate(state)
        _write_json(args.output, {
            "schema_version": 1,
            "state_id": state.id,
            "candidates": [decision_document(decision) for decision in decisions],
        })
        print(json.dumps({"candidates": len(decisions), "output": str(args.output)}))
        return 0
    if args.command == "record":
        state = _load_state(args.state)
        decision = _load_decision(args.decision)
        errors = validate_decision(state, decision)
        if errors:
            raise ValueError("illegal rest decision: " + "; ".join(errors))
        outcome_document = load_and_validate_json(args.outcome, "progress_outcome")
        outcome = ProgressOutcome(**outcome_document)
        dataset = BranchDataset.read_jsonl(args.dataset) if args.dataset.exists() else BranchDataset()
        dataset.records.append(BranchRecord(
            state,
            decision,
            args.rollout_seed,
            outcome,
            args.evaluator,
        ))
        dataset.write_jsonl(args.dataset)
        print(json.dumps({"records": len(dataset.records), "dataset": str(args.dataset)}))
        return 0
    if args.command == "train":
        dataset = BranchDataset.read_jsonl(args.dataset)
        evaluators = {record.evaluator for record in dataset.records}
        if not args.allow_surrogate and any("surrogate" in evaluator for evaluator in evaluators):
            raise ValueError("surrogate records require --allow-surrogate and are not gameplay evidence")
        ranker = ProgressRanker(seed=args.seed)
        losses = ranker.fit(dataset.records, epochs=args.epochs)
        ranker.save(args.model)
        print(json.dumps({
            "records": len(dataset.records),
            "evaluators": sorted(evaluators),
            "final_loss": losses[-1],
            "model": str(args.model),
        }))
        return 0
    if args.command == "choose":
        state = _load_state(args.state)
        optimizer = RestRoomOptimizer(
            ProgressRanker.load(args.model),
            CandidateGenerator(args.max_candidates),
        )
        result = optimizer.choose(state)
        _write_json(args.output, {
            "schema_version": 1,
            "state_id": state.id,
            "candidates_considered": result.candidates_considered,
            "decision": decision_document(result.decision),
            "prediction": asdict(result.prediction),
        })
        print(json.dumps({"output": str(args.output), "candidates": result.candidates_considered}))
        return 0
    raise AssertionError("unreachable command")


def _load_state(path: Path):
    return state_from_document(load_and_validate_json(path, "rest_state"))


def _load_decision(path: Path):
    document = json.loads(path.read_text(encoding="utf-8"))
    decision = document.get("decision", document)
    errors = validate_document("rest_decision", decision)
    if errors:
        raise ValueError(f"Validation failed for {path}:\n" + "\n".join(errors))
    return decision_from_document(decision)


def _write_json(path: Path, document: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
