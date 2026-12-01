"""Checks every registered agent gets for free: a new algorithm in src/noita_rl/agents/
is picked up automatically and must pass these (on the fast toy env, no game needed)."""
import json

import numpy as np
import pytest

from noita_rl.agents import (
    Agent,
    Transition,
    available_agents,
    load_agent,
    make_agent,
    register_agent,
)
from noita_rl.agents.registry import agent_class
from noita_rl.envs import make_env
from noita_rl.training import ExperimentConfig, Trainer

pytest.importorskip("torch")
pytest.importorskip("stable_baselines3")

TOY = {"layouts": ["flat"], "time_limit_s": 4}


def train(name, tmp_path, steps=120, env_params=TOY, config=None):
    env = make_env("toy", env_params)
    agent = make_agent(name, env.observation_space, env.action_space,
                       {**agent_class(name).test_overrides, **(config or {})}, seed=1)
    trainer = Trainer(agent, env, tmp_path / name, steps=steps, checkpoint_every=50, quiet=True)
    assert trainer.run() == 0
    return agent, trainer


@pytest.mark.parametrize("name", available_agents())
def test_agent_trains_checkpoints_and_reloads(name, tmp_path):
    agent, trainer = train(name, tmp_path)
    run = tmp_path / name
    meta = json.loads((run / "latest" / "agent.json").read_text())
    # Library agents round up to whole rollouts; your own agents stop exactly on time.
    assert meta["agent"] == name and meta["steps_done"] == agent.steps_done
    assert agent.steps_done == 120 if not agent.owns_loop else 120 <= agent.steps_done < 200
    assert sorted(p.name for p in (run / "checkpoints").iterdir())[0] == "step_000000050"
    assert (run / "episodes.csv").read_text().count("\n") > 1  # 4-second episodes finished

    env = make_env("toy", TOY)
    loaded = load_agent(run, env.observation_space, env.action_space)
    assert type(loaded) is type(agent) and loaded.steps_done == agent.steps_done
    obs, _ = env.reset(seed=3)
    for _ in range(5):
        action = loaded.act(obs, explore=False)
        assert env.action_space.contains(action)
        if name != "random":  # the reloaded weights make the same choices
            assert action == agent.act(obs, explore=False)
        obs, *_ = env.step(action)


@pytest.mark.parametrize("name", available_agents())
def test_agent_rejects_unknown_parameters(name):
    env = make_env("toy", TOY)
    with pytest.raises(ValueError, match="Unknown .*learnig_rate"):
        make_agent(name, env.observation_space, env.action_space, {"learnig_rate": 0.1})


def test_resume_continues_the_step_count(tmp_path):
    train("reinforce", tmp_path, steps=60)
    env = make_env("toy", TOY)
    agent = load_agent(tmp_path / "reinforce", env.observation_space, env.action_space)
    Trainer(agent, env, tmp_path / "resumed", steps=40, quiet=True).run()
    assert agent.steps_done == 100


def test_reinforce_learns_the_flat_toy_room(tmp_path):
    """The from-scratch template must actually learn: walk right to the goal."""
    agent, trainer = train("reinforce", tmp_path, steps=6000, config={"learning_rate": 3e-3})
    assert trainer.logger.success_rate > 0.8


class SlowRealtimeEnv:
    """Wraps the toy env, claims to be real time, and counts resets."""

    def __init__(self):
        self.inner = make_env("toy", {"layouts": ["flat"], "time_limit_s": 30})
        self.observation_space, self.action_space = self.inner.observation_space, self.inner.action_space
        self.unwrapped, self.realtime, self.resets = self, True, 0

    def reset(self, **kwargs):
        self.resets += 1
        return self.inner.reset(**kwargs)

    def step(self, action):
        return self.inner.step(action)

    def close(self):
        pass


