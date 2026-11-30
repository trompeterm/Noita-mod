"""Reproducible long-horizon rest-room optimizer experiment."""

from __future__ import annotations

import json
import platform
import random
import time
from collections import defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import torch

from noita_rl.rest.baselines import DownstreamOracle, NoEditBaseline, ProgressHeuristic
from noita_rl.rest.candidates import CandidateGenerator
from noita_rl.rest.data import BranchDataset, BranchRecord, collect_branches
from noita_rl.rest.domain import RestDecision, RestState, decision_cost
from noita_rl.rest.evaluation import (
    ProgressBenchmark,
    SurrogateProgressionEvaluator,
    stable_state_seed,
)
from noita_rl.rest.model import ProgressRanker, parameter_count
from noita_rl.rest.tasks import state_suite


@dataclass(frozen=True, slots=True)
class ExperimentConfig:
    seeds: int = 3
    train_states_per_family: int = 4
    test_states_per_family: int = 8
    ood_states_per_family: int = 4
    max_candidates: int = 24
    train_branches_per_decision: int = 3
    evaluation_branches: int = 8
    ranker_epochs: int = 60
    bootstrap_samples: int = 1_000

    @classmethod
    def smoke(cls) -> ExperimentConfig:
        return cls(
            seeds=1,
            train_states_per_family=1,
            test_states_per_family=1,
            ood_states_per_family=1,
            max_candidates=8,
            train_branches_per_decision=2,
            evaluation_branches=3,
            ranker_epochs=4,
            bootstrap_samples=100,
        )


class LearnedRankerOptimizer:
    name = "progress_ranker"

    def __init__(self, ranker: ProgressRanker) -> None:
        self.ranker = ranker
        self.last_prediction = None

    def choose(self, state: RestState, candidates: tuple[RestDecision, ...]) -> RestDecision:
        decision, prediction = self.ranker.choose(state, candidates)
        self.last_prediction = prediction
        return decision


