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


@dataclass
class DreamerParams:
    learning_rate: float = 1e-4
    actor_lr: float = 3e-5
    critic_lr: float = 3e-5
    gamma: float = 0.997
    hidden: int = 256
    deter: int = 256
    stoch: int = 32
    classes: int = 32
    horizon: int = 15
    batch_size: int = 16
    batch_length: int = 32
    replay_size: int = 100_000
    train_every: int = 16
    train_steps: int = 1
    prefill: int = 1024
    gae_lambda: float = 0.95
    entropy: float = 3e-4
    unimix: float = 0.01
    free_nats: float = 1.0
    kl_dyn: float = 0.5
    kl_rep: float = 0.1
    max_grad_norm: float = 1000.0
    agc: float = 0.3
    slow_critic: float = 0.02
    bins: int = 255

    @classmethod
    def from_mapping(cls, data: dict[str, Any] | None) -> Self:
        if not data:
            return cls()
        known = {f.name for f in fields(cls)}
        unknown = sorted(set(data) - known)
        if unknown:
            msg = f"Unknown dreamer parameter(s) {unknown}. Valid: {', '.join(sorted(known))}"
            raise ValueError(msg)
        return cls(**{k: data[k] for k in known if k in data})

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
