import csv
import os
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any, TextIO

from noita_rl.agents import agent_class, load_agent
from noita_rl.agents.registry import resolve_checkpoint
from noita_rl.cli.evaluate_cmd import run_config
from noita_rl.cli.paths import RunKind, new_run, under_output
from noita_rl.env_params import HeadlessEnvParams
from noita_rl.game.headless import HeadlessGame
from noita_rl.game.session import open_headless, resolve_headless_paths
from noita_rl.game.x11_video import X11Recorder
from noita_rl.journal.logger import RunLogger

if TYPE_CHECKING:
    import gymnasium as gym

    from noita_rl.agents.base import Agent
    from noita_rl.spaces import AgentPacket

_PLAY_FIELDS = [
    "episode",
    "reason",
    "is_success",
    "return",
    "length",
    "game_seconds",
    "depth",
    "max_y",
    "holy",
    "biome_id",
    "x",
    "y",
    "hp",
    "gold",
    "own_kills",
    "own_damage",
    "bombs",
]
_STATUS_EVERY_S = 10.0
_HOLY_BIOME = 4
_BOMB_SLOT = 1


def _play_params(
    *,
    checkpoint: Path | None,
    world: str,
    course: str,
    action_repeat: int | None,
    overlay: bool,
) -> HeadlessEnvParams:
    if checkpoint is None:
        params = HeadlessEnvParams(course=course, world=world, action_repeat=4, overlay=overlay)
    else:
        config = run_config(resolve_checkpoint(checkpoint))
        headless_block = config.get("headless")
        if not isinstance(headless_block, dict):
            msg = "run config.json needs a headless section from training"
            raise TypeError(msg)
        params = HeadlessEnvParams.from_mapping(headless_block)
        params.world = world
        params.course = course
        params.overlay = overlay or params.overlay
    params.holy_every = 0
    params.bomb_every = 0
    if action_repeat is not None:
        params.action_repeat = action_repeat
    return params


