import csv
import hashlib

import gymnasium as gym
import numpy as np
import pytest

from noita_rl import env as env_module
from noita_rl.cli import build_parser
from noita_rl.evaluate import run

sb3 = pytest.importorskip("stable_baselines3")


class Course(gym.Env):
    observation_space = gym.spaces.Box(-np.inf, np.inf, (86,), dtype=np.float32)
    action_space = gym.spaces.Discrete(6)

    def __init__(self, settings=None):
        self.closed = False
        self.options = []
        self.fail = False

    def reset(self, *, seed=None, options=None):
        super().reset(seed=seed)
        self.options.append(options)
        return np.zeros(86, dtype=np.float32), {}

    def step(self, action):
        if self.fail:
            raise RuntimeError("Lost telemetry")
        assert self.action_space.contains(action)
        return np.zeros(86, dtype=np.float32), -1.0, False, True, {
            "room": 2, "reason": "timeout", "is_success": False, "steps": 600,
        }

    def close(self):
        self.closed = True


@pytest.mark.parametrize("fail", [False, True])
def test_evaluate_real_checkpoint_without_learning(tmp_path, monkeypatch, fail):
    checkpoint = tmp_path / "policy.zip"
    sb3.PPO("MlpPolicy", Course(), n_steps=8, batch_size=4).save(checkpoint)
    before = hashlib.sha256(checkpoint.read_bytes()).digest()
    course = Course()
    course.fail = fail
    monkeypatch.setattr(env_module, "NoitaRLEnv", lambda **kwargs: course)

    def forbidden(*args, **kwargs):
        pytest.fail("Evaluation must not learn or save weights")

    monkeypatch.setattr(sb3.PPO, "learn", forbidden)
    monkeypatch.setattr(sb3.PPO, "save", forbidden)
    output = tmp_path / "results.csv"
    args = build_parser().parse_args([
        "evaluate", str(checkpoint), "--room", "2", "--episodes", "3", "--output", str(output),
    ])
    if fail:
        with pytest.raises(RuntimeError, match="Lost telemetry"):
            run(args)
    else:
        assert run(args) == 0
        assert course.options == [{"room": 2}] * 3
        with output.open() as file:
            rows = list(csv.DictReader(file))
        assert len(rows) == 3
        assert rows[0]["reason"] == "timeout"
        assert float(rows[0]["return"]) == -1
    assert course.closed
    assert hashlib.sha256(checkpoint.read_bytes()).digest() == before


@pytest.mark.parametrize(("flags", "explore"), [([], True), (["--deterministic"], False)])
def test_evaluate_samples_like_training_unless_deterministic(tmp_path, monkeypatch, flags, explore):
    """Regression: evaluating with the single most likely action by default made a policy that
    trained fine (but still relied on randomness) walk into a wall forever."""
    import noita_rl.agents as agents_module

    seen = []

    class Recorder:
        name = "recorder"

        def act(self, obs, explore=True):
            seen.append(explore)
            return 0

    checkpoint = tmp_path / "policy.zip"
    checkpoint.write_bytes(b"")
    monkeypatch.setattr(env_module, "NoitaRLEnv", lambda **kwargs: Course())
    monkeypatch.setattr(agents_module, "load_agent", lambda *args: Recorder())
    args = build_parser().parse_args(["evaluate", str(checkpoint), "--episodes", "2", *flags])
    assert run(args) == 0
    assert seen and all(value is explore for value in seen)
