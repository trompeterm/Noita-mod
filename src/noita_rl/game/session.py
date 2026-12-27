import os
from pathlib import Path
from typing import TYPE_CHECKING, Any

from noita_rl.catalog.curriculum import GeneratedCurriculum, curriculum_named
from noita_rl.catalog.load import load_course
from noita_rl.curriculum import make_curriculum
from noita_rl.env import CourseEnv
from noita_rl.game.headless import HeadlessGame
from noita_rl.game.headless_instance import NoitaInstance
from noita_rl.game.resolve import resolve_game_dir
from noita_rl.world import WorldEnv

if TYPE_CHECKING:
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
    curriculum_config: "dict[str, Any] | None" = None,
) -> "CourseEnv | WorldEnv":
    if curriculum_config:
        rule = make_curriculum(curriculum_config)
        curriculum = GeneratedCurriculum(rule) if rule is not None else None
    else:
        curriculum = curriculum_named(params.course) if isinstance(params.course, str) else None
    rooms = load_course(params.course)
    instance = NoitaInstance(
        game_dir,
        workdir / f"env{index}",
        rooms,
        render_threads=params.render_threads,
        overlay=params.overlay,
        world=params.world,
        gpu="" if params.fast else gpu_device(resolve_gpu(params), index),
        fast=params.fast,
        contextual_rewards=params.contextual_rewards,
        forest_progress_reward=params.forest_progress_reward,
        exit_only_reward=params.exit_only_reward,
        counterattack_bonus=params.counterattack_bonus,
        combat_stall_penalty=params.combat_stall_penalty,
        aimed_shot_bonus=params.aimed_shot_bonus,
        projectile_damage_bonus=params.projectile_damage_bonus,
        fixed_wand_spells=params.fixed_wand_spells,
    )
    game = HeadlessGame(instance, step_timeout_s=10.0 if params.fast else 60.0)
    if params.world == "benchmark":
        instance.world_frames = 120 * 60
        return WorldEnv(
            game, seeds=None, seconds=120, action_repeat=params.action_repeat, seed_rng=index
        )
    return CourseEnv(
        game,
        curriculum=curriculum,
        room=params.room,
        action_repeat=params.action_repeat,
        rng_seed=index,
        random_world=params.world == "mines",
    )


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
