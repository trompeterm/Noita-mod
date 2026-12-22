import csv
import random
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np

from noita_rl.agents.base import Transition
from noita_rl.agents.params import PpoParams
from noita_rl.agents.random_agent import RandomAgent
from noita_rl.agents.registry import agent_class, available_agents
from noita_rl.catalog.cave import (
    SKILLS,
    Skill,
    air_ratio,
    build_cave,
    build_workshop_drill,
    steel_ratio,
)
from noita_rl.catalog.curriculum import Curriculum, MixKind, Outcome, StartKind
from noita_rl.catalog.load import load_course
from noita_rl.catalog.nre3 import decode, encode, problem
from noita_rl.cli.compare_cmd import grouped_stats, reason_stats
from noita_rl.combat import (
    ACTION_HEAD_SIZES,
    MOVE_RIGHT,
    MOVEMENT_ACTIONS,
    combat_from_buttons,
    combat_to_wire,
    idle_combat_action,
    polar_aim_unit,
)
from noita_rl.env import CourseEnv
from noita_rl.episode import CourseProgress, step_from_packets
from noita_rl.game.channel import ACT_FILE, OBS_FILE, FileChannel, button_mask
from noita_rl.game.dump import (
    ProbeTrace,
    aim_echo_checks,
    button_echo_checks,
    button_state_checks,
    flat_room_checks,
    probe_findings,
    probe_run_checks,
)
from noita_rl.game.fixture import build_packet_bytes, self_check
from noita_rl.game.sim import SimGame
from noita_rl.game.step import StepCommand
from noita_rl.journal.logger import RunLogger
from noita_rl.settings import Settings
from noita_rl.spaces import (
    BUTTONS,
    PACKET_BYTES,
    SENSOR_VECTOR_SIZE,
    AgentPacket,
    Objective,
    Reason,
    Target,
    parse_packet,
    sensor_vector,
)

_REWARD_EPS = 1e-06
_GAE_EPS = 1e-5
_RETURN_EPS = 1e-09
_AIR_RATIO_LO = 0.04
_AIR_RATIO_HI = 0.55
_CATALOG_SEEDS = 4
_CURRICULUM_ROUNDS = 60
_SIM_LOOP_STEPS = 400
_SIM_MIN_STEPS = 200
_CAVE_BIG_WIDTH = 128
_LAVA_MATERIAL = 6
_HELDOUT_SAMPLES = 200
_LEFT_ROOM_COUNT = 2
_GAP_SKILL_TOTAL = 3
_GAP_SKILL_WINS = 1
_COURSE_PAIR_LEN = 2
_CHANNEL_PARTS_MIN = 4
_PACKET_FIXTURE_X = 24.0
_TRAIN_NUM_ENVS = 8
_PPO_ROLLOUT = 5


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


def check(name: str, *, cond: bool, detail: str = "") -> None:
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
    check("fixture.self_check", cond=not errors, detail="; ".join(errors))
    raw = build_packet_bytes()
    check("fixture.packet_bytes", cond=len(raw) == PACKET_BYTES, detail=f"len {len(raw)}")
    check("fixture.parse_round_trip", cond=parse_packet(raw).has_goal)


def test_sensor_and_spaces() -> None:
    packet = packet_from_fixture()
    vec = sensor_vector(packet)
    check("sensor.dim", cond=vec.shape == (SENSOR_VECTOR_SIZE,))
    check("sensor.finite", cond=bool(np.all(np.isfinite(vec))))
    combat = replace(
        packet_from_fixture(),
        objective=Objective.KILL_ALL,
        enemies_alive=2,
        enemies=[Target(30.0, -10.0, 1.0), Target(-40.0, 5.0, 0.5)],
        gold_left=1,
        golds=[Target(12.0, 20.0)],
    )
    combat_vec = sensor_vector(combat)
    check("sensor.combat_slots", cond=combat_vec.shape == (SENSOR_VECTOR_SIZE,))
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
    check("sensor.no_goal_or_objective", cond=bool(np.allclose(vec, leaked)))
    env = CourseEnv(SimGame(_scratch / "sim"), room=1, action_repeat=4)
    check("env.action_heads", cond=len(env.action_space.nvec) == len(ACTION_HEAD_SIZES))
    check("env.obs_space", cond=env.observation_space.shape == (SENSOR_VECTOR_SIZE,))


