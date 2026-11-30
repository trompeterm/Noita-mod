"""Deployable rest-room optimizer composed of candidate generation and ranking."""

from __future__ import annotations

from dataclasses import dataclass

from noita_rl.rest.candidates import CandidateGenerator
from noita_rl.rest.domain import RestDecision, RestState
from noita_rl.rest.model import ProgressPrediction, ProgressRanker


@dataclass(frozen=True, slots=True)
class OptimizerResult:
    decision: RestDecision
    prediction: ProgressPrediction
    candidates_considered: int


class RestRoomOptimizer:
    def __init__(self, ranker: ProgressRanker, generator: CandidateGenerator | None = None) -> None:
        self.ranker = ranker
        self.generator = generator or CandidateGenerator()

    def choose(self, state: RestState) -> OptimizerResult:
        candidates = self.generator.generate(state)
        decision, prediction = self.ranker.choose(state, candidates)
        return OptimizerResult(decision, prediction, len(candidates))
