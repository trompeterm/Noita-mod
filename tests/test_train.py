import argparse
import json

import gymnasium as gym
import numpy as np
import pytest

from noita_rl import env as env_module
from noita_rl import train

sb3 = pytest.importorskip("stable_baselines3")


class FakeCourse(gym.Env):
    """Stands in for the live game: real time, one room, an episode every 3 steps."""

    observation_space = gym.spaces.Box(-np.inf, np.inf, (86,), dtype=np.float32)
    action_space = gym.spaces.Discrete(6)
    realtime = True
    instances = []
    fail = False
    finish = True

    def __init__(self, settings=None, room=1):
        self.settings = settings
        self.room = room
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


@pytest.fixture(autouse=True)
def fake_game(monkeypatch):
    monkeypatch.setattr(env_module, "NoitaRLEnv", FakeCourse)
    FakeCourse.instances.clear()


def arguments(output, *extra):
    parser = argparse.ArgumentParser()
    train.add_arguments(parser)
    return parser.parse_args([
        "--steps", "16", "--checkpoint-every", "8", "--output", str(output), "--quiet",
        "--set", "agent_params.n_steps=8", "--set", "agent_params.batch_size=4",
        "--set", "agent_params.n_epochs=1", *extra,
    ])


def test_ppo_on_the_game_trains_saves_logs_and_resumes(tmp_path):
    output = tmp_path / "first"
    assert train.run(arguments(output, "--action-repeat", "6")) == 0
    assert FakeCourse.instances[-1].closed
    assert FakeCourse.instances[-1].settings.action_repeat == 6
    assert (output / "checkpoints" / "step_000000008" / "model.zip").is_file()
    assert (output / "latest" / "agent.json").is_file()
    assert "True" in (output / "episodes.csv").read_text()  # episodes logged with success
    config = json.loads((output / "config.json").read_text())
    assert config["agent"] == "ppo" and config["env"] == "noita" and config["agent_params"]["n_steps"] == 8
    model = sb3.PPO.load(output / "latest" / "model.zip", device="cpu")
    assert model.num_timesteps == 16 and model._n_updates == 2
    resumed = tmp_path / "resumed"
    assert train.run(arguments(resumed, "--resume", str(output))) == 0
    assert sb3.PPO.load(resumed / "latest" / "model.zip", device="cpu").num_timesteps == 32


def test_resumes_an_old_ppo_zip(tmp_path):
    old = tmp_path / "old.zip"
    sb3.PPO("MlpPolicy", FakeCourse(), n_steps=8, batch_size=4).save(old)
    assert train.run(arguments(tmp_path / "run", "--resume", str(old))) == 0
    assert sb3.PPO.load(tmp_path / "run" / "latest" / "model.zip").num_timesteps == 16


def test_resets_between_rollouts_even_without_terminal(tmp_path, monkeypatch):
    monkeypatch.setattr(FakeCourse, "finish", False)
    train.run(arguments(tmp_path / "run"))
    assert FakeCourse.instances[-1].resets == 2


def test_failure_closes_env_saves_agent_and_propagates(tmp_path, monkeypatch):
    monkeypatch.setattr(FakeCourse, "fail", True)
    output = tmp_path / "failed"
    with pytest.raises(RuntimeError, match="Lost telemetry"):
        train.run(arguments(output))
    assert FakeCourse.instances[-1].closed
    assert (output / "latest" / "agent.json").is_file()


def test_refuses_to_overwrite_existing_run(tmp_path):
    with pytest.raises(FileExistsError):
        train.run(arguments(tmp_path))


def test_typo_in_a_parameter_fails_before_anything_starts(tmp_path):
    with pytest.raises(ValueError, match="learnig_rate"):
        train.run(arguments(tmp_path / "run", "--set", "agent_params.learnig_rate=0.1"))
    assert not (tmp_path / "run").exists() and not FakeCourse.instances


def test_any_agent_on_the_toy_env_from_the_command_line(tmp_path):
    parser = argparse.ArgumentParser()
    train.add_arguments(parser)
    args = parser.parse_args(["--agent", "reinforce", "--env", "toy", "--steps", "300", "--quiet",
                              "--output", str(tmp_path / "toy"), "--set", "env_params.layouts=['flat']"])
    assert train.run(args) == 0
    config = json.loads((tmp_path / "toy" / "config.json").read_text())
    assert config["agent"] == "reinforce" and config["env_params"] == {"layouts": ["flat"]}
    assert not FakeCourse.instances  # the game was never touched


def test_a_stopped_ppo_run_saves_its_step_count_before_closing_the_env(tmp_path, monkeypatch):
    from noita_rl.agents import make_agent
    from noita_rl.training.trainer import Trainer

    class Stopped(FakeCourse):
        realtime = False
        total = 0

        def step(self, action):
            self.total += 1
            if self.total == 40:
                raise KeyboardInterrupt  # what SIGTERM and Ctrl+C turn into
            return super().step(action)

        def close(self):
            self.saved_before_close = (tmp_path / "run" / "latest").exists()
            super().close()

    env = Stopped()
    agent = make_agent("ppo", env.observation_space, env.action_space, {"n_steps": 16, "batch_size": 16}, 0)
    assert Trainer(agent, env, tmp_path / "run", steps=1000, quiet=True).run() == 130
    assert env.closed and env.saved_before_close
    saved = json.loads((tmp_path / "run" / "latest" / "agent.json").read_text(encoding="utf-8"))
    assert saved["steps_done"] == agent.steps_done == 39