def test_manufactured_episodes() -> None:
    prev = packet_from_fixture(episode_return=1.0, reward=0.0, terminal=False, reason=Reason.NONE)
    cur = replace(prev, episode_return=1.5, reward=0.5, steps=prev.steps + 4, frame=prev.frame + 4)
    r = step_from_packets(prev, cur, CourseProgress(room=1))
    check("episode.reward_delta", cond=abs(r.reward - 0.5) < _REWARD_EPS)
    check("episode.not_done", cond=not r.terminated and (not r.truncated))
    timeout = replace(cur, terminal=True, reason=Reason.TIMEOUT)
    t = step_from_packets(cur, timeout, CourseProgress(room=1))
    check("episode.timeout_truncated", cond=t.truncated and (not t.terminated))
    success = replace(cur, terminal=True, reason=Reason.SUCCESS, room_index=2, room_count=2)
    s = step_from_packets(cur, success, CourseProgress(room=1))
    check("episode.success_done", cond=s.terminated and s.progress.room == 1)


def test_reason_stats() -> None:
    rows = [
        {"reason": "left_room", "is_success": "False", "return": "-0.04", "length": "20"},
        {"reason": "left_room", "is_success": "False", "return": "-0.06", "length": "16"},
        {"reason": "timeout", "is_success": "False", "return": "-1.80", "length": "450"},
        {"reason": "success", "is_success": "True", "return": "6.0", "length": "80"},
    ]
    stats = {row.reason: row for row in reason_stats(rows)}
    check("compare.left_count", cond=stats["left_room"].count == _LEFT_ROOM_COUNT)
    check("compare.fail_fast", cond=stats["left_room"].mean_return > stats["timeout"].mean_return)
    check("compare.success_return", cond=abs(stats["success"].mean_return - 6.0) < _RETURN_EPS)
    skill_rows = [
        {**rows[0], "skill": "gap", "is_success": "False"},
        {**rows[1], "skill": "gap", "is_success": "False"},
        {**rows[2], "skill": "lava", "is_success": "False"},
        {**rows[3], "skill": "gap", "is_success": "True"},
    ]
    skills = {row.reason: row for row in grouped_stats(skill_rows, "skill")}
    check(
        "compare.gap_success",
        cond=skills["gap"].successes == _GAP_SKILL_WINS and skills["gap"].count == _GAP_SKILL_TOTAL,
    )


def test_probe_findings() -> None:
    traces = {
        "idle_short": ProbeTrace(
            "idle_short", "none", -0.03, 30, 2.0, 20.0, 100.0, 4.0, 0, 0, 0, 0
        ),
        "idle_long": ProbeTrace("idle_long", "none", -0.09, 90, 6.0, 20.0, 100.0, 4.0, 0, 0, 0, 0),
        "right_short": ProbeTrace(
            "right_short", "none", 0.12, 30, 2.0, 50.0, 100.0, 4.0, 0, 0, 0, 0
        ),
        "left": ProbeTrace("left", "left_room", -0.04, 12, 0.8, -10.0, 100.0, 4.0, 0, 0, 0, 0),
        "right": ProbeTrace("right", "success", 6.2, 80, 5.3, 240.0, 100.0, 4.0, 0, 0, 0, 0),
    }
    held = {row.name: row.held for row in probe_findings(traces)}
    check("probe.living_cost", cond=held["living_cost"])
    check("probe.fail_fast", cond=held["fail_fast"])
    check("probe.success_ranks", cond=held["success_ranks"])
    check("probe.goal_shaping", cond=held["goal_shaping"])
    check("probe.run_ok", cond=not probe_run_checks(traces))
    broken = dict(traces)
    broken["left"] = ProbeTrace("left", "timeout", -0.09, 90, 6.0, 20.0, 100.0, 4.0, 0, 0, 0, 0)
    lava = dict(traces)
    lava["right_short"] = ProbeTrace(
        "right_short", "none", -0.2, 30, 2.0, 50.0, 100.0, 3.5, 0, 0, 0, 0
    )
    lava_held = {row.name: row.held for row in probe_findings(lava, course="lava")}
    check("probe.lava_hurts", cond=lava_held["lava_hurts"])
    check("probe.run_catches_left", cond=bool(probe_run_checks(broken)))


