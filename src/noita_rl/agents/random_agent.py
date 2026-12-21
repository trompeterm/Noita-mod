from __future__ import annotations

import numpy as np

from noita_rl.agents.base import Agent
from noita_rl.agents.registry import register_agent


@register_agent("random")
class RandomAgent(Agent):
    def __init__(self, observation_space, action_space, config=None, seed=0):
        super().__init__(observation_space, action_space, config, seed)
        self.rng = np.random.default_rng(seed)

    def act(self, obs, explore=True):
        return int(self.rng.integers(self.action_space.n))
