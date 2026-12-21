from __future__ import annotations

from pathlib import Path

import numpy as np
import torch
import torch.nn as nn

from noita_rl.agents.base import Agent, Transition
from noita_rl.agents.params import ReinforceParams
from noita_rl.agents.registry import register_agent

WEIGHTS_FILE = "weights.pt"


def mlp(sizes: list[int]) -> nn.Sequential:
    layers: list[nn.Module] = []
    for i in range(len(sizes) - 1):
        layers.append(nn.Linear(sizes[i], sizes[i + 1]))
        if i < len(sizes) - 2:
            layers.append(nn.Tanh())
    return nn.Sequential(*layers)


@register_agent("reinforce")
class ReinforceAgent(Agent):
    Params = ReinforceParams

    def __init__(self, observation_space, action_space, config=None, seed=0):
        super().__init__(observation_space, action_space, config, seed)
        torch.manual_seed(seed)
        torch.set_num_threads(1)
        self.torch = torch
        n_obs, n_actions, hidden = observation_space.shape[0], action_space.n, self.config["hidden"]
        self.policy = mlp([n_obs, hidden, hidden, n_actions])
        self.value = mlp([n_obs, hidden, hidden, 1])
        self.optimizer = torch.optim.Adam(
            [*self.policy.parameters(), *self.value.parameters()], lr=self.config["learning_rate"]
        )
        self.generator = torch.Generator().manual_seed(seed)
        self._episodes: dict[int, list[Transition]] = {}
        self.finished: list[list[Transition]] = []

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
        episode = self._episodes.setdefault(transition.env_id, [])
        episode.append(transition)
        if transition.done:
            self.finished.append(episode)
            self._episodes[transition.env_id] = []

    def ready_to_update(self):
        return len(self.finished) >= self.config["episodes_per_update"]

    def update(self):
        torch, gamma = self.torch, self.config["gamma"]
        observations, actions, returns = [], [], []
        for episode in self.finished:
            future = 0.0
            for t in reversed(episode):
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
        loss = (
            policy_loss
            + self.config["value_coef"] * value_loss
            - self.config["entropy_coef"] * entropy
        )
        self.optimizer.zero_grad()
        loss.backward()
        self.optimizer.step()
        n_actions = self.action_space.n
        counts = torch.bincount(act, minlength=n_actions).float()
        total = counts.sum().clamp(min=1.0)
        metrics = {
            "policy_loss": policy_loss.item(),
            "value_loss": value_loss.item(),
            "entropy": entropy.item(),
            "batch_steps": float(len(ret)),
        }
        for i in range(n_actions):
            metrics[f"action/{i}"] = (counts[i] / total).item()
        return metrics

    def save_weights(self, directory: Path):
        self.torch.save(
            {
                "policy": self.policy.state_dict(),
                "value": self.value.state_dict(),
                "optimizer": self.optimizer.state_dict(),
            },
            Path(directory) / WEIGHTS_FILE,
        )

    def load_weights(self, directory: Path):
        state = self.torch.load(Path(directory) / WEIGHTS_FILE, weights_only=True)
        self.policy.load_state_dict(state["policy"])
        self.value.load_state_dict(state["value"])
        self.optimizer.load_state_dict(state["optimizer"])