def run_experiment(config: ExperimentConfig, output: Path) -> dict:
    output.mkdir(parents=True, exist_ok=True)
    started = time.time()
    evaluator = SurrogateProgressionEvaluator(horizon=3)
    generator = CandidateGenerator(max_candidates=config.max_candidates)
    rows: list[dict] = []
    learning_rows: list[dict] = []
    all_records: list[BranchRecord] = []
    accounting: list[dict] = []

    for seed in range(config.seeds):
        _set_seed(seed)
        train_states = state_suite("train", config.train_states_per_family, seed_offset=seed * 10_000)
        test_states = state_suite("test", config.test_states_per_family, seed_offset=seed * 10_000)
        ood_states = state_suite("ood", config.ood_states_per_family, seed_offset=seed * 10_000)
        records: list[BranchRecord] = []
        for state in train_states:
            candidates = generator.generate(state)
            records.extend(collect_branches(
                state,
                candidates,
                evaluator,
                tuple(
                    (stable_state_seed(state.id) + seed * 1_000_000 + 7_919 * index)
                    % 2_147_483_647
                    for index in range(config.train_branches_per_decision)
                ),
                "surrogate_progression_v1",
            ))
        all_records.extend(records)
        ranker = ProgressRanker(seed=seed)
        train_started = time.perf_counter()
        losses = ranker.fit(records, epochs=config.ranker_epochs)
        train_seconds = time.perf_counter() - train_started
        ranker.save(output / "models" / f"progress_ranker_seed_{seed}.pt")
        per_model = len(losses) // len(ranker.models)
        learning_rows.extend(
            {
                "seed": seed,
                "ensemble_member": member,
                "epoch": epoch,
                "loss": losses[member * per_model + epoch],
            }
            for member in range(len(ranker.models))
            for epoch in range(per_model)
        )
        accounting.append({
            "seed": seed,
            "training_branch_records": len(records),
            "unique_rest_states": len(train_states),
            "train_seconds": train_seconds,
        })
        optimizers = [
            LearnedRankerOptimizer(ranker),
            ProgressHeuristic(),
            NoEditBaseline(),
        ]
        for split, states in (("test", test_states), ("ood", ood_states)):
            for state in states:
                candidates = generator.generate(state)
                for optimizer in optimizers:
                    rows.append(_evaluate_optimizer(
                        optimizer,
                        state,
                        candidates,
                        split,
                        seed,
                        evaluator,
                        config.evaluation_branches,
                    ))
                # This reference explicitly pays for every candidate branch and is not a
                # deployable zero-call policy.
                oracle_planning = ProgressBenchmark(evaluator, rollout_seeds=2)
                oracle = DownstreamOracle()
                decision = oracle.choose(state, candidates, oracle_planning)
                rows.append(_evaluate_decision(
                    oracle.name,
                    state,
                    decision,
                    split,
                    seed,
                    evaluator,
                    config.evaluation_branches,
                    planning_calls=oracle_planning.evaluator_calls,
                ))

    _add_paired_uplift(rows)
    summary = summarize(rows, config.bootstrap_samples)
    result = {
        "objective": "downstream_player_progress",
        "evidence_level": "surrogate_pipeline_only",
        "config": asdict(config),
        "runtime": {
            "seconds": time.time() - started,
            "python": platform.python_version(),
            "torch": torch.__version__,
            "numpy": np.__version__,
            "platform": platform.platform(),
            "ranker_parameters": parameter_count(),
        },
        "accounting": accounting,
        "summary": summary,
    }
    (output / "manifest.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    _write_jsonl(output / "outcomes.jsonl", rows)
    _write_jsonl(output / "training.jsonl", learning_rows)
    BranchDataset(tuple(all_records)).write_jsonl(output / "branch_records.jsonl")
    (output / "report.md").write_text(render_report(result), encoding="utf-8")
    from noita_rl.rest.plots import generate_plots

    generate_plots(output)
    return result


def _evaluate_optimizer(
    optimizer,
    state: RestState,
    candidates: tuple[RestDecision, ...],
    split: str,
    seed: int,
    evaluator,
    branches: int,
) -> dict:
    started = time.perf_counter()
    decision = optimizer.choose(state, candidates)
    latency_ms = (time.perf_counter() - started) * 1_000
    prediction = getattr(optimizer, "last_prediction", None)
    return _evaluate_decision(
        optimizer.name,
        state,
        decision,
        split,
        seed,
        evaluator,
        branches,
        latency_ms=latency_ms,
        prediction=prediction,
    )


def _evaluate_decision(
    model: str,
    state: RestState,
    decision: RestDecision,
    split: str,
    seed: int,
    evaluator,
    branches: int,
    planning_calls: int = 0,
    latency_ms: float = 0.0,
    prediction=None,
) -> dict:
    benchmark = ProgressBenchmark(evaluator, rollout_seeds=branches)
    outcome = benchmark.evaluate(state, decision)
    return {
        "seed": seed,
        "model": model,
        "split": split,
        "state_id": state.id,
        "family": state.family,
        "biome_index": state.biome_index,
        "decision_key": repr(decision.key),
        "perk_choice": decision.perk_choice,
        "reroll_perks": decision.reroll_perks,
        "purchases": list(decision.purchases),
        "purchase_cost": decision_cost(state, decision),
        "wand_count": len(decision.final_wands),
        "equipped_spell_count": sum(len(wand.spells) for wand in decision.final_wands),
        "legal": outcome.legal,
        "long_term_return": outcome.long_term_return,
        "reached_next_rest_rate": outcome.reached_next_rest_rate,
        "mean_rest_rooms": outcome.mean_rest_rooms,
        "lower_tail_rooms": outcome.lower_tail_rooms,
        "win_rate": outcome.win_rate,
        "death_rate": outcome.death_rate,
        "mean_hp_fraction": outcome.mean_hp_fraction,
        "mean_gold_delta": outcome.mean_gold_delta,
        "latency_ms": latency_ms,
        "planning_branch_calls": planning_calls,
        "evaluation_branch_calls": benchmark.evaluator_calls,
        "predicted_next_rest": None if prediction is None else prediction.next_rest_probability,
        "predicted_rest_rooms": None if prediction is None else prediction.expected_rest_rooms,
        "predicted_death": None if prediction is None else prediction.death_probability,
        "prediction_uncertainty": None if prediction is None else prediction.uncertainty,
    }


def _add_paired_uplift(rows: list[dict]) -> None:
    baseline = {
        (row["seed"], row["split"], row["state_id"]): row
        for row in rows
        if row["model"] == "no_edit"
    }
    for row in rows:
        reference = baseline[(row["seed"], row["split"], row["state_id"])]
        row["return_uplift_vs_no_edit"] = row["long_term_return"] - reference["long_term_return"]
        row["next_rest_uplift_vs_no_edit"] = (
            row["reached_next_rest_rate"] - reference["reached_next_rest_rate"]
        )


def summarize(rows: list[dict], bootstrap_samples: int) -> list[dict]:
    grouped: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for row in rows:
        grouped[(row["model"], row["split"])].append(row)
    rng = np.random.default_rng(20261201)
    summary = []
    for (model, split), group in sorted(grouped.items()):
        entry = {
            "model": model,
            "split": split,
            "training_seeds": len({row["seed"] for row in group}),
            "states": len(group),
        }
        for field in (
            "long_term_return",
            "reached_next_rest_rate",
            "mean_rest_rooms",
            "lower_tail_rooms",
            "win_rate",
            "death_rate",
            "mean_hp_fraction",
            "mean_gold_delta",
            "return_uplift_vs_no_edit",
            "next_rest_uplift_vs_no_edit",
        ):
            values = np.asarray([row[field] for row in group], dtype=float)
            entry[f"{field}_mean"] = float(values.mean())
            entry[f"{field}_ci95"] = _hierarchical_ci(group, field, bootstrap_samples, rng)
        entry["latency_ms_median"] = float(np.median([row["latency_ms"] for row in group]))
        entry["purchase_cost_mean"] = float(np.mean([row["purchase_cost"] for row in group]))
        entry["planning_branch_calls_mean"] = float(np.mean([row["planning_branch_calls"] for row in group]))
        entry["legal_rate"] = float(np.mean([row["legal"] for row in group]))
        predicted = [row for row in group if row["predicted_next_rest"] is not None]
        if predicted:
            entry["next_rest_brier"] = float(np.mean([
                (row["predicted_next_rest"] - row["reached_next_rest_rate"]) ** 2
                for row in predicted
            ]))
            entry["rest_rooms_mae"] = float(np.mean([
                abs(row["predicted_rest_rooms"] - row["mean_rest_rooms"])
                for row in predicted
            ]))
        summary.append(entry)
    return summary


def _hierarchical_ci(
    rows: list[dict], field: str, samples: int, rng: np.random.Generator,
) -> list[float]:
    by_seed: dict[int, list[dict]] = defaultdict(list)
    for row in rows:
        by_seed[row["seed"]].append(row)
    seeds = list(by_seed)
    estimates = []
    for _ in range(samples):
        sampled_seeds = rng.choice(seeds, len(seeds), replace=True)
        values = []
        for seed in sampled_seeds:
            seed_rows = by_seed[int(seed)]
            indices = rng.integers(0, len(seed_rows), len(seed_rows))
            values.extend(float(seed_rows[index][field]) for index in indices)
        estimates.append(float(np.mean(values)))
    return [float(np.quantile(estimates, 0.025)), float(np.quantile(estimates, 0.975))]


def render_report(result: dict) -> str:
    lines = [
        "# Rest-room optimizer comparison",
        "",
        "> **Evidence boundary:** this run validates the downstream-progress pipeline with the",
        "> labelled surrogate evaluator. It is not evidence of Noita progression performance.",
        "",
        "The optimizer chooses purchases, complete multi-wand inventory edits, and a perk or",
        "reroll action. The objective is future player-agent progress; local DPS and TTK are not",
        "inputs, rewards, or reported outcomes.",
        "",
        "| Optimizer | Split | Return [95% CI] | Paired uplift | Next rest [95% CI] | Mean future rests | Death | HP retained | Planning branches |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in result["summary"]:
        return_ci = row["long_term_return_ci95"]
        next_ci = row["reached_next_rest_rate_ci95"]
        lines.append(
            f"| {row['model']} | {row['split']} | {row['long_term_return_mean']:.3f} "
            f"[{return_ci[0]:.3f}, {return_ci[1]:.3f}] | "
            f"{row['return_uplift_vs_no_edit_mean']:+.3f} | "
            f"{row['reached_next_rest_rate_mean']:.1%} [{next_ci[0]:.1%}, {next_ci[1]:.1%}] | "
            f"{row['mean_rest_rooms_mean']:.2f} | {row['death_rate_mean']:.1%} | "
            f"{row['mean_hp_fraction_mean']:.1%} | {row['planning_branch_calls_mean']:.1f} |"
        )
    lines.extend((
        "",
        "## Visualizations",
        "",
        "See [`plots/README.md`](plots/README.md) for progress, risk, calibration, family,",
        "resource, and training diagnostics.",
        "",
    ))
    return "\n".join(lines)


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    path.write_text(
        "".join(json.dumps(row, separators=(",", ":")) + "\n" for row in rows),
        encoding="utf-8",
    )


def _set_seed(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