def test_course_env_loop() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        env = CourseEnv(SimGame(Path(tmp)), action_repeat=2)
        obs, info = env.reset()
        check("env.reset.obs", cond=obs.shape == (SENSOR_VECTOR_SIZE,))
        check("env.reset.telemetry", cond=isinstance(info["telemetry"], AgentPacket))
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
                check("env.episode_end", cond=info["reason"] == "success")
                obs, info = env.reset()
        check("env.steps_ran", cond=steps >= _SIM_MIN_STEPS)
        check("env.success_reached", cond=ended)
        env.close()


def test_trace_csv() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        logger = RunLogger(Path(tmp), quiet=True)
        packet = packet_from_fixture(x=100.0, y=-80.0, hp=3.5, gold=12)
        logger.trace(8, 2, {"telemetry": packet}, action=[2, 0, 6, 1, 1, 0, 1])
        logger.close()
        rows = list(csv.DictReader((Path(tmp) / "trace.csv").open(encoding="utf-8")))
        check("trace.row_count", cond=len(rows) == 1)
        row = rows[0]
        check(
            "trace.packet",
            cond=row["step"] == "8"
            and row["env"] == "2"
            and row["x"] == "100.0"
            and row["y"] == "-80.0"
            and row["hp"] == "3.5"
            and row["gold"] == "12",
        )
        check(
            "trace.action",
            cond=row["move"] == "2" and row["fire"] == "1" and row["wand"] == "1",
        )


def test_action_echo_masks() -> None:
    for i, buttons in enumerate(MOVEMENT_ACTIONS):
        action = combat_from_buttons(buttons)
        mask, _, _ = combat_to_wire(action)
        expected = frozenset(BUTTONS[j].value for j in range(len(BUTTONS)) if mask >> j & 1)
        packet = packet_from_fixture(buttons=expected)
        errs = button_echo_checks(action, packet)
        check(f"action.echo.{i}", cond=not errs, detail=errs[0] if errs else "")


def test_button_state_checks() -> None:
    still = packet_from_fixture(x=20.0, steps=0)
    left = replace(still, x=19.5, steps=4)
    right = replace(still, x=20.5, steps=4)
    check("state.left", cond=not button_state_checks("left", still, left))
    check("state.right", cond=not button_state_checks("right", still, right))
    check("state.left_fail", cond=bool(button_state_checks("left", still, right)))


def test_aim_echo_checks() -> None:
    action = idle_combat_action()
    action[2] = 6
    action[3] = 1
    action[4] = 1
    want_x, want_y = polar_aim_unit(6)
    packet = packet_from_fixture(
        echo_aim_bin=6, echo_aim_r=1, aim_x=want_x, aim_y=want_y, buttons=frozenset({"fire"})
    )
    check("aim.echo_ok", cond=not aim_echo_checks(action, packet))
    bad = replace(packet, echo_aim_bin=0)
    check("aim.echo_fail", cond=bool(aim_echo_checks(action, bad)))


def test_flat_room_checks() -> None:
    good = packet_from_fixture()
    check("flat.checks_ok", cond=not flat_room_checks(good))
    bad_pkt = replace(good, enemies_alive=1)
    check("flat.checks_catch", cond=bool(flat_room_checks(bad_pkt)))


def test_agents() -> None:
    packet = packet_from_fixture()
    obs = sensor_vector(packet)
    env_stub = CourseEnv(SimGame(_scratch / "agents"), room=1)
    rnd = RandomAgent(env_stub.observation_space, env_stub.action_space, seed=0)
    a = rnd.act(obs)
    check("random_agent.act", cond=env_stub.action_space.contains(a))
    check("agents.available", cond=available_agents() == ["ppo", "random"])
    ppo = agent_class("ppo")(env_stub.observation_space, env_stub.action_space, {"hidden": 32}, 0)
    d = ppo.act(obs, explore=False)
    check("ppo.act", cond=env_stub.action_space.contains(d))


def test_load_course_and_config() -> None:
    rooms = load_course("flat,step")
    check("course.flat_step", cond=len(rooms) == _COURSE_PAIR_LEN)
    check("course.room_tokens", cond=all(r.startswith("NRE") for r in rooms))
    skills = load_course("skills")
    check("course.skills_boot", cond=len(skills) == 1 and skills[0].startswith("NRE"))
    repo = Path(__file__).resolve().parents[2]
    cfg = Settings.from_toml(repo / "configs" / "ppo_mines.toml")
    check("config.num_envs", cond=cfg.num_envs == _TRAIN_NUM_ENVS)
    check("config.course", cond=cfg.headless.course == "flat")
    check("config.ppo_agent", cond=cfg.agent == "ppo")
    check("config.ppo_world", cond=cfg.headless.world == "mines")
    check("config.ppo_steps", cond=cfg.ppo.num_steps == PpoParams().num_steps)


