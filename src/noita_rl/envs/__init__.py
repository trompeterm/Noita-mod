"""Environments by name. All share one observation and action layout (the sensor vector
and MOVEMENT_ACTIONS), so any agent runs on any of them.

    "noita"  the live game (noita_rl.env.NoitaRLEnv): real, real-time, one instance
    "toy"    ToyCourseEnv: a crude, fast, deterministic stand-in for debugging algorithms

Envs set a class attribute ``realtime``: True if the world keeps running while the agent
computes (the Trainer then resets after slow updates).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import gymnasium as gym

_ENVS: dict[str, Callable[..., gym.Env]] = {}


def register_env(name: str):
    def decorator(factory):
        _ENVS[name] = factory
        return factory

    return decorator


def available_envs() -> list[str]:
    return sorted(_ENVS)


def make_env(name: str, params: dict[str, Any] | None = None) -> gym.Env:
    try:
        factory = _ENVS[name]
    except KeyError:
        raise ValueError(f"Unknown env {name!r}. Available: {', '.join(available_envs())}") from None
    return factory(**(params or {}))


def is_realtime(env: gym.Env) -> bool:
    return bool(getattr(env.unwrapped, "realtime", False))


@register_env("noita")
def _noita(action_repeat: int = 4, room: int = 1, **options) -> gym.Env:
    """options: room_order ("course" | "random"), random_goals, hide_position."""
    # Looked up at call time so tests can substitute noita_rl.env.NoitaRLEnv.
    from noita_rl import env as env_module
    from noita_rl.settings import Settings

    return env_module.NoitaRLEnv(settings=Settings(action_repeat=action_repeat), room=room, **options)


@register_env("toy")
def _toy(**params) -> gym.Env:
    from noita_rl.envs.toy import ToyCourseEnv

    return ToyCourseEnv(**params)
