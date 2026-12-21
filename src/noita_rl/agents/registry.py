import json
from pathlib import Path
from typing import TYPE_CHECKING

from noita_rl.agents.base import AGENT_FILE, Agent

if TYPE_CHECKING:
    from collections.abc import Callable

    import gymnasium as gym

_AGENTS: dict[str, type[Agent]] = {}


def register_agent(name: str) -> "Callable[[type[Agent]], type[Agent]]":
    def decorator(cls: type[Agent]) -> type[Agent]:
        if not issubclass(cls, Agent):
            msg = f"{cls.__name__} must subclass noita_rl.agents.Agent"
            raise TypeError(msg)
        if name in _AGENTS and _AGENTS[name] is not cls:
            msg = f"Agent name {name!r} is already used by {_AGENTS[name].__name__}"
            raise ValueError(msg)
        cls.name = name
        _AGENTS[name] = cls
        return cls

    return decorator


def agent_class(name: str) -> type[Agent]:
    try:
        return _AGENTS[name]
    except KeyError:
        msg = f"Unknown agent {name!r}. Available: {', '.join(available_agents())}"
        raise ValueError(msg) from None


def available_agents() -> list[str]:
    return sorted(_AGENTS)


def resolve_checkpoint(path: Path) -> Path:
    path = Path(path)
    if (path / AGENT_FILE).is_file():
        return path
    if (path / "latest" / AGENT_FILE).is_file():
        return path / "latest"
    msg = f"No checkpoint at {path} (expected {AGENT_FILE} or a run directory)"
    raise FileNotFoundError(msg)


def load_agent(path: Path, observation_space: "gym.Space", action_space: "gym.Space") -> Agent:
    path = resolve_checkpoint(path)
    meta = json.loads((path / AGENT_FILE).read_text(encoding="utf-8"))
    agent = agent_class(meta["agent"])(
        observation_space, action_space, meta.get("config"), meta.get("seed", 0)
    )
    agent.load_weights(path)
    agent.steps_done = meta.get("steps_done", 0)
    return agent
