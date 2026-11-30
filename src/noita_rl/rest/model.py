"""Uncertainty-aware ranker for complete rest-room decisions."""

from __future__ import annotations

import random
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import torch
from torch import nn

from noita_rl.rest.data import BranchRecord
from noita_rl.rest.domain import RestDecision, RestState, decision_cost
from noita_rl.rest.features import DECISION_FEATURES, STATE_FEATURES, pair_vector

INPUT_FEATURES = STATE_FEATURES + DECISION_FEATURES


class ProgressNetwork(nn.Module):
    """Predict next-rest, depth, death, retained health, and win outcomes."""

    def __init__(self, hidden: int = 96) -> None:
        super().__init__()
        self.body = nn.Sequential(
            nn.Linear(INPUT_FEATURES, hidden),
            nn.LayerNorm(hidden),
            nn.SiLU(),
            nn.Linear(hidden, hidden),
            nn.SiLU(),
        )
        self.head = nn.Linear(hidden, 5)

    def forward(self, features: torch.Tensor) -> torch.Tensor:
        return self.head(self.body(features))


@dataclass(frozen=True, slots=True)
class ProgressPrediction:
    next_rest_probability: float
    expected_rest_rooms: float
    death_probability: float
    expected_hp_fraction: float
    win_probability: float
    uncertainty: float
    score: float


class ProgressRanker:
    """Bootstrap ensemble trained only on downstream player-agent branch results."""

    def __init__(
        self,
        seed: int = 0,
        ensemble_size: int = 3,
        hidden: int = 96,
        uncertainty_penalty: float = 0.25,
    ) -> None:
        if ensemble_size < 1:
            raise ValueError("ensemble_size must be positive")
        self.seed = seed
        self.hidden = hidden
        self.ensemble_size = ensemble_size
        self.rng = random.Random(seed)
        self.uncertainty_penalty = uncertainty_penalty
        self.models = []
        self.optimizers = []
        for offset in range(ensemble_size):
            torch.manual_seed(seed + offset)
            model = ProgressNetwork(hidden)
            self.models.append(model)
            self.optimizers.append(torch.optim.AdamW(model.parameters(), lr=8e-4, weight_decay=1e-4))
        self.fitted = False

    def save(self, path: Path) -> None:
        if not self.fitted:
            raise RuntimeError("cannot save an unfitted progress ranker")
        path.parent.mkdir(parents=True, exist_ok=True)
        torch.save({
            "format_version": 1,
            "seed": self.seed,
            "ensemble_size": self.ensemble_size,
            "hidden": self.hidden,
            "uncertainty_penalty": self.uncertainty_penalty,
            "state_dicts": [model.state_dict() for model in self.models],
        }, path)

    @classmethod
    def load(cls, path: Path) -> ProgressRanker:
        payload = torch.load(path, map_location="cpu", weights_only=True)
        if payload.get("format_version") != 1:
            raise ValueError("unsupported progress-ranker model format")
        ranker = cls(
            seed=int(payload["seed"]),
            ensemble_size=int(payload["ensemble_size"]),
            hidden=int(payload["hidden"]),
            uncertainty_penalty=float(payload["uncertainty_penalty"]),
        )
        if len(payload["state_dicts"]) != len(ranker.models):
            raise ValueError("progress-ranker ensemble is incomplete")
        for model, state_dict in zip(ranker.models, payload["state_dicts"], strict=True):
            model.load_state_dict(state_dict)
        ranker.fitted = True
        return ranker

    def fit(
        self,
        records: Sequence[BranchRecord],
        epochs: int = 60,
        batch_size: int = 128,
    ) -> list[float]:
        examples = _aggregate_records(records)
        if not examples:
            raise ValueError("cannot train the progress ranker without branch records")
        x = torch.tensor(np.stack([example[0] for example in examples]), dtype=torch.float32)
        y = torch.tensor(np.stack([example[1] for example in examples]), dtype=torch.float32)
        losses: list[float] = []
        for model_index, (model, optimizer) in enumerate(zip(self.models, self.optimizers, strict=True)):
            bootstrap_rng = np.random.default_rng(self.seed + 101 * model_index)
            indices = bootstrap_rng.integers(0, len(examples), len(examples))
            model.train()
            for _ in range(epochs):
                bootstrap_rng.shuffle(indices)
                epoch_losses = []
                for start in range(0, len(indices), batch_size):
                    selection = indices[start : start + batch_size]
                    prediction = model(x[selection])
                    loss = _prediction_loss(prediction, y[selection])
                    optimizer.zero_grad()
                    loss.backward()
                    nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                    optimizer.step()
                    epoch_losses.append(float(loss.item()))
                losses.append(float(np.mean(epoch_losses)))
        self.fitted = True
        return losses

    def predict(
        self, state: RestState, decisions: Sequence[RestDecision],
    ) -> list[ProgressPrediction]:
        if not self.fitted:
            raise RuntimeError("progress ranker has not been fitted")
        features = torch.tensor(
            np.stack([pair_vector(state, decision) for decision in decisions]),
            dtype=torch.float32,
        )
        member_predictions = []
        with torch.no_grad():
            for model in self.models:
                model.eval()
                raw = model(features)
                member_predictions.append(torch.stack((
                    raw[:, 0].sigmoid(),
                    nn.functional.softplus(raw[:, 1]),
                    raw[:, 2].sigmoid(),
                    raw[:, 3].sigmoid(),
                    raw[:, 4].sigmoid(),
                ), dim=1).numpy())
        matrix = np.stack(member_predictions)
        mean = matrix.mean(axis=0)
        uncertainty = matrix.std(axis=0).mean(axis=1)
        result = []
        for index, decision in enumerate(decisions):
            progress_score = (
                0.42 * mean[index, 0]
                + 0.24 * np.clip(mean[index, 1] / 3, 0, 1)
                + 0.12 * mean[index, 3]
                + 0.12 * mean[index, 4]
                - 0.34 * mean[index, 2]
                - 0.02 * decision_cost(state, decision) / max(state.gold, 1)
                - self.uncertainty_penalty * uncertainty[index]
            )
            result.append(ProgressPrediction(
                next_rest_probability=float(mean[index, 0]),
                expected_rest_rooms=float(mean[index, 1]),
                death_probability=float(mean[index, 2]),
                expected_hp_fraction=float(mean[index, 3]),
                win_probability=float(mean[index, 4]),
                uncertainty=float(uncertainty[index]),
                score=float(progress_score),
            ))
        return result

    def choose(
        self, state: RestState, decisions: Sequence[RestDecision],
    ) -> tuple[RestDecision, ProgressPrediction]:
        if not decisions:
            raise ValueError("candidate generator returned no legal decisions")
        predictions = self.predict(state, decisions)
        index = max(range(len(decisions)), key=lambda item: predictions[item].score)
        return decisions[index], predictions[index]


