import csv
import json

import gymnasium as gym
import numpy as np
import pytest

pytest.importorskip("lupa")  # the fake game below runs the mod's packet writer

from noita_rl import curriculum as cur  # noqa: E402
from noita_rl.curriculum import (  # noqa: E402
    CurriculumEnv,
    FixedCurriculum,
    make_curriculum,
    register_rule,
    sample_task,
)
from noita_rl.env import HeadlessNoitaEnv  # noqa: E402
from noita_rl.envs import register_env  # noqa: E402
from noita_rl.training.config import ExperimentConfig  # noqa: E402
from test_headless import FakeInstance  # noqa: E402

PARAMS = {"track": "movement", "difficulty": 0.4, "spread": 0.0, "version": 0}


def fake_env(tmp_path):
    return HeadlessNoitaEnv(game_dir=tmp_path, workdir=tmp_path, instance=FakeInstance(tmp_path),
                            step_timeout_s=0.5, launch_timeout_s=5)


@register_env("fake-headless")
def _fake_headless(workdir: str = "", index: int = 0, **_):
    from pathlib import Path

    directory = Path(workdir) / f"env{index}"
    directory.mkdir(parents=True, exist_ok=True)
    return HeadlessNoitaEnv(game_dir=directory, workdir=directory, instance=FakeInstance(directory),
                            step_timeout_s=0.5, launch_timeout_s=5)


def test_sampling_a_fixed_difficulty_or_a_range():
    rng = np.random.default_rng(0)
    assert {sample_task(PARAMS, rng).difficulty for _ in range(20)} == {0.4}
    wide = [sample_task({**PARAMS, "difficulty": 0.5, "spread": 0.5}, rng).difficulty for _ in range(500)]
    assert min(wide) < 0.05 and max(wide) > 0.95 and all(0 <= d <= 1 for d in wide)
    clipped = [sample_task({**PARAMS, "difficulty": 0.9, "spread": 0.3}, rng).difficulty for _ in range(200)]
    assert max(clipped) == 1.0  # clipped, not out of range


def test_each_env_gets_its_own_repeatable_task_sequence():
    def seeds(seed, index):
        rng = np.random.default_rng([seed, index])
        return [sample_task(PARAMS, rng).seed for _ in range(5)]

    assert seeds(0, 0) == seeds(0, 0)
    assert seeds(0, 0) != seeds(0, 1) and seeds(0, 0) != seeds(1, 0)


def test_rules_from_config():
    assert make_curriculum({}) is None
    rule = make_curriculum({"difficulty": 0.3})
    assert isinstance(rule, FixedCurriculum) and rule.params() == {**PARAMS, "difficulty": 0.3}
    assert rule.config() == {"rule": "fixed", "track": "movement", "difficulty": 0.3, "spread": 0.0}
    assert rule.observe({"is_success": True}) is False  # the baseline never changes
    for bad in ({"rule": "magic"}, {"difficulty": 2}, {"track": "flying"}, {"difficulty": 0.2, "difficultly": 1}):
        with pytest.raises(ValueError):
            make_curriculum(bad)


def test_experiment_config_carries_a_curriculum_table(tmp_path):
    path = tmp_path / "c.toml"
    path.write_text('agent = "random"\n[curriculum]\nrule = "fixed"\ndifficulty = 0.6\n')
    config = ExperimentConfig.from_toml(path).with_overrides(["curriculum.spread=0.1"])
    assert config.curriculum == {"rule": "fixed", "difficulty": 0.6, "spread": 0.1}
    old = {k: v for k, v in ExperimentConfig().to_dict().items() if k != "curriculum"}
    assert ExperimentConfig.from_dict(old).curriculum == {}  # configs from before still load


def test_every_episode_plays_a_generated_room_and_reports_its_task(tmp_path):
    env = CurriculumEnv(fake_env(tmp_path), PARAMS, seed=3)
    try:
        _, info = env.reset()
        first = (info["task_seed"], info["room_name"])
        assert info["track"] == "movement" and info["difficulty"] == 0.4 and info["curriculum_version"] == 0
        assert info["room_name"].startswith("gmv_d040_s") and info["room"] == 1
        assert env.unwrapped.instance.game.loaded == [(1, info["room_name"])]
        info = env.step(2)[4]
        assert (info["task_seed"], info["room_name"]) == first  # every step says what is played
        env.set_curriculum({**PARAMS, "difficulty": 0.9, "version": 1})  # as the trainer pushes it
        _, info = env.reset()
        assert info["difficulty"] == 0.9 and info["curriculum_version"] == 1 and info["task_seed"] != first[0]
        _, info = env.reset(options={"room": 2})  # an explicit room plays the course: no task
        assert "track" not in info
    finally:
        env.close()


