"""`noita-rl evaluate`: watch any saved agent play, without learning.

    uv run noita-rl evaluate runs/<run> --episodes 20
    uv run noita-rl evaluate runs/<run>/checkpoints/step_000050000 --room 2
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from noita_rl.train import positive_int


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("checkpoint", type=Path, help="Run directory, checkpoint directory, or old PPO .zip")
    parser.add_argument("--episodes", type=positive_int, default=10, help="Room attempts to watch (default: 10)")
    parser.add_argument("--room", type=positive_int, help="Evaluate this room repeatedly instead of progressing through the course")
    parser.add_argument("--env", help="Environment (default: the one the run trained on, else noita)")
    parser.add_argument("--action-repeat", type=positive_int, help="Game frames per action (default: the run's, or 4)")
    parser.add_argument("--stochastic", action="store_true", help="Sample actions instead of choosing the most likely one")
    parser.add_argument("--output", type=Path, help="Write episode results to a new CSV file")
    parser.set_defaults(func=run)


def run_config(checkpoint: Path) -> dict:
    """config.json of the run a checkpoint belongs to, if there is one."""
    for folder in (checkpoint, checkpoint.parent, checkpoint.parent.parent):
        path = folder / "config.json"
        if path.is_file():
            return json.loads(path.read_text(encoding="utf-8"))
    return {}


def run(args: argparse.Namespace) -> int:
    from noita_rl.agents import load_agent
    from noita_rl.agents.registry import resolve_checkpoint
    from noita_rl.envs import make_env

    checkpoint = resolve_checkpoint(args.checkpoint)
    if args.room is not None and args.room > 999:
        raise ValueError("room must be in 1..999")
    config = run_config(checkpoint)
    env_name = args.env or config.get("env", "noita")
    env_params = dict(config.get("env_params", {})) if env_name == config.get("env", "noita") else {}
    if args.action_repeat is not None:
        env_params["action_repeat"] = args.action_repeat
    elif "action_repeat" not in env_params:
        env_params["action_repeat"] = config.get("action_repeat", 4)

    env = make_env(env_name, env_params)
    results = []
    output = None
    status = 0
    try:
        agent = load_agent(checkpoint, env.observation_space, env.action_space)
        if args.output:
            output = args.output.open("x", newline="", encoding="utf-8")
        extra_fields = ["hp_remaining", "gold", "damage_dealt", "enemies_killed", "depth", "biome"]
        fields = ["episode", "room", "reason", "is_success", "return", "game_seconds", *extra_fields]
        writer = csv.DictWriter(output, fieldnames=fields) if output else None
        if writer:
            writer.writeheader()
        print(f"Watching {agent.name} from {checkpoint} on {env_name}; no learning. "
              "Ctrl+C stops and releases controls.", flush=True)
        for episode in range(1, args.episodes + 1):
            obs, _ = env.reset(options={"room": args.room} if args.room else None)
            episode_return = 0.0
            while True:
                obs, reward, terminated, truncated, info = env.step(agent.act(obs, explore=args.stochastic))
                episode_return += reward
                if terminated or truncated:
                    break
            row = dict(episode=episode, room=info["room"], reason=info["reason"],
                       is_success=bool(info["is_success"]),
                       **{"return": episode_return, "game_seconds": info["steps"] / 60})
            row.update({key: info.get(key, "") for key in extra_fields})
            results.append(row)
            if writer:
                writer.writerow(row)
                output.flush()
            print(f"Attempt {episode}/{args.episodes} | room {row['room']} | {row['reason']} | "
                  f"return {episode_return:.3f} | {row['game_seconds']:.1f}s"
                  + (f" | depth {row['depth']:.0f} px, {row['biome']}" if row["depth"] != "" else ""), flush=True)
    except KeyboardInterrupt:
        print("Evaluation interrupted.", flush=True)
        status = 130
    finally:
        env.close()
        if output:
            output.close()
        if results:
            successes = sum(row["is_success"] for row in results)
            mean_return = sum(row["return"] for row in results) / len(results)
            print(f"{len(results)} completed room attempts: {successes / len(results):.1%} success, "
                  f"mean return {mean_return:.3f}.", flush=True)
    return status
