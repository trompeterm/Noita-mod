"""Serializable checkpoint-branch records used to train the return ranker."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

from noita_rl.rest.domain import (
    OfferKind,
    PlayerPolicyProfile,
    ProgressOutcome,
    RestDecision,
    RestState,
    ShopOffer,
    WandChassis,
    WandLoadout,
)


@dataclass(frozen=True, slots=True)
class BranchRecord:
    state: RestState
    decision: RestDecision
    rollout_seed: int
    outcome: ProgressOutcome
    evaluator: str

    def to_dict(self) -> dict:
        return {
            "state": state_document(self.state),
            "decision": decision_document(self.decision),
            "rollout_seed": self.rollout_seed,
            "outcome": asdict(self.outcome),
            "evaluator": self.evaluator,
        }

    @classmethod
    def from_dict(cls, document: dict) -> BranchRecord:
        return cls(
            state=state_from_document(document["state"]),
            decision=decision_from_document(document["decision"]),
            rollout_seed=int(document["rollout_seed"]),
            outcome=ProgressOutcome(**document["outcome"]),
            evaluator=str(document["evaluator"]),
        )


class BranchDataset:
    def __init__(self, records: tuple[BranchRecord, ...] = ()) -> None:
        self.records = list(records)

    def extend(self, records: list[BranchRecord]) -> None:
        self.records.extend(records)

    def write_jsonl(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            "".join(json.dumps(record.to_dict(), separators=(",", ":")) + "\n" for record in self.records),
            encoding="utf-8",
        )

    @classmethod
    def read_jsonl(cls, path: Path) -> BranchDataset:
        return cls(tuple(
            BranchRecord.from_dict(json.loads(line))
            for line in path.read_text(encoding="utf-8").splitlines()
            if line
        ))


def state_document(state: RestState) -> dict:
    document = asdict(state)
    document.pop("max_wands")
    document.pop("max_loose_spells")
    document["schema_version"] = 1
    return json.loads(json.dumps(document))


def decision_document(decision: RestDecision) -> dict:
    return json.loads(json.dumps({"schema_version": 1, **asdict(decision)}))


def state_from_document(document: dict) -> RestState:
    payload = {key: value for key, value in document.items() if key != "schema_version"}
    return RestState(
        id=payload["id"],
        family=payload["family"],
        checkpoint_id=payload["checkpoint_id"],
        biome_index=int(payload["biome_index"]),
        hp=float(payload["hp"]),
        max_hp=float(payload["max_hp"]),
        gold=int(payload["gold"]),
        wands=tuple(_wand_from_document(wand) for wand in payload["wands"]),
        loose_spells=tuple(payload["loose_spells"]),
        perks=tuple(payload["perks"]),
        offered_perks=tuple(payload["offered_perks"]),
        reroll_cost=int(payload["reroll_cost"]),
        shop=tuple(_offer_from_document(offer) for offer in payload["shop"]),
        player=PlayerPolicyProfile(**payload["player"]),
    )


def decision_from_document(document: dict) -> RestDecision:
    return RestDecision(
        final_wands=tuple(_wand_from_document(wand) for wand in document["final_wands"]),
        loose_spells=tuple(document["loose_spells"]),
        purchases=tuple(document["purchases"]),
        perk_choice=document["perk_choice"],
        reroll_perks=bool(document["reroll_perks"]),
    )


def _wand_from_document(document: dict) -> WandLoadout:
    return WandLoadout(
        WandChassis(**document["chassis"]),
        tuple(document["spells"]),
    )


def _offer_from_document(document: dict) -> ShopOffer:
    return ShopOffer(
        id=document["id"],
        price=int(document["price"]),
        kind=OfferKind(document["kind"]),
        spell=document.get("spell"),
        wand=None if document.get("wand") is None else _wand_from_document(document["wand"]),
    )


def collect_branches(
    state: RestState,
    decisions: tuple[RestDecision, ...],
    evaluator,
    rollout_seeds: tuple[int, ...],
    evaluator_name: str,
) -> list[BranchRecord]:
    records = []
    for decision in decisions:
        for seed in rollout_seeds:
            records.append(BranchRecord(
                state=state,
                decision=decision,
                rollout_seed=seed,
                outcome=evaluator.evaluate_branch(state, decision, seed),
                evaluator=evaluator_name,
            ))
    return records
