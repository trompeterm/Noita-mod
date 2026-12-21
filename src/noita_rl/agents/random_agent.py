from typing import TYPE_CHECKING, Any

import numpy as np

if TYPE_CHECKING:
    import gymnasium as gym

from noita_rl.agents.base import Agent
from noita_rl.agents.registry import register_agent


@register_agent("random")
class RandomAgent(Agent):
    def __init__(
        self,
        observation_space: "gym.Space",
        action_space: "gym.Space",
        config: dict[str, Any] | None = None,
        seed: int = 0,
    ) -> None:
        super().__init__(observation_space, action_space, config, seed)
        self.rng = np.random.default_rng(seed)

    def act(self, _obs: np.ndarray, *, explore: bool = True) -> np.ndarray | int:
        del explore
        if hasattr(self.action_space, "n"):
            return int(self.rng.integers(self.action_space.n))
        return self.action_space.sample()
