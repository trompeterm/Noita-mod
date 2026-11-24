"""A single-game PPO trainer. Run with `noita-rl train --help`."""
from __future__ import annotations

import argparse
import json
from collections import deque
from datetime import datetime
from pathlib import Path


def positive_int(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be positive")
    return number


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--steps", type=positive_int, default=50_000, help="Additional action decisions, rounded up to whole rollouts")
    parser.add_argument("--rollout-steps", type=positive_int, default=512, help="Decisions between policy updates")
    parser.add_argument("--batch-size", type=positive_int, default=64)
    parser.add_argument("--epochs", type=positive_int, default=5)
    parser.add_argument("--action-repeat", type=positive_int, default=4, help="Target game frames per action")
    parser.add_argument("--checkpoint-every", type=positive_int, default=5_000, help="Save at the next rollout boundary after this many decisions")
    parser.add_argument("--seed", type=int, default=0, help="Policy RNG seed; does not reseed Noita")
    parser.add_argument("--output", type=Path, help="New output directory (default: runs/<timestamp>)")
    parser.add_argument("--resume", type=Path, help="Continue from a saved PPO .zip checkpoint")
    parser.set_defaults(func=run)


def run(args: argparse.Namespace) -> int:
    if args.rollout_steps < 2 or args.batch_size < 2:
        raise ValueError("rollout-steps and batch-size must be >= 2")
    if args.rollout_steps % args.batch_size:
        raise ValueError("rollout-steps must be divisible by batch-size")
    if args.resume is not None and not args.resume.is_file():
        raise FileNotFoundError(args.resume)
    try:
        import numpy as np
        import torch
        from stable_baselines3 import PPO
        from stable_baselines3.common.callbacks import BaseCallback
        from stable_baselines3.common.logger import configure
        from stable_baselines3.common.monitor import Monitor
    except ImportError as error:
        raise RuntimeError("Install training dependencies with: uv sync --extra training") from error

    from noita_rl.env import MOVEMENT_ACTIONS, NoitaRLEnv
    from noita_rl.settings import Settings

    # A small MLP on one live game benefits from low CPU overhead, not GPU batching.
    torch.set_num_threads(1)
    output = args.output or Path("runs") / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    output.mkdir(parents=True, exist_ok=False)
    config = {key: str(value) if isinstance(value, Path) else value
              for key, value in vars(args).items() if key != "func"}
    config["actions"] = MOVEMENT_ACTIONS
    (output / "config.json").write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")

    class CourseProgress(BaseCallback):
        def __init__(self):
            super().__init__()
            self.successes = deque(maxlen=100)
            self.episodes = 0
            self.next_checkpoint = 0
            self.first_rollout = True

        def _on_training_start(self):
            self.next_checkpoint = self.num_timesteps + args.checkpoint_every

        def _on_rollout_start(self):
            if not self.first_rollout:
                # SB3 stores the next observation on the model. Refresh both fields
                # together after updating weights: Noita ran while PPO was computing.
                # The previous rollout already bootstrapped its unfinished trajectory.
                self.model._last_obs = self.training_env.reset()
                self.model._last_episode_starts = np.ones(self.training_env.num_envs, dtype=bool)
            self.first_rollout = False

        def _on_step(self) -> bool:
            for info in self.locals["infos"]:
                episode = info.get("episode")
                if not isinstance(episode, dict):
                    continue
                self.episodes += 1
                self.successes.append(bool(info["is_success"]))
                rate = sum(self.successes) / len(self.successes)
                self.logger.record("course/success_rate_100", rate)
                self.logger.record("course/completion_game_seconds", info["steps"] / 60)
                self.logger.record("course/completed_courses", info["completed_courses"])
                self.logger.record("course/room", info["room"])
                print(f"Room {info['room']}/{info['room_count']} | episode {self.episodes}: "
                      f"{info['reason']} | return {episode['r']:.3f} | "
                      f"game time {info['steps'] / 60:.1f}s | success {rate:.0%} "
                      f"over last {len(self.successes)}", flush=True)
                if info["course_complete"]:
                    print(f"Course completed {info['completed_courses']} time(s); returning to room 1.", flush=True)
            return True

        def _on_rollout_end(self):
            if self.num_timesteps >= self.next_checkpoint:
                self.model.save(output / f"checkpoint_{self.num_timesteps}")
                self.next_checkpoint = self.num_timesteps + args.checkpoint_every

    settings = Settings(action_repeat=args.action_repeat)
    env = Monitor(
        NoitaRLEnv(settings=settings), str(output / "episodes"),
        info_keywords=("is_success", "reason", "room", "steps", "episode_return",
                       "room_count", "course_complete", "completed_courses"),
    )
    model = None
    status = 0
    try:
        kwargs = dict(
            n_steps=args.rollout_steps, batch_size=args.batch_size, n_epochs=args.epochs,
            learning_rate=3e-4, gamma=0.99, ent_coef=0.01,
            device="cpu", seed=args.seed, verbose=1,
        )
        if args.resume:
            model = PPO.load(args.resume, env=env, **kwargs)
        else:
            model = PPO("MlpPolicy", env, policy_kwargs={"net_arch": [64, 64]}, **kwargs)
        model.set_logger(configure(str(output), ["stdout", "csv"]))
        print(f"Training the selected course, starting at room 1; output: {output.resolve()}", flush=True)
        print("Ctrl+C saves the current policy and releases controls. Noita stays open.", flush=True)
        model.learn(args.steps, callback=CourseProgress(), reset_num_timesteps=args.resume is None)
    except KeyboardInterrupt:
        print("Training interrupted; saving current policy.", flush=True)
        status = 130
    finally:
        # Release controls even if reset/capture/training failed. Preserve learned weights
        # on ordinary exceptions too, while allowing the original exception to surface.
        try:
            env.close()
        finally:
            if model is not None:
                model.save(output / "latest")
                print(f"Saved {output / 'latest.zip'}", flush=True)
    return status


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    add_arguments(parser)
    return run(parser.parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())
