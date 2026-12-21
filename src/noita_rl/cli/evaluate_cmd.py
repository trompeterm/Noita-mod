import csv
import json
import os
from pathlib import Path

from noita_rl.agents import load_agent
from noita_rl.agents.registry import resolve_checkpoint
from noita_rl.cli.paths import under_output
from noita_rl.env_params import HeadlessEnvParams
from noita_rl.game.session import open_headless, resolve_headless_paths
from noita_rl.training.evaluate_episodes import run_episodes


def run_config(checkpoint: Path) -> dict:
    for folder in (checkpoint, checkpoint.parent, checkpoint.parent.parent):
        path = folder / "config.json"
        if path.is_file():
            return json.loads(path.read_text(encoding="utf-8"))
    return {}


def evaluate(
    checkpoint: Path,
    *,
    episodes: int = 10,
    room: int | None = None,
    action_repeat: int | None = None,
    stochastic: bool = False,
    output: Path | None = None,
) -> int:
    if episodes < 1:
        raise ValueError("episodes must be positive")
    checkpoint = resolve_checkpoint(checkpoint)
    if room is not None and room > 999:
        raise ValueError("room must be in 1..999")
    config = run_config(checkpoint)
    headless_block = config.get("headless")
    if not isinstance(headless_block, dict):
        raise ValueError("run config.json needs a headless section from training")
    params = HeadlessEnvParams.from_mapping(headless_block)
    if action_repeat is not None:
        params.action_repeat = action_repeat
    game_dir, workdir = resolve_headless_paths(
        os.environ.get("NOITA_GAME_DIR"),
        os.environ.get("NOITA_WORKDIR"),
    )
    gym_env = open_headless(game_dir, workdir, params)
    results = []
    handle = None
    status = 0
    try:
        policy = load_agent(checkpoint, gym_env.observation_space, gym_env.action_space)
        if output:
            out_path = under_output(output)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            handle = out_path.open("x", newline="", encoding="utf-8")
        fields = [
            "episode",
            "room",
            "skill",
            "difficulty",
            "reason",
            "is_success",
            "return",
            "game_seconds",
        ]
        writer = csv.DictWriter(handle, fieldnames=fields) if handle else None
        if writer:
            writer.writeheader()
        print(
            f"Watching {policy.name} from {checkpoint}; no learning. Ctrl+C stops.",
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
        for row in results:
            if writer:
                writer.writerow(row)
                handle.flush()
            print(
                f"Attempt {row['episode']}/{episodes} | room {row['room']} "
                f"{row.get('skill') or ''} | {row['reason']} | "
                f"return {row['return']:.3f} | {row['game_seconds']:.1f}s",
                flush=True,
            )
    except KeyboardInterrupt:
        print("Evaluation interrupted.", flush=True)
        status = 130
    finally:
        gym_env.close()
        if handle:
            handle.close()
        if results:
            successes = sum(row["is_success"] for row in results)
            mean_return = sum(row["return"] for row in results) / len(results)
            print(
                f"{len(results)} completed room attempts: {successes / len(results):.1%} success, "
                f"mean return {mean_return:.3f}.",
                flush=True,
            )
    return status
