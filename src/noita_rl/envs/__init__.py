"""Environments by name. All share one observation and action layout (sensor_vector and
ACTIONS), so any agent runs on any of them.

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


def make_vec_env(name: str, params: dict[str, Any] | None, num_envs: int):
    """num_envs copies of an env, each in its own process (Stable-Baselines3 SubprocVecEnv).

    Each copy gets ``index`` = 0..num_envs-1 if its factory takes one (noita-headless uses
    it to give every instance its own directory).
    """
    import functools

    from stable_baselines3.common.vec_env import SubprocVecEnv

    if name not in _ENVS:
        make_env(name, params)  # raises the "unknown env" error
    return SubprocVecEnv([functools.partial(make_env, name, env_params(name, params, i)) for i in range(num_envs)])


def env_params(name: str, params: dict[str, Any] | None, index: int) -> dict[str, Any]:
    """params, plus this copy's ``index`` if the env takes one."""
    import inspect

    takes_index = "index" in inspect.signature(_ENVS[name]).parameters
    return {**(params or {}), **({"index": index} if takes_index else {})}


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


def pin_to_core(slot: int) -> None:
    """Keep this process, and the game it starts, on one physical core: Noita hands work between
    threads all the time, which is slower across cores."""
    import os
    from pathlib import Path

    cores: dict[tuple[str, ...], set[int]] = {}
    for cpu in sorted(os.sched_getaffinity(0)):  # only the CPUs Slurm gave this job
        topology = Path(f"/sys/devices/system/cpu/cpu{cpu}/topology")
        core = tuple((topology / name).read_text() for name in ("physical_package_id", "core_id"))
        cores.setdefault(core, set()).add(cpu)
    os.sched_setaffinity(0, list(cores.values())[slot % len(cores)])


@register_env("noita-headless")
def _noita_headless(game_dir: str = "", workdir: str = "", course: str | list[str] = "flat,step",
                    action_repeat: int = 4, index: int = 0, room: int = 1, render_threads: int = 2,
                    overlay: bool = False, gpu: str = "", order: str = "course", fast: bool = False) -> gym.Env:
    """Linux: launch and own a headless Noita (Wine + Xvfb), stepped in lockstep.

    game_dir: the Noita install (read-only is fine). workdir: scratch space; this env uses
    workdir/env<index>. course: a course JSON from `noita-rl export-course`, built-in
    room names ("flat,step"), or a list of NRE2 blueprints. gpu (default $NOITA_GPU): ""
    for software OpenGL, "auto" to spread envs over the job's GPUs, or a VirtualGL device.
    fast: same physics, but never draw and never wait for real time (exe_patch.py); needs no GPU.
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
        order=order, order_seed=index, fast=fast,
        gpu=gpu_device(gpu or os.environ.get("NOITA_GPU", ""), index))


@register_env("noita-world")
def _noita_world(game_dir: str = "", workdir: str = "", action_repeat: int = 4, index: int = 0,
                 render_threads: int = 2, overlay: bool = False, gpu: str = "", seconds: int = 180,
                 seed: int = 1) -> gym.Env:
    """Linux: Noita's real game, one new game per episode (noita_rl.world). For evaluating:
    `noita-rl evaluate runs/<run> --env noita-world`."""
    import os
    from pathlib import Path

    from noita_rl.world import WorldNoitaEnv

    game_dir = game_dir or os.environ.get("NOITA_GAME_DIR", "")
    workdir = workdir or os.environ.get("NOITA_WORKDIR", "")
    if not game_dir or not workdir:
        raise ValueError("noita-world needs game_dir and workdir (or NOITA_GAME_DIR / NOITA_WORKDIR)")
    return WorldNoitaEnv(game_dir=game_dir, workdir=Path(workdir) / f"world{index}", seconds=seconds, seed=seed,
                         action_repeat=action_repeat, render_threads=render_threads, overlay=overlay,
                         gpu=gpu_device(gpu or os.environ.get("NOITA_GPU", ""), index))


@register_env("toy")
def _toy(**params) -> gym.Env:
    from noita_rl.envs.toy import ToyCourseEnv

    return ToyCourseEnv(**params)
