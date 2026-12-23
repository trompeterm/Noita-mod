import csv
import shutil
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path

import numpy as np
import torch

from noita_rl.achievements import Achievement, Life, PathRank
from noita_rl.agents.base import Transition
from noita_rl.agents.ppo import _mean_present, mlp
from noita_rl.agents.random_agent import RandomAgent
from noita_rl.agents.registry import agent_class
from noita_rl.cli.compare_cmd import reason_stats
from noita_rl.combat import (
    ACTION_HEAD_SIZES,
    FIRE_OFF,
    FIRE_ON,
    MOVE_LEFT,
    MOVE_RIGHT,
    MOVEMENT_ACTIONS,
    SHOP_HEAD_INDEX,
    aim_legal_obs,
    combat_from_buttons,
    combat_to_wire,
    idle_combat_action,
    polar_aim_unit,
)
from noita_rl.env import CourseEnv
from noita_rl.episode import CourseProgress, step_from_packets
from noita_rl.game.channel import ACT_FILE, OBS_FILE, FileChannel, button_mask
from noita_rl.game.dump import (
    aim_echo_checks,
    button_echo_checks,
    button_state_checks,
    mines_reset_checks,
)
from noita_rl.game.exe_patch import PATCHES, patch_exe
from noita_rl.game.fixture import build_packet_bytes, self_check
from noita_rl.game.sim import SimGame
from noita_rl.game.step import StepCommand
from noita_rl.settings import Settings
from noita_rl.spaces import (
    BODY_SIZE,
    BUTTONS,
    CHUNK_PX,
    MATERIAL_PATCH,
    PACKET_BYTES,
    SENSOR_VECTOR_SIZE,
    SHOP_LEGAL_INDEX,
    AgentPacket,
    Material,
    Objective,
    Reason,
    Target,
    parse_packet,
    sensor_vector,
)
from noita_rl.training.games import GamePool
from noita_rl.training.trainer import Trainer

_REWARD_EPS = 1e-6
_RETURN_EPS = 1e-9
_SIM_LOOP_STEPS = 400
_SIM_MIN_STEPS = 200
_LEFT_ROOM_COUNT = 2
_CHANNEL_PARTS_MIN = 4
_PACKET_FIXTURE_X = 24.0
_TRAIN_NUM_ENVS = 8
_PPO_ROLLOUT = 5
_GAE_EPS = 1e-5
_BATCH_ROWS = 64
_SLOW_STEP_S = 0.05
_POOL_STEPS = 300
_POOL_LEAD = 5
_TRAIN_STEPS = 400


@dataclass
class _Tally:
    passed: int = 0
    failed: int = 0


_tally = _Tally()
_scratch = Path(tempfile.gettempdir()) / "noita-rl-verify"


def ok(name: str) -> None:
    _tally.passed += 1
    print(f"PASS  {name}")


def bad(name: str, detail: str) -> None:
    _tally.failed += 1
    print(f"FAIL  {name}: {detail}")


def check(name: str, cond: bool, detail: str = "") -> None:  # noqa: FBT001
    if cond:
        ok(name)
    else:
        bad(name, detail)


def packet_from_fixture(**kwargs: object) -> AgentPacket:
    packet = parse_packet(build_packet_bytes())
    if kwargs:
        packet = replace(packet, **kwargs)
    return packet


def test_fixture() -> None:
    errors = self_check()
    check("fixture.self_check", not errors, "; ".join(errors))
    raw = build_packet_bytes()
    check("fixture.packet_bytes", len(raw) == PACKET_BYTES, f"len {len(raw)}")
    check("fixture.parse_round_trip", parse_packet(raw).has_goal)


def test_config() -> None:
    repo = Path(__file__).resolve().parents[2]
    cfg = Settings.from_toml(repo / "configs" / "ppo_mines.toml")
    check("config.num_envs", cfg.num_envs == _TRAIN_NUM_ENVS)
    check("config.fast", cfg.headless.fast)
    check("config.elite_mix", cfg.ppo.elite_mix == 1)


