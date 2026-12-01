"""Library algorithms from Stable-Baselines3 (PPO, A2C, DQN) as Agents.

SB3 runs its own training loop, so these agents set owns_loop = True and hand learn()
to SB3. A callback feeds episodes, metrics and checkpoints back to the Trainer, and on
a real-time env (Noita) resets the room between rollouts, because the game kept running
while SB3 was updating the policy.

To add another SB3 algorithm, subclass SB3Agent, set `algorithm` and `defaults`, and
register it. Requires: uv sync --extra training
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import gymnasium as gym
import numpy as np

from noita_rl.agents.base import Agent
from noita_rl.agents.registry import register_agent

MODEL_FILE = "model.zip"


class _SpacesOnly(gym.Env):
    """SB3 builds its networks from an env; this one only carries the spaces."""

    def __init__(self, observation_space, action_space):
        self.observation_space = observation_space
        self.action_space = action_space

    def reset(self, *, seed=None, options=None):
        raise RuntimeError("Placeholder env: call learn(env, ...) with a real environment")

    def step(self, action):
        raise RuntimeError("Placeholder env: call learn(env, ...) with a real environment")


def _sb3(name: str):
    try:
        import stable_baselines3
        import torch
    except ImportError as error:
        raise RuntimeError("Install training dependencies with: uv sync --extra training") from error
    torch.set_num_threads(1)  # a small MLP on one live game: CPU overhead matters, not batching
    return getattr(stable_baselines3, name)


class SB3Agent(Agent):
    owns_loop = True
    #: Name of the Stable-Baselines3 class, e.g. "PPO".
    algorithm: str = ""
    #: On-policy algorithms collect rollouts, then update; reset the live room in between.
    on_policy: bool = True

    def __init__(self, observation_space, action_space, config=None, seed=0):
        super().__init__(observation_space, action_space, config, seed)
        params = dict(self.config)
        net_arch = params.pop("net_arch")
        cls = _sb3(self.algorithm)
        self.model = cls(
            "MlpPolicy", _SpacesOnly(observation_space, action_space), seed=seed, device="cpu",
            policy_kwargs={"net_arch": list(net_arch)}, verbose=0, **params,
        )

    def act(self, obs, explore=True):
        action, _ = self.model.predict(obs, deterministic=not explore)
        return int(action)

    def learn(self, env, steps, trainer):
        from stable_baselines3.common.logger import configure

        self.model.set_env(env)
        self.model.set_logger(configure(str(trainer.output / "sb3"), ["csv"]))
        callback = _trainer_callback(trainer, reset_between_rollouts=self.on_policy and trainer.realtime)
        try:
            self.model.learn(steps, callback=callback, reset_num_timesteps=self.steps_done == 0)
        finally:  # also on errors and Ctrl+C, so the saved step count matches the weights
            self.steps_done = int(self.model.num_timesteps)

    def save_weights(self, directory: Path) -> None:
        self.model.save(Path(directory) / MODEL_FILE)

    def load_weights(self, directory: Path) -> None:
        self.load_zip(Path(directory) / MODEL_FILE)

    def load_zip(self, path: Path) -> None:
        cls = _sb3(self.algorithm)
        try:
            self.model = cls.load(path, env=_SpacesOnly(self.observation_space, self.action_space), device="cpu")
        except ValueError as error:
            if "space" not in str(error).lower():
                raise
            self._load_older_observation(cls, path)
        self.steps_done = int(self.model.num_timesteps)

    def _load_older_observation(self, cls, path: Path) -> None:
        """A checkpoint from before new sensors were added: keep the freshly built model (new
        observation size) and copy the old weights in, new inputs starting at weight 0."""
        from noita_rl.agents.base import grow_inputs

        old = cls.load(path, device="cpu")
        merged, grown = grow_inputs(old.policy.state_dict(), self.model.policy.state_dict())
        self.model.policy.load_state_dict(merged)
        self.model.num_timesteps = old.num_timesteps
        self.model._n_updates = getattr(old, "_n_updates", 0)
        old_size = old.observation_space.shape[0]
        new_size = self.observation_space.shape[0]
        print(f"Checkpoint expects {old_size} sensor values, the env gives {new_size}: kept all trained "
              f"weights, the {new_size - old_size} new input(s) start at weight 0 ({len(grown)} layers grown; "
              "optimizer state restarts).", flush=True)


def _trainer_callback(trainer, reset_between_rollouts: bool):
    """An SB3 callback that reports to the Trainer (built here because SB3 is optional)."""
    from stable_baselines3.common.callbacks import BaseCallback

    class TrainerCallback(BaseCallback):
        def __init__(self):
            super().__init__()
            self.first_rollout = True
            self.returns = None
            self.lengths = None

        def _on_training_start(self):
            n = self.training_env.num_envs
            self.returns, self.lengths = np.zeros(n), np.zeros(n, dtype=int)

        def _on_rollout_start(self):
            if reset_between_rollouts and not self.first_rollout:
                # SB3 keeps the next observation on the model. Refresh both together after
                # the update: Noita ran while PPO was computing. The previous rollout
                # already bootstrapped its unfinished trajectory.
                self.model._last_obs = self.training_env.reset()
                self.model._last_episode_starts = np.ones(self.training_env.num_envs, dtype=bool)
                self.returns[:], self.lengths[:] = 0, 0
            self.first_rollout = False

        def _on_step(self) -> bool:
            rewards, dones, infos = self.locals["rewards"], self.locals["dones"], self.locals["infos"]
            self.returns += rewards
            self.lengths += 1
            for i, done in enumerate(dones):
                if done:
                    trainer.record_episode(infos[i], float(self.returns[i]), int(self.lengths[i]),
                                           self.num_timesteps)
                    self.returns[i], self.lengths[i] = 0, 0
            trainer.maybe_checkpoint(self.num_timesteps)
            return True

        def _on_rollout_end(self):
            values = self.model.logger.name_to_value
            if values:
                trainer.log_metrics(self.num_timesteps, dict(values))

    return TrainerCallback()


NET = (64, 64)


@register_agent("ppo")
class PPOAgent(SB3Agent):
    """Proximal Policy Optimization (Stable-Baselines3). Solid default for discrete actions."""

    algorithm = "PPO"
    defaults: dict[str, Any] = {
        "n_steps": 512, "batch_size": 64, "n_epochs": 5, "learning_rate": 3e-4,
        "gamma": 0.99, "gae_lambda": 0.95, "clip_range": 0.2, "ent_coef": 0.01, "net_arch": NET,
    }
    test_overrides = {"n_steps": 32, "batch_size": 16, "n_epochs": 1}


@register_agent("a2c")
class A2CAgent(SB3Agent):
    """Advantage Actor-Critic (Stable-Baselines3). Frequent small updates."""

    algorithm = "A2C"
    defaults: dict[str, Any] = {
        "n_steps": 16, "learning_rate": 7e-4, "gamma": 0.99, "gae_lambda": 1.0,
        "ent_coef": 0.01, "net_arch": NET,
    }
    test_overrides = {"n_steps": 8}


@register_agent("dqn")
class DQNAgent(SB3Agent):
    """Deep Q-Network (Stable-Baselines3). Off-policy: learns from a replay buffer."""

    algorithm = "DQN"
    on_policy = False  # updates are tiny and frequent; no need to reset the room for them
    defaults: dict[str, Any] = {
        "learning_rate": 1e-3, "buffer_size": 50_000, "learning_starts": 1_000, "batch_size": 64,
        "train_freq": 4, "target_update_interval": 1_000, "exploration_fraction": 0.2,
        "exploration_final_eps": 0.05, "gamma": 0.99, "net_arch": NET,
    }
    test_overrides = {"learning_starts": 16, "batch_size": 8, "buffer_size": 500}
