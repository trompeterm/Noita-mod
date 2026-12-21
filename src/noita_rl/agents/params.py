from __future__ import annotations

from dataclasses import asdict, dataclass, fields
from typing import Any


@dataclass
class ReinforceParams:
    learning_rate: float = 1e-3
    gamma: float = 0.99
    hidden: int = 64
    episodes_per_update: int = 4
    entropy_coef: float = 0.01
    value_coef: float = 0.5

    @classmethod
    def from_mapping(cls, data: dict[str, Any] | None) -> ReinforceParams:
        if not data:
            return cls()
        known = {f.name for f in fields(cls)}
        unknown = sorted(set(data) - known)
        if unknown:
            raise ValueError(
                f"Unknown reinforce parameter(s) {unknown}. Valid: {', '.join(sorted(known))}"
            )
        return cls(**{k: data[k] for k in known if k in data})

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
