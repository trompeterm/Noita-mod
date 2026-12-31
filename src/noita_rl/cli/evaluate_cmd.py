import json
import os
from pathlib import Path
from typing import TYPE_CHECKING, Any

from noita_rl.agents import agent_class, load_agent
from noita_rl.agents.registry import resolve_checkpoint
from noita_rl.catalog.curriculum import Curriculum
from noita_rl.cli.paths import RunKind, new_run, under_output
from noita_rl.env import MAX_COURSE_ROOM, CourseEnv
from noita_rl.env_params import HeadlessEnvParams
from noita_rl.game.session import open_headless, resolve_headless_paths
from noita_rl.journal.logger import RunLogger
from noita_rl.training.evaluate_episodes import run_episodes

if TYPE_CHECKING:
    import gymnasium as gym

    from noita_rl.agents.base import Agent


def run_config(checkpoint: Path) -> dict:
    for folder in (checkpoint, checkpoint.parent, checkpoint.parent.parent):
        path = folder / "config.json"
        if path.is_file():
            return json.loads(path.read_text(encoding="utf-8"))
    return {}


def _headless_eval_params(
    checkpoint: Path | None,
    action_repeat: int | None,
    course: str | None,
    world: str | None,
) -> HeadlessEnvParams:
    if checkpoint is not None:
        config = run_config(checkpoint)
        headless_block = config.get("headless")
        if not isinstance(headless_block, dict):
            msg = "run config.json needs a headless section from training"
            raise TypeError(msg)
        params = HeadlessEnvParams.from_mapping(headless_block)
    else:
        params = HeadlessEnvParams(course=course or "skills", world=world or "skills")
    if course is not None:
        params.course = course
    if world is not None:
        params.world = world
    if action_repeat is not None:
        params.action_repeat = action_repeat
    params.holy_every = 0
    params.bomb_every = 0
    return params


def _print_eval_rows(results: list[dict[str, Any]], episodes: int) -> None:
    for row in results:
        print(
            f"Attempt {row['episode']}/{episodes} | room {row['room']} "
            f"{row.get('skill') or ''} | {row['reason']} | "
            f"return {row['return']:.3f} | depth {row.get('depth', '')} | "
            f"{row['game_seconds']:.1f}s",
            flush=True,
        )


def _print_eval_summary(results: list[dict[str, Any]]) -> None:
    if not results:
        return
    successes = sum(row["is_success"] for row in results)
    mean_return = sum(row["return"] for row in results) / len(results)
    print(
        f"{len(results)} completed room attempts: {successes / len(results):.1%} success, "
        f"mean return {mean_return:.3f}.",
        flush=True,
    )


def _require_eval_source(checkpoint: Path | None, agent: str | None) -> Path | None:
    if checkpoint is None and agent is None:
        msg = "evaluate needs a checkpoint or --agent"
        raise ValueError(msg)
    return resolve_checkpoint(checkpoint) if checkpoint is not None else None


def _mark_held_out(gym_env: "gym.Env") -> None:
    inner = gym_env.unwrapped
    if not isinstance(inner, CourseEnv) or not isinstance(inner.curriculum, Curriculum):
        gym_env.close()
        msg = "held-out evaluate needs course=skills"
        raise TypeError(msg)
    inner.curriculum.held_out = True


def _eval_policy(gym_env: "gym.Env", resolved: Path | None, agent: str | None) -> "Agent":
    if resolved is not None:
        return load_agent(resolved, gym_env.observation_space, gym_env.action_space)
    if agent is None:
        msg = "evaluate needs a checkpoint or --agent"
        raise ValueError(msg)
    return agent_class(agent)(gym_env.observation_space, gym_env.action_space, {}, 0)


def _log_eval_episodes(logger: RunLogger, results: list[dict[str, Any]]) -> None:
    for row in results:
        logger.episode(
            {
                "room": row["room"],
                "skill": row["skill"],
                "difficulty": row["difficulty"],
                "reason": row["reason"],
                "is_success": row["is_success"],
                "steps": row["game_seconds"] * 60,
                "depth": row["depth"],
            },
            row["return"],
            row["length"],
            row["length"],
        )


def evaluate(
    checkpoint: Path | None = None,
    *,
    agent: str | None = None,
    episodes: int = 10,
    room: int | None = None,
    action_repeat: int | None = None,
    stochastic: bool = False,
    held_out: bool = False,
    course: str | None = None,
    world: str | None = None,
    output: Path | None = None,
) -> int:
    if episodes < 1:
        msg = "episodes must be positive"
        raise ValueError(msg)
    resolved = _require_eval_source(checkpoint, agent)
    if room is not None and room > MAX_COURSE_ROOM:
        msg = f"room must be in 1..{MAX_COURSE_ROOM}"
        raise ValueError(msg)
    params = _headless_eval_params(resolved, action_repeat, course, world)
    game_dir, workdir = resolve_headless_paths(
        os.environ.get("NOITA_GAME_DIR"),
        os.environ.get("NOITA_WORKDIR"),
    )
    curriculum_config = None
    if resolved is not None and course is None:
        block = run_config(resolved).get("curriculum")
        curriculum_config = block if isinstance(block, dict) and block else None
    gym_env = open_headless(game_dir, workdir, params, curriculum_config=curriculum_config)
    if held_out:
        _mark_held_out(gym_env)
    run_dir = under_output(output) if output is not None else new_run(RunKind.EVALUATE)
    run_dir.mkdir(parents=True, exist_ok=True)
    logger = RunLogger(run_dir, quiet=True)
    results: list[dict[str, Any]] = []
    status = 0
    try:
        policy = _eval_policy(gym_env, resolved, agent)
        logger.write_config(
            {
                "kind": RunKind.EVALUATE,
                "agent": policy.name,
                "checkpoint": str(resolved) if resolved is not None else "",
                "episodes": episodes,
                "room": room,
                "stochastic": stochastic,
                "held_out": held_out,
                "headless": params.to_dict(),
            }
        )
        source = str(resolved) if resolved is not None else policy.name
        print(
            f"Watching {policy.name} from {source}; no learning. Ctrl+C stops.",
            flush=True,
        )
        try:
            results = run_episodes(
                gym_env, policy, episodes=episodes, room_fixed=room, stochastic=stochastic
            )
        except KeyboardInterrupt:
            print("Evaluation interrupted.", flush=True)
            status = 130
            results = []
        _log_eval_episodes(logger, results)
        _print_eval_rows(results, episodes)
        print(f"Run directory: {run_dir.resolve()}", flush=True)
    except KeyboardInterrupt:
        print("Evaluation interrupted.", flush=True)
        status = 130
    finally:
        gym_env.close()
        logger.close("FINISHED" if status == 0 else "KILLED")
        _print_eval_summary(results)
    return status
