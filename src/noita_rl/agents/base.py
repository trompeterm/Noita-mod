import json
from abc import ABC, abstractmethod
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar

import numpy as np

if TYPE_CHECKING:
    from collections.abc import Sequence

    import gymnasium as gym

CHECKPOINT_FORMAT = 1
AGENT_FILE = "agent.json"


@dataclass(slots=True)
class Transition:
    obs: "np.ndarray"
    action: "np.ndarray | int"
    reward: float
    next_obs: "np.ndarray"
    terminated: bool
    truncated: bool
    info: dict[str, Any] = field(default_factory=dict)
    env_id: int = 0

    @property
    def done(self) -> bool:
        return self.terminated or self.truncated


class Agent(ABC):
    name: ClassVar[str] = ""
    Params: ClassVar[type | None] = None

    def __init__(
        self,
        observation_space: "gym.Space",
        action_space: "gym.Space",
        config: dict[str, Any] | None = None,
        seed: int = 0,
    ) -> None:
        self.observation_space = observation_space
        self.action_space = action_space
        self.config = self.resolve_config(config)
        self.seed = seed
        self.steps_done = 0
        self.start_step = 0
        self.horizon = 0
        self.num_envs = 1

    @classmethod
    def resolve_config(cls, config: dict[str, Any] | None) -> dict[str, Any]:
        if cls.Params is not None:
            known = {f.name for f in fields(cls.Params)}
            unknown = sorted(set(config or {}) - known)
            if unknown:
                valid = ", ".join(sorted(known)) or "none"
                msg = f"Unknown {cls.name or cls.__name__} parameter(s) {unknown}. Valid: {valid}"
                raise ValueError(msg)
            return cls.Params.from_mapping(config).to_dict()
        if config:
            msg = f"{cls.name or cls.__name__} accepts no parameters"
            raise ValueError(msg)
        return {}

    @abstractmethod
    def act(self, obs: "np.ndarray", *, explore: bool = True) -> "np.ndarray | int": ...

    def act_batch(self, observations: "np.ndarray", _env_ids: "Sequence[int]") -> "np.ndarray":
        return np.stack([self.act(obs) for obs in observations])

    def start_episode(self) -> None:
        pass

    def observe(self, transition: Transition) -> None:
        pass

    def ready_to_update(self) -> bool:
        return False

    def update(self) -> dict[str, float]:
        return {}

    def save(self, directory: Path) -> Path:
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        meta = {
            "format": CHECKPOINT_FORMAT,
            "agent": self.name,
            "config": self.config,
            "seed": self.seed,
            "steps_done": self.steps_done,
        }
        self.save_weights(directory)
        (directory / AGENT_FILE).write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
        return directory

    def save_weights(self, directory: Path) -> None:
        pass

    def load_weights(self, directory: Path) -> None:
        pass