def test_catalog() -> None:
    for skill in SKILLS:
        for d in (0, 3):
            for seed in range(_CATALOG_SEEDS):
                room = build_cave(skill=skill, difficulty=d, seed=seed)
                check(
                    f"cave.{skill.value}.d{d}.s{seed}.legal",
                    cond=problem(room) is None,
                    detail=problem(room) or "",
                )
                check(
                    f"cave.{skill.value}.d{d}.s{seed}.cave",
                    cond=steel_ratio(room.tiles) == 0.0
                    and _AIR_RATIO_LO <= air_ratio(room.tiles) <= _AIR_RATIO_HI,
                    detail=f"steel={steel_ratio(room.tiles):.3f} air={air_ratio(room.tiles):.3f}",
                )
    big = build_cave(skill=Skill.GAP, difficulty=3, seed=42)
    check("cave.nre3", cond=big.width == _CAVE_BIG_WIDTH and encode(big).startswith("NRE3:"))
    a = build_cave(skill=Skill.LAVA, difficulty=2, seed=1)
    b = build_cave(skill=Skill.LAVA, difficulty=2, seed=2)
    check("cave.jitter", cond=a.tiles != b.tiles)
    compose = build_cave(skill=Skill.GAP, difficulty=2, seed=9, second=Skill.LAVA)
    check("cave.compose_lava", cond=_LAVA_MATERIAL in compose.tiles and problem(compose) is None)
    workshop = build_workshop_drill(difficulty=0, seed=7)
    check(
        "cave.workshop_drill",
        cond=workshop.name.startswith("workshop_") and problem(workshop) is None,
        detail=problem(workshop) or "",
    )
    curr = Curriculum(failure_p=0.0)
    rng = random.Random(1)
    seen: set[Skill] = set()
    mixes: set[MixKind] = set()
    for _ in range(_CURRICULUM_ROUNDS):
        assign = curr.sample(rng)
        seen.add(assign.skill)
        mixes.add(assign.mix)
        curr.observe(
            Outcome(
                skill=assign.skill,
                difficulty=assign.difficulty,
                seed=assign.seed,
                mix=assign.mix,
                success=True,
                reason="success",
                blueprint=assign.blueprint,
            )
        )
    check("curriculum.all_skills", cond=seen == set(SKILLS))
    check("curriculum.has_rehearsal", cond=MixKind.REHEARSAL in mixes)
    hold = Curriculum(failure_p=0.0)
    seeds = {hold.sample(random.Random(0)).seed for _ in range(_HELDOUT_SAMPLES)}
    check("curriculum.heldout", cond=seeds.isdisjoint(hold.evaluate_seeds()))
    eval_hold = Curriculum(held_out=True)
    eval_rng = random.Random(0)
    eval_seeds = {eval_hold.sample(eval_rng).seed for _ in range(_HELDOUT_SAMPLES)}
    check(
        "curriculum.heldout_eval",
        cond=eval_seeds <= set(eval_hold.evaluate_seeds()) and len(eval_seeds) > 1,
    )
    c0, c1 = (Curriculum(failure_p=0.0), Curriculum(failure_p=0.0))
    r0, r1 = (random.Random(0), random.Random(1))
    stream0 = [c0.sample(r0).seed for _ in range(8)]
    stream1 = [c1.sample(r1).seed for _ in range(8)]
    check("curriculum.worker_streams", cond=stream0 != stream1, detail=f"{stream0} vs {stream1}")
    fail = Curriculum(failure_p=1.0, workshop_p=0.0)
    snap_room = build_cave(skill=Skill.ENEMIES, difficulty=1, seed=3)
    snap_bp = encode(snap_room)
    for skill in SKILLS:
        if skill is Skill.ENEMIES:
            continue
        fail.observe(
            Outcome(
                skill=skill,
                difficulty=0,
                seed=0,
                mix=MixKind.FRONTIER,
                success=True,
                reason="success",
                blueprint=snap_bp,
            )
        )
    fail.observe(
        Outcome(
            skill=Skill.ENEMIES,
            difficulty=1,
            seed=3,
            mix=MixKind.FRONTIER,
            success=False,
            reason="died",
            blueprint=snap_bp,
            snap_text="player:8.00,40.00,3.00",
        )
    )
    starts = {fail.sample(random.Random(i)).start for i in range(20)}
    check("curriculum.failure_restart", cond=StartKind.FAILURE in starts)
    check("catalog.roundtrip", cond=decode(encode(big)).spawn == big.spawn)


