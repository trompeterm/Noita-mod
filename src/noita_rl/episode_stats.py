"""Per-episode HP, damage and gold tracking for terminal info and episodes.csv."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class EpisodeStats:
    hp_start: float = 0.0
    hp_min: float = 0.0
    damage_taken: float = 0.0
    gold: int = 0

    def begin(self, hp: float, gold: int = 0) -> None:
        self.hp_start = float(hp)
        self.hp_min = float(hp)
        self.damage_taken = 0.0
        self.gold = int(gold)

    def observe(self, hp: float, gold: int, previous_hp: float | None = None) -> None:
        hp = float(hp)
        self.hp_min = min(self.hp_min, hp)
        if previous_hp is not None and hp < previous_hp:
            self.damage_taken += previous_hp - hp
        self.gold = int(gold)

    def as_info(self, hp_end: float) -> dict[str, float | int]:
        return {
            "hp_start": round(self.hp_start, 4),
            "hp_end": round(float(hp_end), 4),
            "hp_min": round(self.hp_min, 4),
            "damage_taken": round(self.damage_taken, 4),
            "gold": self.gold,
        }