def _aggregate_records(records: Sequence[BranchRecord]) -> list[tuple[np.ndarray, np.ndarray]]:
    grouped: dict[tuple[str, tuple], list[BranchRecord]] = defaultdict(list)
    for record in records:
        grouped[(record.state.id, record.decision.key)].append(record)
    examples = []
    for group in grouped.values():
        first = group[0]
        outcomes = [record.outcome for record in group]
        target = np.asarray([
            np.mean([outcome.reached_next_rest for outcome in outcomes]),
            np.mean([outcome.rest_rooms_reached for outcome in outcomes]),
            np.mean([outcome.died for outcome in outcomes]),
            np.mean([outcome.hp_fraction for outcome in outcomes]),
            np.mean([outcome.won for outcome in outcomes]),
        ], dtype=np.float32)
        examples.append((pair_vector(first.state, first.decision), target))
    return examples


def _prediction_loss(prediction: torch.Tensor, target: torch.Tensor) -> torch.Tensor:
    next_loss = nn.functional.binary_cross_entropy_with_logits(prediction[:, 0], target[:, 0])
    rooms_loss = nn.functional.huber_loss(nn.functional.softplus(prediction[:, 1]), target[:, 1])
    death_loss = nn.functional.binary_cross_entropy_with_logits(prediction[:, 2], target[:, 2])
    hp_loss = nn.functional.mse_loss(prediction[:, 3].sigmoid(), target[:, 3])
    win_loss = nn.functional.binary_cross_entropy_with_logits(prediction[:, 4], target[:, 4])
    return next_loss + 0.6 * rooms_loss + death_loss + 0.5 * hp_loss + 0.5 * win_loss


def parameter_count(hidden: int = 96, ensemble_size: int = 3) -> int:
    return ensemble_size * sum(parameter.numel() for parameter in ProgressNetwork(hidden).parameters())