def test_gym_space_contains() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        env = CourseEnv(SimGame(Path(tmp)), action_repeat=1)
        obs, _info = env.reset(seed=0)
        check("gym.obs_contains", cond=bool(env.observation_space.contains(obs)))
        sample = env.action_space.sample()
        check("gym.action_contains", cond=bool(env.action_space.contains(sample)))
        env.close()


def test_ppo_update() -> None:
    env = CourseEnv(SimGame(_scratch / "ppo"), room=1)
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
                info={"depth": 0, "room": 1, "room_count": 1, "skill": "gap", "difficulty": 0},
            )
        )
    check("ppo.ready", cond=agent.ready_to_update())
    metrics = agent.update()
    check(
        "ppo.metrics",
        cond="policy_loss" in metrics
        and "batch_steps" in metrics
        and "explained_var" in metrics
        and "clipfrac" in metrics,
    )
    critic = agent_class("ppo")(
        env.observation_space,
        env.action_space,
        {
            "hidden": 32,
            "num_steps": _PPO_ROLLOUT,
            "epochs": 1,
            "minibatch_size": 4,
            "skill_critic": True,
        },
        0,
    )
    for i in range(_PPO_ROLLOUT):
        action = critic.act(obs, explore=False)
        critic.observe(
            Transition(
                obs=obs,
                action=action,
                reward=0.05,
                next_obs=obs,
                terminated=i == _PPO_ROLLOUT - 1,
                truncated=False,
                info={"depth": 0, "skill": "lava", "difficulty": 2},
            )
        )
    check("ppo.skill_critic.ready", cond=critic.ready_to_update())
    skill_metrics = critic.update()
    check("ppo.skill_critic.metrics", cond="explained_var" in skill_metrics)
    info = {"depth": 0, "room": 1, "room_count": 1, "skill": "gap", "difficulty": 0}
    action = agent.act(obs, explore=False)
    shared = {"obs": obs, "action": action, "reward": 1.0, "next_obs": obs, "info": info}
    _, ret_term = agent._gae([Transition(**shared, terminated=True, truncated=False)])
    _, ret_trunc = agent._gae([Transition(**shared, terminated=False, truncated=True)])
    _, ret_live = agent._gae([Transition(**shared, terminated=False, truncated=False)])
    check("ppo.peb.term_is_r", cond=abs(ret_term[0] - 1.0) < _REWARD_EPS)
    check("ppo.peb.trunc_is_live", cond=abs(ret_trunc[0] - ret_live[0]) < _GAE_EPS)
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
        "skill": "gap",
        "difficulty": 0,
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
    check("ppo.count.first", cond=abs(count_rewards[0] - 1.0) < _REWARD_EPS)
    check("ppo.count.second", cond=abs(count_rewards[1] - 0.5**0.5) < _REWARD_EPS)
    env.close()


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
            check("channel.lockstep", cond=pkt.frame >= 0 and ch.seq >= 1)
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
        check("channel.read_packet", cond=pkt.x == _PACKET_FIXTURE_X)
        sent = ch.send(StepCommand(mask=button_mask(MOVEMENT_ACTIONS[2]), repeat=4))
        text = (channel_dir / "noita_rl_act.txt").read_text(encoding="ascii").strip()
        mask = button_mask(MOVEMENT_ACTIONS[2])
        check("channel.act_file", cond=text == f"{sent} {mask} -1 4 0 0 -1")


def main() -> int:
    print("=== RL verification (Python + manufactured events) ===\n")
    test_fixture()
    test_load_course_and_config()
    test_catalog()
    test_sensor_and_spaces()
    test_manufactured_episodes()
    test_reason_stats()
    test_probe_findings()
    test_action_echo_masks()
    test_button_state_checks()
    test_aim_echo_checks()
    test_flat_room_checks()
    test_course_env_loop()
    test_trace_csv()
    test_agents()
    test_ppo_update()
    test_gym_space_contains()
    test_channel_lockstep()
    test_file_channel_roundtrip()
    print(f"\n=== {_tally.passed} passed, {_tally.failed} failed ===")
    return 1 if _tally.failed else 0


if __name__ == "__main__":
    sys.exit(main())
