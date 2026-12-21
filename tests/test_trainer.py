import json
from pathlib import Path

import gymnasium as gym
import numpy as np

from noita_rl.agents.random_agent import RandomAgent
from noita_rl.training.trainer import Trainer


class Stopped(gym.Env):
    observation_space = gym.spaces.Box(-np.inf, np.inf, (4,), dtype=np.float32)
    action_space = gym.spaces.Discrete(2)

    def __init__(self, output: Path) -> None:
        super().__init__()
        self.output = output
        self.total = 0
        self.closed = False
        self.saved_before_close = False

    def reset(self, *, seed=None, options=None):
        super().reset(seed=seed)
        return np.zeros(4, dtype=np.float32), {}

    def step(self, action):
        self.total += 1
        if self.total == 40:
            raise KeyboardInterrupt
        return np.zeros(4, dtype=np.float32), 0.0, False, False, {}

    def close(self):
        self.saved_before_close = (self.output / "latest").exists()
        self.closed = True


def test_a_stopped_run_saves_its_step_count_before_closing_the_env(tmp_path):
    env = Stopped(tmp_path / "run")
    agent = RandomAgent(env.observation_space, env.action_space)
    assert Trainer(agent, env, tmp_path / "run", steps=1000, quiet=True).run() == 130
    assert env.closed and env.saved_before_close
    saved = json.loads((tmp_path / "run" / "latest" / "agent.json").read_text(encoding="utf-8"))
    assert saved["steps_done"] == agent.steps_done == 39