def test_mines_reset() -> None:
    cells = MATERIAL_PATCH * MATERIAL_PATCH
    spawn = packet_from_fixture(
        y=-79.0,
        depth=0,
        biome_id=0,
        fly=1.0,
        air=1.0,
        x=227.0,
        materials=tuple([Material.AIR] * (cells // 2) + [Material.ROCK] * (cells - cells // 2)),
    )
    check("mines.reset_ok", not mines_reset_checks(spawn))
    check("mines.reset_y", bool(mines_reset_checks(replace(spawn, y=10.0))))
    check("mines.reset_depth", bool(mines_reset_checks(replace(spawn, depth=1))))


def test_sensor_and_spaces() -> None:
    packet = packet_from_fixture()
    vec = sensor_vector(packet)
    check("sensor.dim", vec.shape == (SENSOR_VECTOR_SIZE,))
    check("sensor.finite", bool(np.all(np.isfinite(vec))))
    check(
        "sensor.chunk_xy",
        abs(float(vec[2] - packet.x / CHUNK_PX)) < _REWARD_EPS
        and abs(float(vec[3] - packet.y / CHUNK_PX)) < _REWARD_EPS,
    )
    check(
        "sensor.shop_legal",
        abs(float(vec[SHOP_LEGAL_INDEX] - packet.shop_legal)) < _REWARD_EPS,
    )
    check("sensor.fly", abs(float(vec[BODY_SIZE - 2] - packet.fly)) < _REWARD_EPS)
    check("sensor.air", abs(float(vec[BODY_SIZE - 1] - packet.air)) < _REWARD_EPS)
    check(
        "sensor.patch",
        packet.materials is not None and len(packet.materials) == MATERIAL_PATCH * MATERIAL_PATCH,
    )
    combat = replace(
        packet_from_fixture(),
        objective=Objective.KILL_ALL,
        enemies_alive=2,
        enemies=[Target(30.0, -10.0, 1.0), Target(-40.0, 5.0, 0.5)],
        gold_left=1,
        golds=[Target(12.0, 20.0)],
    )
    combat_vec = sensor_vector(combat)
    check("sensor.combat_slots", combat_vec.shape == (SENSOR_VECTOR_SIZE,))
    leaked = sensor_vector(
        replace(
            packet,
            goal_dx=999.0,
            goal_dy=-999.0,
            goal_dist=1.0,
            objective=Objective.KILL_ALL,
            has_goal=False,
            in_goal=True,
        )
    )
    check("sensor.no_goal_or_objective", bool(np.allclose(vec, leaked)))
    env = CourseEnv(SimGame(_scratch / "sim"), action_repeat=4)
    check(
        "env.action_heads",
        len(env.action_space.nvec) == len(ACTION_HEAD_SIZES),
    )
    check("env.obs_space", env.observation_space.shape == (SENSOR_VECTOR_SIZE,))


def test_manufactured_episodes() -> None:
    prev = packet_from_fixture(episode_return=1.0, reward=0.0, terminal=False, reason=Reason.NONE)
    cur = replace(
        prev,
        episode_return=1.5,
        reward=0.5,
        steps=prev.steps + 4,
        frame=prev.frame + 4,
    )
    r = step_from_packets(prev, cur, CourseProgress(room=1))
    check("episode.reward_delta", abs(r.reward - 0.5) < _REWARD_EPS)
    check("episode.not_done", not r.terminated and not r.truncated)

    timeout = replace(cur, terminal=True, reason=Reason.TIMEOUT)
    t = step_from_packets(cur, timeout, CourseProgress(room=1))
    check("episode.timeout_truncated", t.truncated and not t.terminated)

    success = replace(cur, terminal=True, reason=Reason.SUCCESS, room_index=2, room_count=2)
    s = step_from_packets(cur, success, CourseProgress(room=1))
    check("episode.success_done", s.terminated and s.progress.room == 1)


def test_reason_stats() -> None:
    rows = [
        {"reason": "left_room", "is_success": "False", "return": "-0.04", "length": "20"},
        {"reason": "left_room", "is_success": "False", "return": "-0.06", "length": "16"},
        {"reason": "timeout", "is_success": "False", "return": "-1.80", "length": "450"},
        {"reason": "success", "is_success": "True", "return": "6.0", "length": "80"},
    ]
    stats = {row.reason: row for row in reason_stats(rows)}
    check("compare.left_count", stats["left_room"].count == _LEFT_ROOM_COUNT)
    check("compare.fail_fast", stats["left_room"].mean_return > stats["timeout"].mean_return)
    check("compare.success_return", abs(stats["success"].mean_return - 6.0) < _RETURN_EPS)


def test_course_env_loop() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        env = CourseEnv(SimGame(Path(tmp)), action_repeat=2)
        obs, info = env.reset()
        check("env.reset.obs", obs.shape == (SENSOR_VECTOR_SIZE,))
        check("env.reset.telemetry", isinstance(info["telemetry"], AgentPacket))
        ended = False
        steps = 0
        right = idle_combat_action()
        right[0] = MOVE_RIGHT
        for _ in range(_SIM_LOOP_STEPS):
            obs, _reward, term, trunc, info = env.step(right)
            steps += 1
            if obs.shape != (SENSOR_VECTOR_SIZE,):
                bad("env.step.obs_shape", str(obs.shape))
                break
            if term or trunc:
                ended = True
                check("env.episode_end", info["reason"] == "success")
                obs, info = env.reset()
        check("env.steps_ran", steps >= _SIM_MIN_STEPS)
        check("env.success_reached", ended)
        env.close()


def test_action_echo_masks() -> None:
    for i, buttons in enumerate(MOVEMENT_ACTIONS):
        action = combat_from_buttons(buttons)
        mask, _, _ = combat_to_wire(action)
        expected = frozenset(BUTTONS[j].value for j in range(len(BUTTONS)) if mask >> j & 1)
        packet = packet_from_fixture(buttons=expected)
        errs = button_echo_checks(action, packet)
        check(f"action.echo.{i}", not errs, errs[0] if errs else "")


def test_button_state_checks() -> None:
    still = packet_from_fixture(x=20.0, steps=0)
    left = replace(still, x=19.5, steps=4)
    right = replace(still, x=20.5, steps=4)
    check("state.left", not button_state_checks("left", still, left))
    check("state.right", not button_state_checks("right", still, right))
    check("state.left_fail", bool(button_state_checks("left", still, right)))


def test_aim_echo_checks() -> None:
    action = idle_combat_action()
    action[2] = 6
    action[3] = 1
    action[4] = 1
    want_x, want_y = polar_aim_unit(6)
    packet = packet_from_fixture(
        echo_aim_bin=6, echo_aim_r=1, aim_x=want_x, aim_y=want_y, buttons=frozenset({"fire"})
    )
    check("aim.echo_ok", not aim_echo_checks(action, packet))
    bad = replace(packet, echo_aim_bin=0)
    check("aim.echo_fail", bool(aim_echo_checks(action, bad)))


def test_agents() -> None:
    packet = packet_from_fixture()
    obs = sensor_vector(packet)
    env_stub = CourseEnv(SimGame(_scratch / "agents"))
    rnd = RandomAgent(env_stub.observation_space, env_stub.action_space, seed=0)
    a = rnd.act(obs)
    check("random_agent.act", env_stub.action_space.contains(a))
    agent = agent_class("ppo")(env_stub.observation_space, env_stub.action_space, {}, 0)
    b = agent.act(obs)
    check("ppo.act", env_stub.action_space.contains(b))


def test_gym_space_contains() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        env = CourseEnv(SimGame(Path(tmp)), action_repeat=1)
        obs, _info = env.reset(seed=0)
        check("gym.obs_contains", bool(env.observation_space.contains(obs)))
        sample = env.action_space.sample()
        check("gym.action_contains", bool(env.action_space.contains(sample)))
        env.close()


def test_world_seed() -> None:
    env = CourseEnv(SimGame(_scratch / "world"), random_world=True)
    _obs, first = env.reset()
    check("gym.world_seed_sent", env.game.world_seed == first["seed"])
    *_, info = env.step(env.action_space.sample())
    check("gym.world_seed_kept", info["seed"] == first["seed"])
    check("gym.world_seed_new", env.reset()[1]["seed"] != first["seed"])


def test_workshop_step() -> None:
    env = CourseEnv(SimGame(_scratch / "workshop"), action_repeat=4)
    env.reset(seed=0)
    env._packet = replace(env._packet, in_workshop=True)
    *_, truncated, info = env.step(env.action_space.sample())
    check("gym.workshop_step", not truncated, info["reason"])


def test_ppo_update() -> None:
    env = CourseEnv(SimGame(_scratch / "ppo"))
    agent = agent_class("ppo")(
        env.observation_space,
        env.action_space,
        {"hidden": 32, "num_steps": _PPO_ROLLOUT, "epochs": 1, "minibatch_size": 4},
        0,
    )
    obs = sensor_vector(packet_from_fixture())
    for i in range(_PPO_ROLLOUT):
        action = agent.act(obs, explore=False)
        agent.observe(
            Transition(
                obs=obs,
                action=action,
                reward=0.05,
                next_obs=obs,
                terminated=i == _PPO_ROLLOUT - 1,
                truncated=False,
                info={"depth": 0, "room": 1, "room_count": 1},
            )
        )
    check("ppo.ready", agent.ready_to_update())
    metrics = agent.update()
    check(
        "ppo.metrics",
        "policy_loss" in metrics
        and "batch_steps" in metrics
        and "explained_var" in metrics
        and "clipfrac" in metrics
        and "elite_y" in metrics
        and "elite_achievement" in metrics
        and "elite_unlocks" in metrics,
    )
    info = {"depth": 0, "room": 1, "room_count": 1}
    action = agent.act(obs, explore=False)
    shared = {"obs": obs, "action": action, "reward": 1.0, "next_obs": obs, "info": info}
    _, ret_term = agent._gae([Transition(**shared, terminated=True, truncated=False)])
    _, ret_trunc = agent._gae([Transition(**shared, terminated=False, truncated=True)])
    _, ret_live = agent._gae([Transition(**shared, terminated=False, truncated=False)])
    check("ppo.peb.term_is_r", abs(ret_term[0] - 1.0) < _REWARD_EPS)
    check("ppo.peb.trunc_is_live", abs(ret_trunc[0] - ret_live[0]) < _GAE_EPS)
    deep = {**info, "depth": 40}
    _, ret_next = agent._gae(
        [Transition(**shared, terminated=False, truncated=True, next_info=deep)]
    )
    check("ppo.peb.next_info", abs(ret_next[0] - ret_trunc[0]) > _GAE_EPS)
    counted = agent_class("ppo")(
        env.observation_space,
        env.action_space,
        {
            "hidden": 32,
            "num_steps": _PPO_ROLLOUT,
            "epochs": 1,
            "minibatch_size": 4,
            "count_coef": 1.0,
        },
        0,
    )
    count_info = {
        "y": 100.0,
        "depth": 1,
        "room": 1,
        "room_count": 1,
    }
    count_action = counted.act(obs, explore=False)
    counted.observe(
        Transition(
            obs=obs,
            action=count_action,
            reward=0.0,
            next_obs=obs,
            terminated=False,
            truncated=False,
            info=count_info,
        )
    )
    counted.observe(
        Transition(
            obs=obs,
            action=count_action,
            reward=0.0,
            next_obs=obs,
            terminated=False,
            truncated=False,
            info=count_info,
        )
    )
    count_rewards = [step.reward for step in counted._rollout[0]]
    check("ppo.count.first", abs(count_rewards[0] - 1.0) < _REWARD_EPS)
    check("ppo.count.second", abs(count_rewards[1] - 0.5**0.5) < _REWARD_EPS)
    elite = agent_class("ppo")(
        env.observation_space,
        env.action_space,
        {
            "hidden": 32,
            "num_steps": _PPO_ROLLOUT,
            "epochs": 1,
            "minibatch_size": 4,
            "elite_mix": 1,
        },
        0,
    )

    def fill(agent, payload, last=None) -> None:  # noqa: ANN001
        rows = [payload] * (_PPO_ROLLOUT - 1) + [last or payload]
        for i, row in enumerate(rows):
            action = agent.act(obs, explore=False)
            agent.observe(
                Transition(
                    obs=obs,
                    action=action,
                    reward=0.05,
                    next_obs=obs,
                    terminated=i == _PPO_ROLLOUT - 1,
                    truncated=False,
                    info=row,
                )
            )

    desert = {
        **info,
        "y": 1100.0,
        "x": 2154.0,
        "biome_id": 0,
        "gold": 200,
        "buttons": frozenset({"fire", "kick"}),
        "depth": 2,
    }
    fill(elite, desert)
    skipped = elite.update()
    check("ppo.elite.desert_ignored", skipped["elite_y"] == 0.0)
    check("ppo.elite.desert_unmixed", skipped["batch_steps"] == _PPO_ROLLOUT)
    mines = {**info, "y": 400.0, "x": 400.0, "biome_id": 12, "depth": 1}
    fill(elite, mines)
    first = elite.update()
    check("ppo.elite.stored", abs(first["elite_y"] - 400.0) < _REWARD_EPS)
    check("ppo.elite.rank", first["elite_achievement"] == float(PathRank.ENTER_MINES))
    check("ppo.elite.mixed", first["batch_steps"] == 2 * _PPO_ROLLOUT)
    fill(elite, desert)
    still = elite.update()
    check("ppo.elite.kept", abs(still["elite_y"] - 400.0) < _REWARD_EPS)
    edited = {
        **mines,
        "y": 300.0,
        "gold": 50,
        "in_workshop": True,
        "held_kind": "WAND",
        "held_slot": 1,
        "wand_spells": (1, 2),
    }
    fill(elite, {**edited, "wand_spells": (1,)}, last=edited)
    richer = elite.update()
    check("ppo.elite.wand_beats_depth", abs(richer["elite_y"] - 300.0) < _REWARD_EPS)
    check("ppo.elite.unlocks", richer["elite_unlocks"] > first["elite_unlocks"])
    check("ppo.elite.mixed_again", richer["batch_steps"] == 2 * _PPO_ROLLOUT)
    halted = agent_class("ppo")(
        env.observation_space,
        env.action_space,
        {
            "hidden": 32,
            "num_steps": _PPO_ROLLOUT,
            "epochs": 4,
            "minibatch_size": 4,
            "elite_mix": 1,
            "target_kl": 0.015,
            "learning_rate": 1e-8,
        },
        0,
    )
    kl_obs = sensor_vector(packet_from_fixture())
    for i in range(_PPO_ROLLOUT):
        action = halted.act(kl_obs, explore=False)
        halted.observe(
            Transition(
                obs=kl_obs,
                action=action,
                reward=0.05,
                next_obs=kl_obs,
                terminated=i == _PPO_ROLLOUT - 1,
                truncated=False,
                info={"depth": 0, "room": 1, "room_count": 1},
            )
        )
    flipped = []
    for step in halted._rollout[0]:
        act = np.array(step.action, copy=True)
        act[0] = MOVE_LEFT if int(act[0]) != MOVE_LEFT else MOVE_RIGHT
        flipped.append(replace(step, action=act))
    halted._elite = flipped
    batch = halted._flatten(halted._take_windows())
    check("ppo.kl_live.mask", int(batch.live.sum()) == _PPO_ROLLOUT)
    *_, halt = halted._epoch(batch)
    check("ppo.kl_live", not halt)
    env.close()


def test_achievements() -> None:
    hall = Life()
    hall.observe({"biome_id": 0, "x": 400.0, "y": -80.0})
    check("ach.east_hall", Achievement.EAST_HALL in hall.unlocked)
    check("ach.hall_not_mines", Achievement.ENTER_MINES not in hall.unlocked)
    mines = Life()
    mines.observe({"biome_id": 12, "x": 400.0, "y": 100.0})
    check("ach.enter_mines", mines.ready())
    check(
        "ach.mines_rank",
        mines.key(100.0)[0] == int(PathRank.ENTER_MINES),
    )
    desert = Life()
    desert.observe(
        {
            "biome_id": 0,
            "x": 2154.0,
            "y": 1100.0,
            "gold": 200,
            "buttons": frozenset({"fire", "kick"}),
        }
    )
    check("ach.desert_not_ready", not desert.ready())
    check("ach.desert_below_mines", desert.key(1100.0) < mines.key(100.0))
    shop = Life()
    shop.observe({"biome_id": 12, "y": 400.0, "gold": 50, "in_workshop": True, "wand_spells": (1,)})
    shop.observe(
        {
            "biome_id": 12,
            "y": 400.0,
            "gold": 50,
            "in_workshop": True,
            "wand_spells": (1, 2),
        }
    )
    check("ach.wand_edit", Achievement.WAND_EDIT in shop.unlocked)
    check("ach.shop_beats_mines", shop.key(400.0)[1] > mines.key(400.0)[1])
    kill = Life()
    kill.observe({"biome_id": 12, "gold": 0, "enemy_hp": 1.0, "buttons": frozenset({"fire"})})
    kill.observe({"biome_id": 12, "gold": 10, "enemy_hp": None, "buttons": frozenset({"fire"})})
    check("ach.first_kill", Achievement.FIRST_KILL in kill.unlocked)
    check("ach.kill_not_path", kill.key(10.0)[0] == int(PathRank.ENTER_MINES))


def _sim_env(workdir: Path, action_repeat: int) -> CourseEnv:
    return CourseEnv(SimGame(workdir), action_repeat=action_repeat)


class _SlowSim(SimGame):
    def step(self, command: StepCommand) -> AgentPacket:
        time.sleep(_SLOW_STEP_S)
        return super().step(command)


def _slow_env(workdir: Path) -> CourseEnv:
    return CourseEnv(_SlowSim(workdir))


def test_ppo_batch() -> None:
    env = _sim_env(_scratch / "batch", 4)
    agent = agent_class("ppo")(env.observation_space, env.action_space, {}, 0)
    obs = np.stack([sensor_vector(packet_from_fixture())] * _BATCH_ROWS)
    obs[::2] = sensor_vector(replace(packet_from_fixture(), in_workshop=True))
    obs[1::2] = sensor_vector(replace(packet_from_fixture(), in_workshop=False))
    actions = agent.act_batch(obs)
    shop, combat = actions[::2], actions[1::2]
    check("ppo.batch_legal", all(env.action_space.contains(row) for row in actions))
    check("ppo.batch_shop", not shop[:, :SHOP_HEAD_INDEX].any())
    check("ppo.batch_combat", not combat[:, SHOP_HEAD_INDEX].any())
    check("ppo.batch_aim", not combat[combat[:, 4] == FIRE_OFF][:, 2:4].any())
    fire_off = combat[:, 4] != FIRE_ON
    check("ppo.aim_fire_off", not fire_off.any() or not combat[fire_off][:, 2:4].any())
    masked = np.stack(
        [sensor_vector(replace(packet_from_fixture(), in_workshop=True, shop_legal=1))]
        * _BATCH_ROWS
    )
    shop_masked = agent.act_batch(masked)
    check(
        "ppo.shop_mask",
        not np.isin(shop_masked[:, SHOP_HEAD_INDEX], [1, 2, 3, 4, 5, 6, 7]).any(),
    )
    right = sensor_vector(
        replace(packet_from_fixture(), enemies_alive=1, enemies=[Target(80.0, 0.0, 1.0)])
    )
    down = sensor_vector(
        replace(packet_from_fixture(), enemies_alive=1, enemies=[Target(0.0, 80.0, 1.0)])
    )
    empty = sensor_vector(replace(packet_from_fixture(), enemies_alive=0, enemies=[]))
    check("aim.legal_right", list(np.flatnonzero(aim_legal_obs(right))) == [0, 1, 23])
    check("aim.legal_down", list(np.flatnonzero(aim_legal_obs(down))) == [5, 6, 7])
    check("aim.legal_empty", bool(np.all(aim_legal_obs(empty))))
    aimed = np.stack([right] * _BATCH_ROWS)
    fired = agent.act_batch(aimed)
    on_target = fired[fired[:, 4] == FIRE_ON]
    check("ppo.aim_mask", len(on_target) > 0 and np.isin(on_target[:, 2], [0, 1, 23]).all())
    env.close()


def test_ppo_empty_slots() -> None:
    encoder = mlp([4, 8, 8])
    slots = torch.randn(_BATCH_ROWS, 6, 4)
    slots[::2, :, 2] = 0.0
    present = (slots[:, :, 2:3] > 0).float()
    expected = (encoder(slots) * present).sum(dim=1) / present.sum(dim=1).clamp(min=1)
    check("ppo.empty_slots", torch.allclose(_mean_present(encoder, slots), expected, atol=1e-5))


def test_ppo_uneven_games() -> None:
    env = _sim_env(_scratch / "uneven", 4)
    agent = agent_class("ppo")(
        env.observation_space, env.action_space, {"hidden": 32, "num_steps": 4, "epochs": 1}, 0
    )
    agent.num_envs = 2
    obs = sensor_vector(packet_from_fixture())
    ready = []
    for env_id in (0, 0, 0, 0, 0, 0, 0, 1):
        action = agent.act(obs)
        agent.observe(
            Transition(obs, action, 0.0, obs, terminated=False, truncated=False, env_id=env_id)
        )
        ready.append(agent.ready_to_update())
    check("ppo.uneven_ready", ready == [False] * 7 + [True], str(ready))
    check("ppo.uneven_uses_all", agent.update()["batch_steps"] == len(ready))
    check("ppo.uneven_keeps_none", not agent.ready_to_update() and not agent._take_windows())
    env.close()


def test_game_pool() -> None:
    slow, fast = _scratch / "slow", _scratch / "fast"
    games = GamePool([partial(_slow_env, slow), partial(_sim_env, fast, 4)])
    env_steps = [0, 0]
    chained = before = positions = True
    last: dict[int, np.ndarray] = {}
    right = idle_combat_action()
    right[0] = MOVE_RIGHT
    episodes = 0
    while env_steps[1] < _POOL_STEPS:
        turns = games.ready()
        for turn in turns:
            if turn.played:
                env_steps[turn.env_id] += 1
                chained &= np.array_equal(last[turn.env_id], turn.played.obs)
                chained &= turn.played.done or np.array_equal(turn.obs, turn.played.next_obs)
                episodes += turn.played.done
                positions &= isinstance(turn.result["telemetry"], AgentPacket)
                before &= turn.played.done or turn.result["frame"] > turn.played.info["frame"]
            last[turn.env_id] = turn.obs
        games.act(turns, np.stack([right] * len(turns)))
    games.close()
    check("games.independent", env_steps[1] > _POOL_LEAD * env_steps[0], str(env_steps))
    check("games.transitions", chained)
    check("games.new_episodes", episodes > 1)
    check("games.info_before_move", before)
    check("games.positions", positions)


def test_trainer() -> None:
    games = GamePool([partial(_sim_env, _scratch / f"train{i}", 4) for i in range(2)])
    agent = agent_class("ppo")(
        games.observation_space,
        games.action_space,
        {"hidden": 32, "num_steps": 8, "epochs": 1, "minibatch_size": 4},
        0,
    )
    output = _scratch / "run"
    shutil.rmtree(output, ignore_errors=True)
    trainer = Trainer(agent, games, output, steps=_TRAIN_STEPS, checkpoint_every=100, quiet=True)
    check("trainer.status", trainer.run() == 0)
    check("trainer.steps", trainer.step >= _TRAIN_STEPS)
    check("trainer.saved", (output / "latest" / "agent.json").is_file())
    with (output / "trace.csv").open(encoding="utf-8") as file:
        check("trainer.trace", len(list(csv.DictReader(file))) == trainer.step)
    with (output / "metrics.csv").open(encoding="utf-8") as file:
        rates = [float(row["value"]) for row in csv.DictReader(file) if row["key"] == "lr"]
    check("trainer.lr_falls", rates[-1] < rates[0] / 2, f"{rates[0]} to {rates[-1]}")
    check("trainer.checkpoints", (output / "checkpoints").is_dir())


def _channel_responder(channel_dir: Path, stop: threading.Event) -> None:
    body = build_packet_bytes()
    seq = 0
    obs_path = channel_dir / OBS_FILE
    act_path = channel_dir / ACT_FILE
    obs_path.write_bytes(b"NRCH" + seq.to_bytes(4, "little") + body)
    while not stop.is_set():
        if not act_path.exists():
            time.sleep(0.001)
            continue
        parts = act_path.read_text(encoding="ascii").split()
        if len(parts) < _CHANNEL_PARTS_MIN:
            continue
        want_seq, _mask, _cmd, _repeat = (
            int(parts[0]),
            int(parts[1]),
            int(parts[2]),
            int(parts[3]),
        )
        if want_seq <= seq:
            continue
        seq = want_seq
        obs_path.write_bytes(b"NRCH" + seq.to_bytes(4, "little") + body)
        time.sleep(0.001)


def test_channel_lockstep() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        channel_dir = Path(tmp)
        stop = threading.Event()
        thread = threading.Thread(target=_channel_responder, args=(channel_dir, stop), daemon=True)
        thread.start()
        try:
            ch = FileChannel(channel_dir)
            ch.sync(timeout_s=3.0)
            pkt = ch.act(StepCommand(mask=button_mask(("right",)), repeat=2), timeout_s=3.0)
            check("channel.lockstep", pkt.frame >= 0 and ch.seq >= 1)
        except TimeoutError as error:
            bad("channel.lockstep", str(error))
        finally:
            stop.set()
            thread.join(timeout=2.0)


def test_file_channel_roundtrip() -> None:
    body = build_packet_bytes()
    with tempfile.TemporaryDirectory() as tmp:
        channel_dir = Path(tmp)
        (channel_dir / OBS_FILE).write_bytes(b"NRCH" + (1).to_bytes(4, "little") + body)
        ch = FileChannel(channel_dir)
        _seq, pkt = ch.read(seq=1, timeout_s=1.0)
        check("channel.read_packet", pkt.x == _PACKET_FIXTURE_X)
        sent = ch.send(StepCommand(mask=button_mask(MOVEMENT_ACTIONS[2]), repeat=4))
        text = (channel_dir / "noita_rl_act.txt").read_text(encoding="ascii").strip()
        mask = button_mask(MOVEMENT_ACTIONS[2])
        check("channel.act_file", text == f"{sent} {mask} -1 4 0 0 -1")


def test_exe_patch() -> None:
    originals = [bytes.fromhex(old) for pairs in PATCHES.values() for old, _ in pairs]
    exe = b"\0".join(originals)
    patched = patch_exe(exe, PATCHES)
    check("exe_patch.size", len(patched) == len(exe))
    check("exe_patch.applied", not any(old in patched for old in originals))
    for label, wrong in (("missing", b"another build"), ("ambiguous", exe + exe)):
        try:
            patch_exe(wrong, ["nowait"])
        except ValueError:
            ok(f"exe_patch.{label}")
        else:
            bad(f"exe_patch.{label}", "patched another version of noita.exe")


def main() -> int:
    print("=== RL verification (Python + manufactured events) ===\n")
    test_fixture()
    test_config()
    test_mines_reset()
    test_sensor_and_spaces()
    test_manufactured_episodes()
    test_reason_stats()
    test_action_echo_masks()
    test_button_state_checks()
    test_aim_echo_checks()
    test_course_env_loop()
    test_agents()
    test_ppo_update()
    test_achievements()
    test_ppo_batch()
    test_ppo_empty_slots()
    test_ppo_uneven_games()
    test_game_pool()
    test_trainer()
    test_gym_space_contains()
    test_world_seed()
    test_workshop_step()
    test_channel_lockstep()
    test_file_channel_roundtrip()
    test_exe_patch()
    print(f"\n=== {_tally.passed} passed, {_tally.failed} failed ===")
    return 1 if _tally.failed else 0


if __name__ == "__main__":
    sys.exit(main())
