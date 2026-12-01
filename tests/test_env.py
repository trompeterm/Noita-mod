from dataclasses import replace
from unittest.mock import Mock

import gymnasium as gym
import numpy as np
import pytest

from noita_rl.env import NoitaRLEnv
from noita_rl.settings import Settings
from noita_rl.telemetry.agent_packet import AgentPacket, Objective, Reason


def packet(**changes):
    base = AgentPacket(
        frame=100, episode=1, cmd_seq=0, room_index=1, room_count=2, attempt=1,
        objective=Objective.REACH_GOAL, terminal=False, reason=Reason.NONE,
        steps=0, max_steps=600, reward=0, episode_return=0,
        x=16, y=120, vx=0, vy=0, hp=4, max_hp=4, gold=0,
        on_ground=True, has_goal=True, in_goal=False, overlay=False,
        buttons=frozenset(), aim_x=1, aim_y=0, mana=100, mana_max=100,
        goal_dx=200, goal_dy=0, goal_dist=200, enemies_alive=0, gold_left=0,
        rays=[160] * 16, liquid_rays=[160] * 16,
    )
    return replace(base, **changes)


@pytest.fixture
def env(monkeypatch):
    instance = NoitaRLEnv(settings=Settings(step_timeout_s=0.05, frame_wait_s=0.001))
    instance._input = Mock()
    monkeypatch.setattr(instance, "_connect", Mock())
    yield instance
    instance.close()


def feed(env, *packets):
    env._read_packet = Mock(side_effect=packets)


def start(env):
    feed(env, packet(), packet(frame=105, episode=2, cmd_seq=1, episode_return=-0.005))
    return env.reset()


def test_reset_waits_for_command_ack_and_requested_room(env):
    feed(env,
         packet(cmd_seq=255),
         packet(frame=101, episode=2, cmd_seq=255, room_index=2),  # automatic advance
         packet(frame=102, episode=3, cmd_seq=0),  # wrong room
         packet(frame=103, episode=3, cmd_seq=0, room_index=2))
    obs, info = env.reset(seed=42, options={"room": 2})
    env._input.send_agent_command.assert_called_once_with(2, random_goal=False)
    assert env.observation_space.contains(obs)
    assert obs.dtype == np.float32
    assert info["room"] == 2 and info["episode_id"] == 3


def test_step_counts_game_frames_and_all_rewards_between_captures(env):
    start(env)
    feed(env,
         packet(frame=105, episode=2, cmd_seq=1),  # stale screenshot
         packet(frame=107, episode=2, cmd_seq=1),  # too early
         packet(frame=112, episode=2, cmd_seq=1, reward=-0.001, episode_return=-0.012))
    obs, reward, terminated, truncated, info = env.step(5)
    assert reward == pytest.approx(-0.007)
    assert info["elapsed_frames"] == 7
    assert env.observation_space.contains(obs)
    assert not terminated and not truncated
    env._input.hold.assert_called_with(frozenset({"right", "jump"}))
    env._input.release_all.assert_called()


@pytest.mark.parametrize("reason", [Reason.SUCCESS, Reason.DIED, Reason.LEFT_ROOM, Reason.TIMEOUT])
def test_terminal_is_returned_early_and_only_once(env, reason):
    start(env)
    feed(env, packet(frame=106, episode=2, cmd_seq=1, terminal=True,
                     reason=reason, episode_return=10))
    _, reward, terminated, truncated, info = env.step(0)
    assert reward == pytest.approx(10.005)
    assert truncated == (reason == Reason.TIMEOUT)
    assert terminated == (reason != Reason.TIMEOUT)
    assert info["is_success"] == (reason == Reason.SUCCESS)
    with pytest.raises(gym.error.ResetNeeded):
        env.step(0)


def test_missed_terminal_never_returns_cross_episode_reward(env):
    start(env)
    feed(env, packet(frame=150, episode=3, cmd_seq=1, episode_return=99))
    with pytest.raises(RuntimeError, match="changed episodes"):
        env.step(2)
    env._input.release_all.assert_called()
    with pytest.raises(gym.error.ResetNeeded):
        env.step(2)


def test_capture_timeout_releases_keys_and_requires_reset(env):
    start(env)
    env._read_packet = Mock(side_effect=ValueError("bad checksum"))
    with pytest.raises(TimeoutError):
        env.step(2)
    env._input.release_all.assert_called()
    with pytest.raises(gym.error.ResetNeeded):
        env.step(2)


def test_reset_rejects_missing_room_before_sending_command(env):
    feed(env, packet())
    with pytest.raises(ValueError, match="Course has 2 rooms"):
        env.reset(options={"room": 3})
    env._input.send_agent_command.assert_not_called()


def test_default_reset_returns_to_training_room(env):
    start(env)
    feed(env, packet(frame=200, episode=3, cmd_seq=1, room_index=2),
         packet(frame=205, episode=4, cmd_seq=2))
    _, info = env.reset()
    assert info["room"] == 1
    env._input.send_agent_command.assert_called_with(1, random_goal=False)


