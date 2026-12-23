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
    parser.add_argument("--record", action=argparse.BooleanOptionalAction, default=None,
                        help="Save MP4 clips per episode when the environment supports capture (default: on)")
    parser.add_argument("--output-dir", type=Path, help="Directory for videos (default: outputs/evaluate/<run>-<time>)")
    parser.add_argument("--no-mlflow", action="store_true", help="Do not log this evaluation to MLflow")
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
    record = args.record
    if record is not False and env_name in ("noita-headless", "noita-world"):
        env_params["overlay"] = True

    env = make_env(env_name, env_params)
    from noita_rl.video import EpisodeRecorder, can_record, capture_frame, default_output_dir

    do_record = record if record is not None else can_record(env)
    if record and not can_record(env):
        print("Recording requested but this environment has no video capture (e.g. toy); continuing without video.",
              flush=True)
        do_record = False
    recorder = None
    video_dir = None
    if do_record:
        video_dir = args.output_dir or default_output_dir("evaluate", Path(checkpoint).name)
        try:
            recorder = EpisodeRecorder(video_dir / "videos")
            print(f"Recording episodes to {video_dir / 'videos'}", flush=True)
        except ImportError:
            print("Install imageio for recording: uv sync --extra training", flush=True)
            do_record = False

    tracker = None
    if not args.no_mlflow:
        from noita_rl.tracking import start_evaluation_run

        tracker = start_evaluation_run(checkpoint, env_name, config)

    results = []
    output = None
    status = 0
    try:
        agent = load_agent(checkpoint, env.observation_space, env.action_space)
        if args.output:
            output = args.output.open("x", newline="", encoding="utf-8")
        fields = ["episode", "room", "reason", "is_success", "return", "game_seconds"]
        writer = csv.DictWriter(output, fieldnames=fields) if output else None
        if writer:
            writer.writeheader()
        print(f"Watching {agent.name} from {checkpoint} on {env_name}; no learning. "
              "Ctrl+C stops and releases controls.", flush=True)
        for episode in range(1, args.episodes + 1):
            obs, info = env.reset(options={"room": args.room} if args.room else None)
            if recorder:
                recorder.start_episode(episode, info)
                recorder.add_frame(capture_frame(env))
            episode_return = 0.0
            while True:
                obs, reward, terminated, truncated, info = env.step(agent.act(obs, explore=args.stochastic))
                episode_return += reward
                if recorder:
                    recorder.add_frame(capture_frame(env))
                if terminated or truncated:
                    break
            if recorder:
                video_path = recorder.close_episode()
                if video_path:
                    info["video"] = str(video_path)
            row = dict(episode=episode, room=info["room"], reason=info["reason"],
                       is_success=bool(info["is_success"]),
                       **{"return": episode_return, "game_seconds": info["steps"] / 60})
            results.append(row)
            if writer:
                writer.writerow(row)
                output.flush()
            print(f"Attempt {episode}/{args.episodes} | room {row['room']} | {row['reason']} | "
                  f"return {episode_return:.3f} | {row['game_seconds']:.1f}s", flush=True)
    except KeyboardInterrupt:
        print("Evaluation interrupted.", flush=True)
        status = 130
    finally:
        env.close()
        if output:
            output.close()
        if tracker:
            if results:
                tracker.finish_evaluation(results, video_dir=video_dir)
            else:
                tracker.close()
        if results:
            successes = sum(row["is_success"] for row in results)
            mean_return = sum(row["return"] for row in results) / len(results)
            print(f"{len(results)} completed room attempts: {successes / len(results):.1%} success, "
                  f"mean return {mean_return:.3f}.", flush=True)
    return status
