"""Experiment configs: which agent, which environment, which hyperparameters.

A config is a small TOML file (see configs/). Command-line flags override it, and
`--set key=value` overrides anything, e.g. `--set agent_params.learning_rate=1e-3`.

    agent = "ppo"
    env = "toy"
    steps = 50000
    seed = 0
    checkpoint_every = 5000

    [agent_params]
    learning_rate = 3e-4

    [env_params]
    action_repeat = 4

    [curriculum]          # optional: generated rooms instead of the course (noita_rl.curriculum)
    rule = "fixed"
    difficulty = 0.3
"""

from __future__ import annotations

import tomllib
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any


@dataclass
class ExperimentConfig:
    agent: str = "ppo"
    env: str = "noita"
    steps: int = 50_000
    seed: int = 0
    checkpoint_every: int = 5_000
    num_envs: int = 1  # >1: that many envs in parallel processes (Stable-Baselines3 agents)
    name: str = ""
    agent_params: dict[str, Any] = field(default_factory=dict)
    env_params: dict[str, Any] = field(default_factory=dict)
    curriculum: dict[str, Any] = field(default_factory=dict)  # empty: play env_params.course

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ExperimentConfig:
        known = {f.name for f in fields(cls)}
        unknown = sorted(set(data) - known)
        if unknown:
            raise ValueError(f"Unknown config key(s) {unknown}. Valid: {', '.join(sorted(known))}")
        config = cls(**data)
        config.validate()
        return config

    @classmethod
    def from_toml(cls, path: Path) -> ExperimentConfig:
        with Path(path).open("rb") as file:
            return cls.from_dict(tomllib.load(file))

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def validate(self) -> None:
        for key in ("steps", "checkpoint_every", "num_envs"):
            if not isinstance(getattr(self, key), int) or getattr(self, key) < 1:
                raise ValueError(f"{key} must be a positive integer")
        for key in ("agent_params", "env_params", "curriculum"):
            if not isinstance(getattr(self, key), dict):
                raise ValueError(f"{key} must be a table of parameters")

    def with_overrides(self, assignments: list[str]) -> ExperimentConfig:
        """Apply "key=value" or "agent_params.key=value" strings (values parsed as TOML)."""
        data = self.to_dict()
        for assignment in assignments:
            key, sep, raw = assignment.partition("=")
            if not sep or not key.strip():
                raise ValueError(f"--set expects key=value, got {assignment!r}")
            value = parse_value(raw.strip())
            *parents, last = key.strip().split(".")
            target = data
            for part in parents:
                if not isinstance(target.get(part), dict):
                    raise ValueError(f"Can't set {key}: {part!r} is not a table "
                                     "(use agent_params.*, env_params.* or curriculum.*)")
                target = target[part]
            target[last] = value
        return ExperimentConfig.from_dict(data)


def parse_value(raw: str) -> Any:
    """TOML literal if possible (1e-3, true, [64, 64], "x"); otherwise a plain string."""
    try:
        return tomllib.loads(f"v = {raw}")["v"]
    except tomllib.TOMLDecodeError:
        return raw
