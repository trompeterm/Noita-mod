"""Games that don't wait for each other (training/games.py), on the toy env."""
import argparse
import json
import os
import threading
import time

import numpy as np
import pytest

pytest.importorskip("stable_baselines3")

from noita_rl import train  # noqa: E402
from noita_rl.agents import make_agent  # noqa: E402
from noita_rl.training import games  # noqa: E402


@pytest.fixture(scope="module")
def pool():
    pool = games.GamePool("toy", {"layouts": ["flat"], "time_limit_s": 1.0}, 3)
    yield pool
    pool.close()


def agent_for(pool):
    return make_agent("ppo", pool.observation_space, pool.action_space, {"batch_size": 32, "n_steps": 32}, 0)


def test_steps_come_from_the_current_policy(pool):
    import torch

    model = agent_for(pool).model
    for _ in range(2):  # and again after the weights changed
        used = games.fill_buffer(model, pool.collect(games.policy_blob(model.policy, model.gamma), 200))
        assert used >= 192 and used % 32 == 0
        buffer = model.rollout_buffer
        with torch.no_grad():
            values, log_probs, _ = model.policy.evaluate_actions(
                torch.as_tensor(buffer.observations[:, 0]), torch.as_tensor(buffer.actions[:, 0, 0]))
        np.testing.assert_allclose(log_probs, buffer.log_probs[:, 0], atol=1e-4)
        np.testing.assert_allclose(values[:, 0], buffer.values[:, 0], atol=1e-4)
        with torch.no_grad():
            for parameter in model.policy.parameters():
                parameter.add_(0.05)


def test_a_frozen_game_holds_up_an_update_only_once(pool):
    model = agent_for(pool).model
    blob = games.policy_blob(model.policy, model.gamma)
    pool.collect(blob, 200)

    ours, theirs = games.mp.Pipe()  # it takes the policy and plays a chunk, then nothing
    pool._games[ours] = {"ready": True, "playing": None, "chunks": []}
    threading.Thread(target=theirs.recv, daemon=True).start()
    try:
        theirs.send(("steps", pool._version + 1, chunk([1.0], [1.0], [0.0], 0.0)))
        missed = pool.missed
        assert len(pool.collect(blob, 200)) == 4
        started = time.monotonic()
        assert len(pool.collect(blob, 200)) == 3
        assert pool.missed == missed + 1 and time.monotonic() - started < games.FLUSH_S
    finally:
        pool._games.pop(ours, None)


def chunk(rewards, starts, values, next_value):
    n = len(rewards)
    f = lambda x: np.asarray(x, dtype=np.float32)  # noqa: E731
    return {"obs": np.zeros((n, 132), np.float32), "actions": np.zeros(n, np.float32), "rewards": f(rewards),
            "starts": f(starts), "values": f(values), "log_probs": np.zeros(n, np.float32),
            "next_value": next_value, "episodes": []}


def test_advantages_match_sb3_with_one_env_per_game(pool):
    import torch
    from stable_baselines3.common.buffers import RolloutBuffer

    model, rng = agent_for(pool).model, np.random.default_rng(0)
    rewards, values = rng.normal(size=(2, 32)), rng.normal(size=(2, 32))
    starts, next_values, dones = rng.random((2, 32)) < 0.2, [0.7, 0.0], [False, True]
    expected = RolloutBuffer(32, model.observation_space, model.action_space, gamma=model.gamma,
                             gae_lambda=model.gae_lambda, n_envs=2)
    for t in range(32):
        expected.add(np.zeros((2, 132)), np.zeros((2, 1)), rewards[:, t], starts[:, t],
                     torch.tensor(values[:, t]), torch.zeros(2))
    expected.compute_returns_and_advantage(torch.tensor(next_values), np.array(dones))
    # Two chunks per game: the first chunk's next_value must not count.
    parts = [[chunk(rewards[g, :20], starts[g, :20], values[g, :20], 99.0),
              chunk(rewards[g, 20:], starts[g, 20:], values[g, 20:], next_values[g])] for g in range(2)]
    assert games.fill_buffer(model, parts) == 64
    np.testing.assert_allclose(model.rollout_buffer.advantages[:, 0], expected.advantages.T.ravel(), atol=1e-5)


def test_train_with_a_game_from_elsewhere_and_resume(tmp_path, monkeypatch):
    monkeypatch.setenv(games.KEY_VARIABLE, "test-key")

    def run(name, *extra):
        parser = argparse.ArgumentParser()
        train.add_arguments(parser)
        return train.run(parser.parse_args(["--env", "toy", "--steps", "400", "--checkpoint-every", "200", "--quiet",
                                            "--async-games", "--num-envs", "2", "--output", str(tmp_path / name),
                                            "--set", "agent_params.n_steps=64", "--set", "agent_params.batch_size=32",
                                            "--set", "env_params.time_limit_s=1.0", *extra]))

    remote = games.start_games(("127.0.0.1", 28631), "test-key", 1)
    assert run("first", "--local-envs", "1", "--port", "28631") == 0
    remote[0].join(20)
    assert not remote[0].is_alive()  # it stops with the trainer
    saved = json.loads((tmp_path / "first" / "latest" / "agent.json").read_text())
    assert saved["steps_done"] >= 400 and (tmp_path / "first" / "checkpoints").is_dir()
    rows = (tmp_path / "first" / "episodes.csv").read_text().splitlines()
    assert len(rows) > 3
    assert run("second", "--resume", str(tmp_path / "first")) == 0
    again = json.loads((tmp_path / "second" / "latest" / "agent.json").read_text())
    assert again["steps_done"] >= saved["steps_done"] + 400
    assert os.environ[games.KEY_VARIABLE] == "test-key"
