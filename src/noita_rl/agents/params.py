from dataclasses import asdict, dataclass, fields
from typing import Any, Self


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
    experts: int = 0
    expert_width: int = 128
    expert_hold: int = 1
    switch_cost: float = 0.0
    balance: float = 0.0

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
