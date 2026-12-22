"""Stable-Baselines3's PPO update (PPO.train) with the gradients worked out by hand.

For a network this small, most of SB3's update is PyTorch's bookkeeping, and every game stands
still meanwhile. Same math, same minibatches, same optimizer and its state: the weights differ
from SB3's only by float32 rounding (tests/test_fast_ppo.py).
"""

from __future__ import annotations

import numpy as np

from noita_rl.agents.mlp import actor_critic, forward, log_softmax, modules


def _backward(net, grads, values, gradient) -> None:
    """Fill grads, given the loss's gradient at the network's output."""
    for i in range(len(net) - 1, -1, -1):
        np.matmul(gradient.T, values[i], out=grads[i][0])
        np.sum(gradient, axis=0, out=grads[i][1])
        if i:
            gradient = gradient @ net[i][0]
            gradient *= 1 - values[i] * values[i]


def train(model) -> None:
    import torch
    from stable_baselines3.common.utils import explained_variance

    policy, optimizer, buffer = model.policy, model.policy.optimizer, model.rollout_buffer
    policy.set_training_mode(True)
    model._update_learning_rate(optimizer)
    clip = model.clip_range(model._current_progress_remaining)
    for group in optimizer.param_groups:
        group["fused"] = True  # one pass in C++ over all parameters
    parameters = list(policy.parameters())
    for p in parameters:
        p.grad = torch.empty_like(p)
    all_grads = [p.grad.numpy().reshape(-1) for p in parameters]
    actor, critic = actor_critic(policy)
    actor_grads, critic_grads = ([(m.weight.grad.numpy(), m.bias.grad.numpy()) for m in net] for net in modules(policy))

    size, obs = buffer.buffer_size, buffer.observations[:, 0]  # training.games.fill_buffer: one env
    actions, advantages, returns, old_log_probs = (
        a.ravel() for a in (buffer.actions.astype(np.int64), buffer.advantages, buffer.returns, buffer.log_probs))
    logs = []
    for _ in range(model.n_epochs):
        kls = []
        order = np.random.permutation(size)
        for start in range(0, size, model.batch_size):
            batch = order[start:start + model.batch_size]
            n, action, advantage = len(batch), actions[batch], advantages[batch]
            if model.normalize_advantage and n > 1:
                advantage = (advantage - advantage.mean()) / (advantage.std(ddof=1) + 1e-8)
            x, rows = obs[batch], np.arange(n)
            hidden, critic_hidden = forward(actor, x), forward(critic, x)

            log_p = log_softmax(hidden[-1])
            p = np.exp(log_p)
            entropy = -(p * log_p).sum(axis=1, keepdims=True)
            log_ratio = log_p[rows, action] - old_log_probs[batch]
            ratio = np.exp(log_ratio)
            surrogate, clipped = advantage * ratio, advantage * np.clip(ratio, 1 - clip, 1 + clip)
            # d(policy loss)/d(log probability): 0 where the clipped objective is the smaller one.
            inside = np.abs(ratio - 1) <= clip
            slope = np.where(inside | (surrogate < clipped), -surrogate / n, 0)
            gradient = p * (model.ent_coef / n * (log_p + entropy) - slope[:, None])
            gradient[rows, action] += slope
            _backward(actor, actor_grads, hidden, gradient)

            error = critic_hidden[-1][:, 0] - returns[batch]
            _backward(critic, critic_grads, critic_hidden, (model.vf_coef * 2 / n * error)[:, None])

            norm = np.sqrt(sum(float(g @ g) for g in all_grads))
            scale = model.max_grad_norm / (norm + 1e-6)
            if scale < 1:
                for g in all_grads:
                    g *= scale
            optimizer.step()
            kls.append(np.mean(ratio - 1 - log_ratio))
            logs.append((-entropy.mean(), -np.minimum(surrogate, clipped).mean(), np.mean(error * error),
                         1 - inside.mean()))
        model._n_updates += 1

    entropy_loss, policy_loss, value_loss = map(float, logs[-1][:3])
    for name, value in zip(("entropy_loss", "policy_gradient_loss", "value_loss", "clip_fraction"), np.mean(logs, axis=0)):
        model.logger.record(f"train/{name}", value)
    model.logger.record("train/approx_kl", np.mean(kls))
    model.logger.record("train/loss", policy_loss + model.ent_coef * entropy_loss + model.vf_coef * value_loss)
    model.logger.record("train/explained_variance",
                        explained_variance(buffer.values.flatten(), buffer.returns.flatten()))
    model.logger.record("train/n_updates", model._n_updates, exclude="tensorboard")
    model.logger.record("train/clip_range", clip)
