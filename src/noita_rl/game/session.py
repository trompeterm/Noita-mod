import os
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING

from gymnasium.vector import AsyncVectorEnv

from noita_rl.catalog.curriculum import MinesStarts, curriculum_named
from noita_rl.catalog.load import load_course
from noita_rl.env import CourseEnv
from noita_rl.game.headless import HeadlessGame
from noita_rl.game.headless_instance import NoitaInstance
from noita_rl.game.resolve import resolve_game_dir

if TYPE_CHECKING:
    import gymnasium as gym

    from noita_rl.env_params import HeadlessEnvParams


def resolve_gpu(params: "HeadlessEnvParams") -> str:
    if params.gpu:
        return params.gpu
    from_env = os.environ.get("NOITA_GPU", "").strip()
    if from_env:
        return from_env
    if os.environ.get("CUDA_VISIBLE_DEVICES", "").strip():
        return "auto"
    return ""


def gpu_device(gpu: str, index: int) -> str:
    if gpu != "auto":
        return gpu
    visible = [d for d in os.environ.get("CUDA_VISIBLE_DEVICES", "").split(",") if d.strip()]
    return f"egl{index % len(visible)}" if len(visible) > 1 else "egl"


def open_headless(
    game_dir: Path,
    workdir: Path,
    params: "HeadlessEnvParams",
    *,
    index: int = 0,
) -> CourseEnv:
    curriculum = curriculum_named(params.course) if isinstance(params.course, str) else None
    mines_starts = None
    if params.world == "mines" and params.failure_p > 0:
        mines_starts = MinesStarts(failure_p=params.failure_p, min_depth=params.start_min_depth)
    rooms = load_course(params.course)
    env_params = params
    gpu = gpu_device(resolve_gpu(params), index)
    if gpu != params.gpu:
        env_params = replace(params, gpu=gpu)
    instance = NoitaInstance(game_dir, workdir / f"env{index}", rooms, env_params)
    return CourseEnv(
        HeadlessGame(instance),
        curriculum=curriculum,
        mines_starts=mines_starts,
        room=params.room,
        action_repeat=params.action_repeat,
        rng_seed=index,
    )


def open_headless_vec(
    game_dir: Path,
    workdir: Path,
    params: "HeadlessEnvParams",
    num_envs: int,
) -> "gym.Env":
    if num_envs < 1:
        msg = "num_envs must be at least 1"
        raise ValueError(msg)
    factories = [
        partial(open_headless, game_dir, workdir, params, index=i) for i in range(num_envs)
    ]
    return AsyncVectorEnv(factories)


def resolve_headless_paths(
    game_dir: str | Path | None,
    workdir: str | Path | None,
) -> tuple[Path, Path]:
    game = Path(game_dir) if game_dir else resolve_game_dir()
    work = workdir or os.environ.get("NOITA_WORKDIR", "")
    if not work:
        msg = "NOITA_WORKDIR or --workdir is required for headless runs"
        raise ValueError(msg)
    return game, Path(work)
