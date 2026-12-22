from dataclasses import asdict, dataclass, fields
from typing import Any, Self


@dataclass
class ReinforceParams:
    learning_rate: float = 1e-3
    gamma: float = 0.99
    hidden: int = 64
    episodes_per_update: int = 4
    entropy_coef: float = 0.01
    value_coef: float = 0.5

    @classmethod
    def from_mapping(cls, data: dict[str, Any] | None) -> Self:
        if not data:
            return cls()
        known = {f.name for f in fields(cls)}
        unknown = sorted(set(data) - known)
        if unknown:
            msg = f"Unknown reinforce parameter(s) {unknown}. Valid: {', '.join(sorted(known))}"
            raise ValueError(msg)
        return cls(**{k: data[k] for k in known if k in data})

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class PpoParams:
    learning_rate: float = 3e-4
    gamma: float = 0.995
    hidden: int = 128
    episodes_per_update: int = 4
    entropy_coef: float = 0.01
    value_coef: float = 0.5
    gae_lambda: float = 0.95
    clip: float = 0.2
    epochs: int = 4

    @classmethod
    def from_mapping(cls, data: dict[str, Any] | None) -> Self:
        if not data:
            return cls()
        known = {f.name for f in fields(cls)}
        unknown = sorted(set(data) - known)
        if unknown:
            msg = f"Unknown ppo parameter(s) {unknown}. Valid: {', '.join(sorted(known))}"
            raise ValueError(msg)
        return cls(**{k: data[k] for k in known if k in data})

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
