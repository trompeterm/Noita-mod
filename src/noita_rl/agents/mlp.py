"""The policy and value networks (tanh MLPs, Stable-Baselines3's MlpPolicy) in plain NumPy:
for a single observation, 40 times faster than through PyTorch and SB3."""

from __future__ import annotations

import numpy as np

Layers = list[tuple[np.ndarray, np.ndarray]]  # (weight, bias) of each layer


def modules(policy) -> tuple[list, list]:
    """The linear layers of an SB3 policy's actor and critic, which share nothing."""
    mlp = policy.mlp_extractor
    return [*mlp.policy_net[::2], policy.action_net], [*mlp.value_net[::2], policy.value_net]


def actor_critic(policy) -> tuple[Layers, Layers]:
    """Their weights: views, so they follow the optimizer."""
    actor, critic = ([(m.weight.detach().numpy(), m.bias.detach().numpy()) for m in net] for net in modules(policy))
    return actor, critic


def forward(net, x: np.ndarray) -> list[np.ndarray]:
    """The input of every layer, then the output of the last one."""
    values = [x]
    for i, (weight, bias) in enumerate(net):
        x = x @ weight.T
        x += bias
        if i < len(net) - 1:
            np.tanh(x, out=x)
        values.append(x)
    return values


def log_softmax(logits: np.ndarray) -> np.ndarray:
    logits = logits - logits.max(axis=1, keepdims=True)
    return logits - np.log(np.exp(logits).sum(axis=1, keepdims=True))
