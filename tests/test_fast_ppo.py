"""The hand-written network and PPO update must match Stable-Baselines3's."""
import copy

import numpy as np
import pytest

pytest.importorskip("stable_baselines3")

import gymnasium as gym  # noqa: E402
import torch  # noqa: E402
from stable_baselines3.common.logger import configure  # noqa: E402

from noita_rl.agents import fast_ppo, make_agent  # noqa: E402
from noita_rl.agents.mlp import actor_critic, forward, log_softmax  # noqa: E402
from noita_rl.training import games  # noqa: E402

OBS, ACTIONS = gym.spaces.Box(-np.inf, np.inf, (132,), np.float32), gym.spaces.Discrete(54)


def make_model():
    model = make_agent("ppo", OBS, ACTIONS, {"net_arch": [128, 128], "batch_size": 128, "n_steps": 128}, 0).model
    model.set_logger(configure(None, []))
    return model


def experience(model, rng, steps: int) -> list[list[dict]]:
    obs = rng.normal(size=(steps, 132)).astype(np.float32)
    actor, critic = actor_critic(model.policy)
    log_probs = log_softmax(forward(actor, obs)[-1])
    actions = np.array([rng.choice(54, p=np.exp(row.astype(float)) / np.exp(row.astype(float)).sum()) for row in log_probs])
    return [[{"obs": obs, "actions": actions.astype(np.float32), "values": forward(critic, obs)[-1][:, 0],
              "rewards": (actions % 5 - 2 + obs[:, 0]).astype(np.float32), "log_probs": log_probs[range(steps), actions],
              "starts": (rng.random(steps) < 0.05).astype(np.float32), "next_value": 0.3, "episodes": []}]]


def test_update_matches_sb3():
    theirs, rng = make_model(), np.random.default_rng(0)
    ours = make_model()
    start = [p.detach().clone() for p in theirs.policy.parameters()]
    for update in range(4):
        chunks = experience(theirs, rng, 1000)
        for model, train in ((theirs, theirs.train), (ours, lambda: fast_ppo.train(ours))):
            games.fill_buffer(model, copy.deepcopy(chunks))
            np.random.seed(update)
            train()
        for a, b, first in zip(theirs.policy.parameters(), ours.policy.parameters(), start):
            moved = (a - first).abs().max().item()
            assert moved > 1e-3 and (a - b).abs().max().item() < 1e-3 * moved
        a, b = theirs.logger.name_to_value, ours.logger.name_to_value
        assert a.keys() == b.keys() and a["train/clip_fraction"] > 0  # so clipping is tested too
        for name in a:
            assert b[name] == pytest.approx(a[name], rel=1e-3, abs=1e-5), name
    ours.train()  # SB3 can go on with the same optimizer


def test_policy_matches_sb3():
    policy, rng = make_model().policy, np.random.default_rng(0)
    obs = rng.normal(size=(50, 132)).astype(np.float32)
    actor, critic = actor_critic(policy)
    logits = forward(actor, obs)[-1]
    with torch.no_grad():
        expected = policy.get_distribution(torch.as_tensor(obs)).distribution
        np.testing.assert_allclose(log_softmax(logits), expected.logits, atol=1e-6)
        np.testing.assert_allclose(forward(critic, obs)[-1], policy.predict_values(torch.as_tensor(obs)), atol=1e-6)


def test_actions_are_sampled_with_the_policys_probabilities():
    class Evenly:  # stands in for the random generator: every quantile once
        def __init__(self, count):
            self.values = iter((np.arange(count) + 0.5) / count)

        def random(self):
            return next(self.values)

    logits = np.random.default_rng(0).normal(size=54).astype(np.float32) * 2
    draws = Evenly(50_000)
    counts = np.bincount([games.sample(logits, draws) for _ in range(50_000)], minlength=54)
    np.testing.assert_allclose(counts / 50_000, np.exp(log_softmax(logits[None])[0]), atol=3e-5)


def test_advantages_match_sb3_when_the_last_steps_do_not_fill_a_batch():
    model = make_model()
    chunks = experience(model, np.random.default_rng(1), 1000)
    assert games.fill_buffer(model, chunks) == 896
    buffer, data = model.rollout_buffer, chunks[0][0]
    ours = buffer.advantages.copy(), buffer.returns.copy()
    buffer.compute_returns_and_advantage(torch.tensor(data["values"][896:897]), data["starts"][896:897])
    np.testing.assert_allclose(ours[0], buffer.advantages, atol=1e-5)
    np.testing.assert_allclose(ours[1], buffer.returns, atol=1e-5)