@register_agent("_test_slow_updater")
class SlowUpdater(Agent):
    """Updates every 10 steps and takes long enough that a live game would drift."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.seen, self.cut = [], 0

    def act(self, obs, explore=True):
        return 0  # stand still: the episode never ends on its own within the test

    def observe(self, transition: Transition):
        self.seen.append(transition)

    def ready_to_update(self):
        return len(self.seen) % 10 == 0

    def update(self):
        import time

        time.sleep(Trainer.slow_update_s * 1.5)
        return {"loss": 1.0}

    def end_episode_early(self):
        self.cut += 1


def test_trainer_resets_a_realtime_env_after_slow_updates(tmp_path):
    env = SlowRealtimeEnv()
    agent = SlowUpdater(env.observation_space, env.action_space)
    trainer = Trainer(agent, env, tmp_path / "run", steps=30, quiet=True)
    trainer.run()
    assert agent.cut == 3 and env.resets == 1 + 3  # first reset + one after each update
    assert "loss" in (tmp_path / "run" / "metrics.csv").read_text()


def test_config_file_flags_and_overrides(tmp_path):
    path = tmp_path / "exp.toml"
    path.write_text('agent = "dqn"\nenv = "toy"\nsteps = 500\n[agent_params]\ngamma = 0.9\n', encoding="utf-8")
    config = ExperimentConfig.from_toml(path).with_overrides(
        ["agent_params.learning_rate=1e-4", "env_params.layouts=['gap']", "seed=7"])
    assert config.agent == "dqn" and config.steps == 500 and config.seed == 7
    assert config.agent_params == {"gamma": 0.9, "learning_rate": 1e-4}
    assert config.env_params == {"layouts": ["gap"]}
    with pytest.raises(ValueError, match="Unknown config key"):
        ExperimentConfig.from_dict({"agnet": "ppo"})


def test_toy_env_rooms_need_the_right_skill():
    """Scripted policies: walking solves flat; step, gap and wall need jumping."""
    def play(layout, action):
        env = make_env("toy", {"layouts": [layout], "time_limit_s": 10})
        env.reset()
        while True:
            _, _, terminated, truncated, info = env.step(action)
            if terminated or truncated:
                return info["reason"]

    right, right_jump = 2, 5
    assert play("flat", right) == "success"
    assert play("step", right) == "timeout"
    assert play("gap", right) == "left_room"
    assert play("wall", right) == "timeout"
    for layout in ("step", "gap", "wall"):
        assert play(layout, right_jump) == "success"


def test_toy_env_matches_the_live_env_interface():
    from noita_rl.env import NoitaRLEnv

    toy, live = make_env("toy", {}), NoitaRLEnv()
    assert toy.observation_space == live.observation_space and toy.action_space == live.action_space
    obs, info = toy.reset(options={"room": 3})
    assert info["room"] == 3 and info["room_count"] == 4 and obs.dtype == np.float32
    assert set(info) >= {"room", "reason", "is_success", "steps", "episode_return", "course_complete"}


def test_toy_random_goals_random_order_and_hidden_position():
    env = make_env("toy", {"random_goals": True, "room_order": "random", "hide_position": True})
    goals, rooms = set(), set()
    obs, info = env.reset(seed=0)
    for _ in range(40):
        goals.add(env.unwrapped.goal_cells)
        rooms.add(info["room"])
        x0, y0, x1, y1 = env.unwrapped.goal_cells
        assert not env.unwrapped.solid[y0 : y1 + 1, x0 : x1 + 1].any()  # goal only covers air
        assert obs[0] == 0 and obs[1] == 0
        obs, info = env.reset()
    assert len(goals) > 20 and rooms == {1, 2, 3, 4}


def test_toy_charges_for_flying_on_an_empty_meter():
    import copy

    env = make_env("toy", {"layouts": ["flat"], "time_limit_s": 20})
    env.reset(seed=0)
    jump, nothing = 3, 0
    obs = None
    for _ in range(80):  # hold jump: rise, levitate until the meter is empty
        obs, *_ = env.step(jump)
        if obs[-1] == 0 and not env.unwrapped.on_ground:
            break
    assert obs[-1] == 0  # the meter is in the observation and runs out
    # From the same mid-air, empty-meter state: pressing jump does nothing but costs extra.
    pressing, idle = copy.deepcopy(env), copy.deepcopy(env)
    _, r_press, *_ = pressing.step(jump)
    _, r_idle, *_ = idle.step(nothing)
    assert r_press == pytest.approx(r_idle - 4 * 0.002)  # 4 frames per step
