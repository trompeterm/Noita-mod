import json
from pathlib import Path

import gymnasium as gym
import numpy as np
import pytest

from noita_rl import benchmark
from noita_rl import env as env_module
from noita_rl.cli import build_parser

ROOT = Path(__file__).resolve().parents[1]

# A frozen suite never changes. If this fails you edited a room: revert it and add a new
# suite version (e.g. movement_v2) instead, so old and new scores stay comparable.
PINNED = {"movement_v1": "b852e7be36f2dcb1"}


def test_suites_are_frozen():
    for name, expected in PINNED.items():
        assert benchmark.suite_hash(benchmark.suite(name)) == expected, name


@pytest.mark.parametrize("name", sorted(benchmark.SUITES))
def test_suite_rooms_are_playable_in_the_mod_model(name):
    lupa = pytest.importorskip("lupa")
    lua = lupa.LuaRuntime()
    lua.execute((ROOT / "mod/files/editor/model.lua").read_text(encoding="utf-8"))
    model = lua.globals().EditorModel
    rooms = benchmark.suite(name)
    names = [r.room.name for r in rooms]
    assert len(set(names)) == len(names) <= benchmark.MAX_COURSE
    for bench in rooms:
        assert model.valid_name(bench.room.name), bench.room.name
        decoded = model.decode(bench.room.encode())
        assert decoded is not None, bench.room.name
        assert model.problem(decoded) is None, (bench.room.name, model.problem(decoded))
        assert 0 <= bench.difficulty <= 1
    assert any(not r.trained for r in rooms)


class Suite(gym.Env):
    """Fake headless env: succeeds in even-numbered rooms, times out in odd ones,
    and crashes once on its first attempt."""

    observation_space = gym.spaces.Box(-np.inf, np.inf, (86,), dtype=np.float32)
    action_space = gym.spaces.Discrete(6)

    def __init__(self, **kwargs):
        self.kwargs, self.resets, self.closed, self.crashed = kwargs, [], False, False

    def reset(self, *, seed=None, options=None):
        self.resets.append(options["room"])
        return np.zeros(86, dtype=np.float32), {}

    def step(self, action):
        room = self.resets[-1]
        if not self.crashed:
            self.crashed = True
            reason, success = "crash", False
        else:
            success = room % 2 == 0
            reason = "success" if success else "timeout"
        info = {"room": room, "reason": reason, "is_success": success, "steps": 120}
        return np.zeros(86, dtype=np.float32), 1.0, success, not success, info

    def close(self):
        self.closed = True


def test_benchmark_scores_held_out_rooms_and_retries_crashes(tmp_path, monkeypatch, capsys):
    made = []

    def fake(**kwargs):
        made.append(Suite(**kwargs))
        return made[-1]

    monkeypatch.setattr(env_module, "HeadlessNoitaEnv", fake)
    output = tmp_path / "result.json"
    args = build_parser().parse_args(["benchmark", "--scripted", "--game-dir", "g", "--workdir", "w",
                                      "--episodes", "2", "--output", str(output)])
    assert args.func(args) == 0
    env = made[0]
    rooms = benchmark.suite("movement_v1")
    assert env.kwargs["rooms"] == [r.room.encode() for r in rooms]  # the suite, not a training course
    assert env.closed
    result = json.loads(output.read_text())
    assert result["suite_hash"] == benchmark.suite_hash(rooms)
    first = result["policies"]["walk_left"]
    assert first["rooms"][0]["infra_failures"] == 1  # the crash was replayed, not scored
    assert first["rooms"][0]["attempts"] == 2
    held_out = [index % 2 == 0 for index, b in enumerate(rooms, start=1) if not b.trained]
    assert first["score"] == pytest.approx(sum(held_out) / len(held_out))  # controls not scored
    assert "Solvable by a scripted policy" in capsys.readouterr().out


def test_benchmark_needs_exactly_one_policy_source():
    args = build_parser().parse_args(["benchmark"])
    with pytest.raises(SystemExit):
        args.func(args)


def test_agent_is_scored_sampled_and_greedy(tmp_path, monkeypatch, capsys):
    import noita_rl.agents as agents
    import noita_rl.agents.registry as registry
    import noita_rl.evaluate as evaluate

    class Agent:
        name, steps_done = "fake", 7

        def __init__(self):
            self.explore = []

        def act(self, obs, explore=False):
            self.explore.append(explore)
            return 0

    agent = Agent()
    monkeypatch.setattr(env_module, "HeadlessNoitaEnv", Suite)
    monkeypatch.setattr(registry, "resolve_checkpoint", lambda path: path)
    monkeypatch.setattr(evaluate, "run_config", lambda checkpoint: {})
    monkeypatch.setattr(agents, "load_agent", lambda *a: agent)
    output = tmp_path / "result.json"
    args = build_parser().parse_args(["benchmark", str(tmp_path), "--game-dir", "g", "--workdir", "w",
                                      "--episodes", "1", "--output", str(output)])
    assert args.func(args) == 0
    result = json.loads(output.read_text())
    assert list(result["policies"]) == ["sampled", "greedy"]
    assert result["score_actions"] == "sampled"
    assert result["score"] == result["policies"]["sampled"]["score"]
    assert True in agent.explore and False in agent.explore
    assert "Score: sampled" in capsys.readouterr().out
