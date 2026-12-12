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


def make_env(name: str, params: dict[str, Any] | None = None, curriculum: dict[str, Any] | None = None,
             seed: int = 0) -> gym.Env:
    """An env by name. curriculum: sampling parameters (Curriculum.params()) to play a
    generated room every episode (noita_rl.curriculum.CurriculumEnv)."""
    try:
        factory = _ENVS[name]
    except KeyError:
        raise ValueError(f"Unknown env {name!r}. Available: {', '.join(available_envs())}") from None
    env = factory(**(params or {}))
    if curriculum:
        from noita_rl.curriculum import CurriculumEnv

        env = CurriculumEnv(env, curriculum, seed=seed, index=(params or {}).get("index", 0))
    return env


def make_vec_env(name: str, params: dict[str, Any] | None, num_envs: int,
                 curriculum: dict[str, Any] | None = None, seed: int = 0):
    """num_envs copies of an env, each in its own process (Stable-Baselines3 SubprocVecEnv).

    Each copy gets ``index`` = 0..num_envs-1 if its factory takes one (noita-headless uses
    it to give every instance its own directory, the curriculum to seed its sampler).
    """
    import functools
    import inspect

    from stable_baselines3.common.vec_env import SubprocVecEnv

    if name not in _ENVS:
        make_env(name, params)  # raises the "unknown env" error
    takes_index = "index" in inspect.signature(_ENVS[name]).parameters
    factories = [functools.partial(make_env, name, {**(params or {}), **({"index": i} if takes_index else {})},
                                   curriculum, seed)
                 for i in range(num_envs)]
    return SubprocVecEnv(factories)


def is_realtime(env) -> bool:
    if hasattr(env, "num_envs") and hasattr(env, "get_attr"):  # a VecEnv
        return any(bool(value) for value in env.get_attr("realtime"))
    return bool(getattr(env.unwrapped, "realtime", False))


@register_env("noita")
def _noita(action_repeat: int = 4, room: int = 1) -> gym.Env:
    # Looked up at call time so tests can substitute noita_rl.env.NoitaRLEnv.
    from noita_rl import env as env_module
    from noita_rl.settings import Settings

    return env_module.NoitaRLEnv(settings=Settings(action_repeat=action_repeat), room=room)


def course_rooms(course: str | list[str] | None) -> list[str]:
    """Rooms for a headless course: a list of rooms, a JSON file from `noita-rl
    export-course`, or comma-separated built-in room names ("flat,step")."""
    import json
    from pathlib import Path

    if not course:
        return ["flat", "step"]
    if isinstance(course, (list, tuple)):
        return list(course)
    if course.endswith(".json"):
        return list(json.loads(Path(course).read_text(encoding="utf-8"))["rooms"])
    return [name.strip() for name in course.split(",") if name.strip()]


def gpu_device(gpu: str, index: int) -> str:
    """The VirtualGL device for env `index`: "auto" spreads envs round-robin over the GPUs
    in CUDA_VISIBLE_DEVICES (as Slurm sets it) as egl0, egl1, ..."""
    import os

    if gpu != "auto":
        return gpu
    visible = [d for d in os.environ.get("CUDA_VISIBLE_DEVICES", "").split(",") if d.strip()]
    return f"egl{index % len(visible)}" if len(visible) > 1 else "egl"


@register_env("noita-headless")
def _noita_headless(game_dir: str = "", workdir: str = "", course: str | list[str] = "flat,step",
                    action_repeat: int = 4, index: int = 0, room: int = 1, render_threads: int = 2,
                    overlay: bool = False, gpu: str = "") -> gym.Env:
    """Linux: launch and own a headless Noita (Wine + Xvfb), stepped in lockstep.

    game_dir: the Noita install (read-only is fine). workdir: scratch space; this env uses
    workdir/env<index>. course: a course JSON from `noita-rl export-course`, built-in
    room names ("flat,step"), or a list of NRE2 blueprints. gpu (default $NOITA_GPU): ""
    for software OpenGL, "auto" to spread envs over the job's GPUs, or a VirtualGL device.
    """
    import os

    from noita_rl import env as env_module

    game_dir = game_dir or os.environ.get("NOITA_GAME_DIR", "")
    workdir = workdir or os.environ.get("NOITA_WORKDIR", "")
    if not game_dir or not workdir:
        raise ValueError("noita-headless needs env_params.game_dir and env_params.workdir "
                         "(or NOITA_GAME_DIR / NOITA_WORKDIR)")
    from pathlib import Path

    return env_module.HeadlessNoitaEnv(
        game_dir=game_dir, workdir=Path(workdir) / f"env{index}", rooms=course_rooms(course),
        room=room, action_repeat=action_repeat, render_threads=render_threads, overlay=overlay,
        gpu=gpu_device(gpu or os.environ.get("NOITA_GPU", ""), index))


@register_env("noita-world")
def _noita_world(game_dir: str = "", workdir: str = "", seconds: int = 120, action_repeat: int = 4,
                 index: int = 0, render_threads: int = 2, overlay: bool = False, gpu: str = "",
                 seeds: list[int] | None = None, seed: int = 0, prelaunch: bool = True,
                 step_timeout_s: float = 20.0,
                 reward_depth: float = 0.01, reward_explore: float = 0.001,
                 reward_death: float = 5.0, reward_west: float = 1.0, attack: bool = False, history: int = 1,
                 reward_cell: float = 0.0, dig: bool = False, down: bool = False, progress: bool = False, drill: bool = False) -> gym.Env:
    """Linux: Noita's real world (noita_rl.world), a new game every episode, for training.

    seeds: the worlds to cycle through; default: random worlds (never the benchmark's),
    different for every env (`seed` and `index` seed the draw). seconds: game time per
    episode. prelaunch: start the next game while this one plays (two games per env).
    step_timeout_s: a game silent this long is dropped (the episode is cut short, the next
    reset starts a new world); a step is a fraction of a second, a freeze stalls every env.
    reward_*, attack, history, dig, down, progress, drill: see WorldNoitaEnv. Same game_dir/workdir/gpu handling as noita-headless.
    """
    import os
    from pathlib import Path

    from noita_rl.world import WorldNoitaEnv

    game_dir = game_dir or os.environ.get("NOITA_GAME_DIR", "")
    workdir = workdir or os.environ.get("NOITA_WORKDIR", "")
    if not game_dir or not workdir:
        raise ValueError("noita-world needs env_params.game_dir and env_params.workdir "
                         "(or NOITA_GAME_DIR / NOITA_WORKDIR)")
    return WorldNoitaEnv(
        game_dir=game_dir, workdir=Path(workdir) / f"env{index}", seeds=seeds, seconds=seconds,
        action_repeat=action_repeat, render_threads=render_threads, overlay=overlay,
        gpu=gpu_device(gpu or os.environ.get("NOITA_GPU", ""), index), prelaunch=prelaunch,
        seed_rng=[seed, index], step_timeout_s=step_timeout_s, reward_depth=reward_depth,
        reward_explore=reward_explore,
        reward_death=reward_death, reward_west=reward_west, attack=attack, history=history, reward_cell=reward_cell, dig=dig, down=down, progress=progress, drill=drill)


@register_env("toy")
def _toy(**params) -> gym.Env:
    from noita_rl.envs.toy import ToyCourseEnv

    return ToyCourseEnv(**params)