def test_a_curriculum_needs_an_env_that_loads_rooms():
    class FixedRooms(gym.Env):  # no room_names: can't take generated rooms
        observation_space = gym.spaces.Discrete(1)
        action_space = gym.spaces.Discrete(1)

    with pytest.raises(ValueError, match="load new rooms"):
        CurriculumEnv(FixedRooms(), PARAMS)


class Harder(FixedCurriculum):
    """Raises the difficulty after every success (only for this test)."""

    def observe(self, info):
        if info.get("is_success"):
            self.settings["difficulty"] = min(1.0, self.settings["difficulty"] + 0.1)
            self.version += 1
            return True
        return False


def test_trainer_pushes_new_parameters_and_logs_tasks(tmp_path, monkeypatch):
    from noita_rl.train import main

    register_rule("harder_for_test")(Harder)
    try:
        config = tmp_path / "c.toml"
        config.write_text(f'agent = "random"\nenv = "fake-headless"\nsteps = 200\n'
                          f'[env_params]\nworkdir = "{(tmp_path / "w").as_posix()}"\n'
                          '[curriculum]\nrule = "harder_for_test"\ndifficulty = 0.2\n')
        # The random agent rarely reaches the fake goal; make every episode a success instead.
        monkeypatch.setattr("noita_rl.agents.random_agent.RandomAgent.act", lambda self, obs, explore=True: 2)
        assert main(["--config", str(config), "--quiet", "--output", str(tmp_path / "run")]) == 0
    finally:
        cur._RULES.pop("harder_for_test")
    rows = list(csv.DictReader((tmp_path / "run" / "episodes.csv").open()))
    assert len(rows) >= 3 and all(r["track"] == "movement" and r["room_name"].startswith("gmv_") for r in rows)
    difficulties = [float(r["difficulty"]) for r in rows]
    assert difficulties[:3] == pytest.approx([0.2, 0.3, 0.4])  # each success raised it, envs saw it
    assert [int(r["curriculum_version"]) for r in rows[:3]] == [0, 1, 2]
    metrics = list(csv.DictReader((tmp_path / "run" / "metrics.csv").open()))
    assert [float(m["value"]) for m in metrics if m["key"] == "curriculum/difficulty"][:3] == pytest.approx([0.2, 0.3, 0.4])
    saved = json.loads((tmp_path / "run" / "config.json").read_text())
    assert saved["curriculum"] == {"rule": "harder_for_test", "track": "movement", "difficulty": 0.2, "spread": 0.0}


def test_resumed_runs_keep_their_old_episode_columns(tmp_path):
    from noita_rl.training.logger import RunLogger

    (tmp_path / "episodes.csv").write_text("episode,step,room\n1,10,1\n")
    logger = RunLogger(tmp_path, quiet=True)
    logger.episode({"room": 2, "track": "movement"}, 1.0, 5, 20)
    logger.close()
    rows = list(csv.reader((tmp_path / "episodes.csv").open()))
    assert rows == [["episode", "step", "room"], ["1", "10", "1"], ["1", "20", "2"]]


def test_parameters_reach_every_env_process(tmp_path, monkeypatch):
    vec = pytest.importorskip("stable_baselines3.common.vec_env")
    from noita_rl.train import main

    # Separate processes, but forked, so they know this file's fake-headless env.
    real = vec.SubprocVecEnv
    monkeypatch.setattr(vec, "SubprocVecEnv", lambda factories: real(factories, start_method="fork"))

    register_rule("harder_for_test")(Harder)
    try:
        config = tmp_path / "c.toml"
        config.write_text(f'agent = "ppo"\nenv = "fake-headless"\nsteps = 2048\nnum_envs = 2\n'
                          '[agent_params]\nn_steps = 64\nbatch_size = 32\nn_epochs = 1\n'
                          f'[env_params]\nworkdir = "{(tmp_path / "w").as_posix()}"\n'
                          '[curriculum]\nrule = "harder_for_test"\ndifficulty = 0.0\n')
        assert main(["--config", str(config), "--quiet", "--output", str(tmp_path / "run")]) == 0
    finally:
        cur._RULES.pop("harder_for_test")
    rows = list(csv.DictReader((tmp_path / "run" / "episodes.csv").open()))
    raised = [r for r in rows if int(r["curriculum_version"]) > 0]
    assert raised and {r["room"] for r in rows} == {"1"}
    # Each task carries the version it was drawn under (+0.1 difficulty per version here).
    assert all(float(r["difficulty"]) == pytest.approx(min(1.0, 0.1 * int(r["curriculum_version"])))
               for r in rows)