def _open_writer(output: Path | None) -> TextIO | None:
    if not output:
        return None
    out_path = under_output(output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    return out_path.open("x", newline="", encoding="utf-8")


def _start_video(gym_env: "gym.Env", run_dir: Path) -> X11Recorder:
    game_obj = gym_env.unwrapped.game
    if not isinstance(game_obj, HeadlessGame):
        msg = "video recording needs a headless Noita instance"
        raise TypeError(msg)
    display, width, height = game_obj.capture
    video_path = run_dir / "play.mp4"
    recorder = X11Recorder(display, width, height, video_path)
    recorder.start()
    print(f"Recording {video_path.resolve()}", flush=True)
    return recorder


def _play_row(
    episode: int,
    info: dict[str, Any],
    packet: "AgentPacket",
    episode_return: float,
    length: int,
    *,
    max_y: float,
    holy: bool,
    bombs: int,
) -> dict[str, Any]:
    return {
        "episode": episode,
        "reason": info.get("reason", packet.reason.name.lower()),
        "is_success": bool(info.get("is_success", False)),
        "return": episode_return,
        "length": length,
        "game_seconds": packet.steps / 60,
        "depth": int(info.get("depth", packet.depth)),
        "max_y": max_y,
        "holy": holy,
        "biome_id": packet.biome_id,
        "x": packet.x,
        "y": packet.y,
        "hp": packet.hp,
        "gold": packet.gold,
        "own_kills": packet.own_kills,
        "own_damage": packet.own_damage,
        "bombs": bombs,
    }


def _play_one(
    gym_env: "gym.Env",
    policy: "Agent",
    *,
    episode: int,
    seed: int,
    steps: int | None,
    explore: bool,
    video: bool,
    run_dir: Path,
    recorder: X11Recorder | None,
) -> tuple[dict[str, Any], X11Recorder | None]:
    obs, info = gym_env.reset(seed=seed + episode - 1)
    policy.start_episode()
    packet = info["telemetry"]
    print(
        f"spawn x={packet.x:.1f} y={packet.y:.1f} depth={packet.depth} hp={packet.hp:.2f}",
        flush=True,
    )
    if video and recorder is None:
        recorder = _start_video(gym_env, run_dir)
    episode_return = 0.0
    length = 0
    max_y = packet.y
    holy = packet.biome_id == _HOLY_BIOME
    bombs = 0
    bomb_down = False
    last = time.monotonic()
    while True:
        obs, reward, terminated, truncated, info = gym_env.step(policy.act(obs, explore=explore))
        episode_return += float(reward)
        length += 1
        packet = info["telemetry"]
        max_y = max(max_y, packet.y)
        holy = holy or packet.biome_id == _HOLY_BIOME
        firing = "fire" in packet.buttons and packet.held_slot == _BOMB_SLOT
        if firing and not bomb_down:
            bombs += 1
        bomb_down = firing
        if time.monotonic() - last > _STATUS_EVERY_S:
            kick = " kick" if "kick" in packet.buttons else ""
            print(
                f"ep {episode} depth {packet.depth} pos {packet.x:.0f},{packet.y:.0f} "
                f"hp {packet.hp:.2f} gold {packet.gold} return {episode_return:.3f} "
                f"steps {length}{kick}",
                flush=True,
            )
            last = time.monotonic()
        if terminated or truncated or (steps is not None and length >= steps):
            break
    return _play_row(
        episode, info, packet, episode_return, length, max_y=max_y, holy=holy, bombs=bombs
    ), recorder


def _play_policy(
    checkpoint: Path | None,
    agent: str,
    obs_space: object,
    act_space: object,
    seed: int,
    *,
    mask_facts: bool,
) -> "Agent":
    policy = (
        load_agent(resolve_checkpoint(checkpoint), obs_space, act_space)
        if checkpoint is not None
        else agent_class(agent)(obs_space, act_space, {}, seed)
    )
    if mask_facts:
        if not hasattr(policy, "mask_facts"):
            msg = "mask-facts needs a PPO checkpoint trained with facts"
            raise TypeError(msg)
        policy.mask_facts = True
    return policy


def _log_play_row(
    logger: RunLogger,
    writer: csv.DictWriter | None,
    handle: TextIO | None,
    row: dict[str, Any],
    episodes: int,
) -> None:
    if writer and handle:
        writer.writerow(row)
        handle.flush()
    logger.episode(
        {
            "reason": row["reason"],
            "is_success": row["is_success"],
            "steps": row["game_seconds"] * 60,
            "depth": row["depth"],
            "biome_id": row["biome_id"],
            "x": row["x"],
            "y": row["y"],
            "hp": row["hp"],
            "gold": row["gold"],
            "own_kills": row["own_kills"],
            "own_damage": row["own_damage"],
        },
        row["return"],
        row["length"],
        row["length"],
    )
    print(
        f"Attempt {row['episode']}/{episodes} | {row['reason']} | depth {row['depth']} | "
        f"pos {row['x']:.0f},{row['y']:.0f} | return {row['return']:.3f} | "
        f"{row['game_seconds']:.1f}s",
        flush=True,
    )


def _play_loop(
    gym_env: "gym.Env",
    policy: "Agent",
    *,
    episodes: int,
    seed: int,
    steps: int | None,
    video: bool,
    stochastic: bool,
    run_dir: Path,
    writer: csv.DictWriter | None,
    handle: TextIO | None,
    logger: RunLogger,
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    recorder: X11Recorder | None = None
    explore = stochastic or policy.name == "random"
    try:
        for episode in range(1, episodes + 1):
            row, recorder = _play_one(
                gym_env,
                policy,
                episode=episode,
                seed=seed,
                steps=steps,
                explore=explore,
                video=video,
                run_dir=run_dir,
                recorder=recorder,
            )
            results.append(row)
            _log_play_row(logger, writer, handle, row, episodes)
    finally:
        if recorder is not None:
            recorder.stop()
    return results


def _print_play_summary(results: list[dict[str, Any]], run_dir: Path) -> None:
    entered = sum(int(r["depth"] >= 1) for r in results)
    max_depth = max(int(r["depth"]) for r in results)
    print(
        f"{len(results)} episodes: {entered / len(results):.1%} depth>=1, max depth {max_depth}.",
        flush=True,
    )
    print(f"Run directory: {run_dir.resolve()}", flush=True)


def play(
    checkpoint: Path | None = None,
    *,
    agent: str = "random",
    world: str = "mines",
    course: str = "flat",
    episodes: int = 1,
    steps: int | None = None,
    seed: int = 0,
    action_repeat: int | None = None,
    video: bool = False,
    stochastic: bool = False,
    mask_facts: bool = False,
    output: Path | None = None,
    game_dir: str | None = None,
    workdir: str | None = None,
) -> int:
    if world not in ("mines", "skills", "benchmark"):
        msg = "world must be mines, skills, or benchmark"
        raise ValueError(msg)
    if episodes < 1:
        msg = "episodes must be positive"
        raise ValueError(msg)
    if steps is not None and steps < 1:
        msg = "steps must be positive"
        raise ValueError(msg)
    params = _play_params(
        checkpoint=checkpoint,
        world=world,
        course=course,
        action_repeat=action_repeat,
        overlay=video,
    )
    game, work = resolve_headless_paths(
        game_dir or os.environ.get("NOITA_GAME_DIR"),
        workdir or os.environ.get("NOITA_WORKDIR"),
    )
    curriculum_config = None
    if checkpoint is not None:
        block = run_config(resolve_checkpoint(checkpoint)).get("curriculum")
        curriculum_config = block if isinstance(block, dict) and block else None
    gym_env = open_headless(game, work, params, curriculum_config=curriculum_config)
    run_dir = under_output(output) if output is not None else new_run(RunKind.PLAY, agent, world)
    run_dir.mkdir(parents=True, exist_ok=True)
    logger = RunLogger(run_dir, quiet=False)
    handle: TextIO | None = None
    status = 0
    results: list[dict[str, Any]] = []
    try:
        policy = _play_policy(
            checkpoint,
            agent,
            gym_env.observation_space,
            gym_env.action_space,
            seed,
            mask_facts=mask_facts,
        )
        logger.write_config(
            {
                "kind": RunKind.PLAY,
                "agent": policy.name,
                "world": world,
                "course": course,
                "seed": seed,
                "stochastic": stochastic,
                "mask_facts": mask_facts,
                "headless": params.to_dict(),
            }
        )
        handle = _open_writer(run_dir / "play.csv")
        writer = csv.DictWriter(handle, fieldnames=_PLAY_FIELDS) if handle else None
        if writer:
            writer.writeheader()
        print(f"Playing {policy.name} world={world}; no learning. Ctrl+C stops.", flush=True)
        results = _play_loop(
            gym_env,
            policy,
            episodes=episodes,
            seed=seed,
            steps=steps,
            video=video,
            stochastic=stochastic,
            run_dir=run_dir,
            writer=writer,
            handle=handle,
            logger=logger,
        )
    except KeyboardInterrupt:
        print("Play interrupted.", flush=True)
        status = 130
    finally:
        gym_env.close()
        if handle:
            handle.close()
        logger.close("FINISHED" if status == 0 else "KILLED")
        if results:
            _print_play_summary(results, run_dir)
    return status
