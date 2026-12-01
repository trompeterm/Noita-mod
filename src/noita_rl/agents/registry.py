"""Find agents by name: @register_agent("name") on a class makes it usable from configs
and the command line (`noita-rl train --agent name`)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import gymnasium as gym

from noita_rl.agents.base import AGENT_FILE, Agent

_AGENTS: dict[str, type[Agent]] = {}


def register_agent(name: str):
    def decorator(cls: type[Agent]) -> type[Agent]:
        if not issubclass(cls, Agent):
            raise TypeError(f"{cls.__name__} must subclass noita_rl.agents.Agent")
        if name in _AGENTS and _AGENTS[name] is not cls:
            raise ValueError(f"Agent name {name!r} is already used by {_AGENTS[name].__name__}")
        cls.name = name
        _AGENTS[name] = cls
        return cls

    return decorator


def agent_class(name: str) -> type[Agent]:
    try:
        return _AGENTS[name]
    except KeyError:
        raise ValueError(f"Unknown agent {name!r}. Available: {', '.join(available_agents())}") from None


def available_agents() -> list[str]:
    return sorted(_AGENTS)


def make_agent(name: str, observation_space: gym.Space, action_space: gym.Space,
               config: dict[str, Any] | None = None, seed: int = 0) -> Agent:
    return agent_class(name)(observation_space, action_space, config, seed)


def resolve_checkpoint(path: Path) -> Path:
    """Accept a run directory (uses its latest checkpoint), a checkpoint directory, or a
    Stable-Baselines3 .zip saved by older versions of `noita-rl train`."""
    path = Path(path)
    if path.is_file():
        return path
    if (path / AGENT_FILE).is_file():
        return path
    if (path / "latest" / AGENT_FILE).is_file():
        return path / "latest"
    raise FileNotFoundError(f"No checkpoint at {path} (expected {AGENT_FILE}, a run directory, or a .zip)")


def load_agent(path: Path, observation_space: gym.Space, action_space: gym.Space) -> Agent:
    path = resolve_checkpoint(path)
    if path.suffix == ".zip":  # legacy: a PPO model saved directly by Stable-Baselines3
        agent = make_agent("ppo", observation_space, action_space)
        agent.load_zip(path)
        return agent
    meta = json.loads((path / AGENT_FILE).read_text(encoding="utf-8"))
    agent = make_agent(meta["agent"], observation_space, action_space, meta.get("config"), meta.get("seed", 0))
    agent.steps_done = meta.get("steps_done", 0)
    agent.load_weights(path)  # may correct steps_done (SB3 models store their own count)
    return agent
