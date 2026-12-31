from dataclasses import asdict, dataclass, fields
from enum import StrEnum
from typing import Any, Self


class MaterialView(StrEnum):
    SHAPE = "shape"
    HAZARDS = "hazards"
    DIGGING = "digging"


@dataclass
class PpoParams:
    learning_rate: float = 3e-4
    gamma: float = 0.995
    hidden: int = 128
    entropy_coef: float = 0.01
    value_coef: float = 0.5
    gae_lambda: float = 0.95
    clip: float = 0.2
    epochs: int = 4
    num_steps: int = 128
    minibatch_size: int = 256
    max_grad_norm: float = 0.5
    skill_critic: bool = False
    target_kl: float = 0.015
    count_coef: float = 0.0
    memory: bool = False
    foresight: float = 0.0
    attention: bool = False
    materials: MaterialView = MaterialView.SHAPE
    facts: bool = False

    def __post_init__(self) -> None:
        self.materials = MaterialView(self.materials)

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
