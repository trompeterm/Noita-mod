"""Picks actions uniformly at random. The baseline every algorithm should beat, and the
simplest possible example of the Agent interface."""

from __future__ import annotations

import numpy as np

from noita_rl.agents.base import Agent
from noita_rl.agents.registry import register_agent


@register_agent("random")
class RandomAgent(Agent):
    """Uniformly random actions; learns nothing."""

    def __init__(self, observation_space, action_space, config=None, seed=0):
        super().__init__(observation_space, action_space, config, seed)
        self.rng = np.random.default_rng(seed)

    def act(self, obs, explore=True):
        return int(self.rng.integers(self.action_space.n))