def reset_to_target(env, *, game_room=None):
    """Simulate a reset after the game may already have auto-advanced."""
    previous = env._packet
    before = replace(previous, frame=previous.frame + 40, episode=previous.episode + 1,
                     room_index=game_room or previous.room_index, terminal=False, reason=Reason.NONE)
    ack = replace(before, frame=before.frame + 5, episode=before.episode + 1,
                  cmd_seq=(before.cmd_seq + 1) % 256, room_index=env.room, episode_return=0)
    feed(env, before, ack)
    return env.reset()


def finish_attempt(env, reason):
    previous = env._packet
    feed(env, replace(previous, frame=previous.frame + 1, terminal=True, reason=reason))
    return env.step(0)[-1]


def test_three_room_course_advances_retries_and_loops(env):
    feed(env, packet(room_count=3), packet(frame=105, episode=2, cmd_seq=1, room_count=3))
    env.reset()
    info = finish_attempt(env, Reason.SUCCESS)
    assert info["room"] == 1 and not info["course_complete"]
    _, info = reset_to_target(env, game_room=2)
    assert info["room"] == 2  # auto-advance must not skip room 2

    # PPO's reset after its update retries room 2, even if Noita advanced meanwhile.
    _, info = reset_to_target(env, game_room=3)
    assert info["room"] == 2
    for reason in (Reason.DIED, Reason.TIMEOUT, Reason.LEFT_ROOM):
        finish_attempt(env, reason)
        _, info = reset_to_target(env)
        assert info["room"] == 2 and info["completed_courses"] == 0

    finish_attempt(env, Reason.SUCCESS)
    _, info = reset_to_target(env)
    assert info["room"] == 3
    info = finish_attempt(env, Reason.SUCCESS)
    assert info["course_complete"] and info["completed_courses"] == 1
    _, info = reset_to_target(env, game_room=1)
    assert info["room"] == 1 and info["completed_courses"] == 1
    assert not info["course_complete"]
    reset_to_target(env)
    assert env.completed_courses == 1  # reset cannot count the same completion twice


def test_one_room_course_repeats(env):
    feed(env, packet(room_count=1), packet(frame=105, episode=2, cmd_seq=1, room_count=1))
    env.reset()
    for completed in (1, 2):
        info = finish_attempt(env, Reason.SUCCESS)
        assert info["course_complete"] and info["completed_courses"] == completed
        _, info = reset_to_target(env)
        assert info["room"] == 1


def test_step_requires_reset_and_valid_action(env):
    with pytest.raises(gym.error.ResetNeeded):
        env.step(0)
    start(env)
    with pytest.raises(ValueError, match="outside"):
        env.step(6)
    env._input.hold.assert_not_called()


def test_connect_attaches_without_launching(monkeypatch):
    from noita_rl.platform.windows import capture, input, process

    controller = Mock()
    controller.find_window.return_value = Mock(hwnd=123)
    monkeypatch.setattr(process, "WindowsProcessController", Mock(return_value=controller))
    monkeypatch.setattr(process, "make_dpi_aware", Mock())
    keys = Mock()
    monkeypatch.setattr(input, "NoitaWindowInput", Mock(return_value=keys))
    monkeypatch.setattr(capture, "PrintWindowCapture", Mock())
    env = NoitaRLEnv(auto_launch=False)
    feed(env, packet(), packet(frame=105, episode=2, cmd_seq=1))
    env.reset()
    assert env._window.hwnd == 123
    controller.launch.assert_not_called()
    env.close()
    controller.terminate.assert_not_called()
    keys.release_all.assert_called()


def test_random_room_order_and_random_goals_are_requested_from_the_mod(monkeypatch):
    env = NoitaRLEnv(settings=Settings(step_timeout_s=0.05, frame_wait_s=0.001),
                     room_order="random", random_goals=True, hide_position=True)
    env._input = Mock()
    monkeypatch.setattr(env, "_connect", Mock())
    sent = []
    env._input.send_agent_command.side_effect = lambda room, random_goal: sent.append((room, random_goal))
    for i in range(12):
        before = packet(frame=10 * i, episode=2 * i, cmd_seq=i, room_count=3)
        # First the packet before the command, then the new episode in the room that was asked for.
        env._read_packet = Mock(side_effect=lambda before=before, i=i: (
            before if len(sent) == i else
            packet(frame=10 * i + 5, episode=2 * i + 1, cmd_seq=i + 1, room_count=3,
                   room_index=sent[-1][0], x=100)))
        obs, info = env.reset(seed=0 if i == 0 else None)
        assert sent[-1][1] is True  # every reset asks the mod for a random goal
        assert info["room"] == sent[-1][0]
        assert obs[0] == 0 and obs[1] == 0  # absolute position hidden
    assert {room for room, _ in sent} == {1, 2, 3}  # random order covers the whole course
    with pytest.raises(ValueError, match="room_order"):
        NoitaRLEnv(room_order="shuffled")
