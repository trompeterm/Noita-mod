"""REINFORCE with a learned baseline, written from scratch in PyTorch.

This is the template for your own algorithms: copy this file, rename the class and the
registered name, and change act / observe / ready_to_update / update. The Trainer does
everything else (environment, resets, logging, checkpoints, Ctrl+C).

How it works: play whole episodes with the current policy, then push up the probability
of each action in proportion to how much better than expected the rest of that episode
went (return-to-go minus the value network's guess).
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from noita_rl.agents.base import Agent, Transition
from noita_rl.agents.registry import register_agent

WEIGHTS_FILE = "weights.pt"


def mlp(sizes: list[int]):
    import torch.nn as nn

    layers = []
    for i in range(len(sizes) - 1):
        layers.append(nn.Linear(sizes[i], sizes[i + 1]))
        if i < len(sizes) - 2:
            layers.append(nn.Tanh())
    return nn.Sequential(*layers)


@register_agent("reinforce")
class ReinforceAgent(Agent):
    """REINFORCE with a value baseline (from scratch, PyTorch). Template for new algorithms."""

    defaults = {
        "learning_rate": 1e-3,
        "gamma": 0.99,
        "hidden": 64,
        "episodes_per_update": 4,  # update after this many finished episodes
        "entropy_coef": 0.01,      # small bonus that keeps the policy exploring
        "value_coef": 0.5,
    }
    test_overrides = {"episodes_per_update": 1}

    def __init__(self, observation_space, action_space, config=None, seed=0):
        super().__init__(observation_space, action_space, config, seed)
        import torch

        torch.manual_seed(seed)
        torch.set_num_threads(1)
        self.torch = torch
        n_obs, n_actions, hidden = observation_space.shape[0], action_space.n, self.config["hidden"]
        self.policy = mlp([n_obs, hidden, hidden, n_actions])
        self.value = mlp([n_obs, hidden, hidden, 1])
        self.optimizer = torch.optim.Adam(
            [*self.policy.parameters(), *self.value.parameters()], lr=self.config["learning_rate"])
        self.generator = torch.Generator().manual_seed(seed)
        self.episode: list[Transition] = []    # the episode being played
        self.finished: list[list[Transition]] = []  # complete episodes waiting for update()

    def _logits(self, obs):
        return self.policy(self.torch.as_tensor(np.asarray(obs), dtype=self.torch.float32))

    def act(self, obs, explore=True):
        with self.torch.no_grad():
            logits = self._logits(obs)
        if not explore:
            return int(logits.argmax())
        probs = self.torch.softmax(logits, dim=-1)
        return int(self.torch.multinomial(probs, 1, generator=self.generator))

    def observe(self, transition):
        self.episode.append(transition)
        if transition.done:
            self.finished.append(self.episode)
            self.episode = []

    def end_episode_early(self):
        if self.episode:  # treat the cut-off part as a (truncated) episode of its own
            self.finished.append(self.episode)
            self.episode = []

    def ready_to_update(self):
        return len(self.finished) >= self.config["episodes_per_update"]

    def update(self):
        torch, gamma = self.torch, self.config["gamma"]
        observations, actions, returns = [], [], []
        for episode in self.finished:
            future = 0.0
            for t in reversed(episode):  # return-to-go: reward now + discounted future
                future = t.reward + gamma * future
                returns.append(future)
            observations += [t.obs for t in reversed(episode)]
            actions += [t.action for t in reversed(episode)]
        self.finished = []

        obs = torch.as_tensor(np.asarray(observations), dtype=torch.float32)
        act = torch.as_tensor(actions)
        ret = torch.as_tensor(returns, dtype=torch.float32)
        values = self.value(obs).squeeze(-1)
        advantage = ret - values.detach()
        if len(advantage) > 1:
            advantage = (advantage - advantage.mean()) / (advantage.std() + 1e-8)
        dist = torch.distributions.Categorical(logits=self.policy(obs))
        policy_loss = -(dist.log_prob(act) * advantage).mean()
        value_loss = ((ret - values) ** 2).mean()
        entropy = dist.entropy().mean()
        loss = policy_loss + self.config["value_coef"] * value_loss - self.config["entropy_coef"] * entropy
        self.optimizer.zero_grad()
        loss.backward()
        self.optimizer.step()
        return {"policy_loss": policy_loss.item(), "value_loss": value_loss.item(),
                "entropy": entropy.item(), "batch_steps": float(len(ret))}

    def save_weights(self, directory: Path):
        self.torch.save({"policy": self.policy.state_dict(), "value": self.value.state_dict(),
                         "optimizer": self.optimizer.state_dict()}, Path(directory) / WEIGHTS_FILE)

    def load_weights(self, directory: Path):
        from noita_rl.agents.base import grow_inputs

        state = self.torch.load(Path(directory) / WEIGHTS_FILE, weights_only=True)
        policy, grown = grow_inputs(state["policy"], self.policy.state_dict())
        value, grown_value = grow_inputs(state["value"], self.value.state_dict())
        self.policy.load_state_dict(policy)
        self.value.load_state_dict(value)
        if not (grown or grown_value):  # Adam's saved moments only fit unchanged layers
            self.optimizer.load_state_dict(state["optimizer"])
