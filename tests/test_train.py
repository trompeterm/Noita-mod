import argparse
import json

import gymnasium as gym
import numpy as np
import pytest

from noita_rl import env as env_module
from noita_rl import train

sb3 = pytest.importorskip("stable_baselines3")


class FakeCourse(gym.Env):
    observation_space = gym.spaces.Box(-np.inf, np.inf, (86,), dtype=np.float32)
    action_space = gym.spaces.Discrete(6)
    instances = []
    fail = False
    finish = True

    def __init__(self, settings):
        self.room = 1
        self.resets = 0
        self.closed = False
        self.instances.append(self)

    def reset(self, *, seed=None, options=None):
        super().reset(seed=seed)
        self.resets += 1
        self.steps = 0
        return np.zeros(86, dtype=np.float32), {}

    def step(self, action):
        if self.fail:
            raise RuntimeError("Lost telemetry")
        self.steps += 1
        done = self.finish and self.steps == 3
        return np.zeros(86, dtype=np.float32), 1.0, done, False, {
            "episode_id": self.resets, "is_success": done,
            "reason": "success" if done else "none", "room": self.room,
            "steps": self.steps * 4, "episode_return": float(self.steps),
            "room_count": 1, "course_complete": done, "completed_courses": self.resets if done else 0,
        }

    def close(self):
        self.closed = True


def arguments(output, *extra):
    parser = argparse.ArgumentParser()
    train.add_arguments(parser)
    return parser.parse_args([
        "--steps", "16", "--rollout-steps", "8", "--batch-size", "4", "--epochs", "1",
        "--checkpoint-every", "8", "--output", str(output), *extra,
    ])


def test_real_ppo_trains_saves_logs_and_resumes(tmp_path, monkeypatch):
    monkeypatch.setattr(env_module, "NoitaRLEnv", FakeCourse)
    output = tmp_path / "first"
    assert train.run(arguments(output)) == 0
    assert FakeCourse.instances[-1].closed
    assert (output / "checkpoint_8.zip").is_file()
    assert (output / "latest.zip").is_file()
    assert "is_success" in (output / "episodes.monitor.csv").read_text()
    assert "course/success_rate_100" in (output / "progress.csv").read_text()
    assert len(json.loads((output / "config.json").read_text())["actions"]) == 6
    model = sb3.PPO.load(output / "latest.zip", device="cpu")
    assert model.num_timesteps == 16 and model._n_updates == 2
    resumed = tmp_path / "resumed"
    assert train.run(arguments(resumed, "--resume", str(output / "latest.zip"))) == 0
    assert sb3.PPO.load(resumed / "latest.zip", device="cpu").num_timesteps == 32


def test_resets_between_rollouts_even_without_terminal(tmp_path, monkeypatch):
    monkeypatch.setattr(env_module, "NoitaRLEnv", FakeCourse)
    monkeypatch.setattr(FakeCourse, "finish", False)
    train.run(arguments(tmp_path / "run"))
    assert FakeCourse.instances[-1].resets == 2


def test_failure_closes_env_saves_policy_and_propagates(tmp_path, monkeypatch):
    monkeypatch.setattr(env_module, "NoitaRLEnv", FakeCourse)
    monkeypatch.setattr(FakeCourse, "fail", True)
    output = tmp_path / "failed"
    with pytest.raises(RuntimeError, match="Lost telemetry"):
        train.run(arguments(output))
    assert FakeCourse.instances[-1].closed
    assert (output / "latest.zip").is_file()


def test_refuses_to_overwrite_existing_run(tmp_path):
    with pytest.raises(FileExistsError):
        train.run(arguments(tmp_path))
