import csv
import random
import shutil
import sys
import tempfile
import threading
import time
import zlib
from base64 import b64decode
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path

import numpy as np
import torch

from noita_rl.agents.base import Transition
from noita_rl.agents.ppo import PpoAgent, _mean_present, aim_blocked, mlp, outlook
from noita_rl.agents.random_agent import RandomAgent
from noita_rl.agents.registry import agent_class, load_agent
from noita_rl.benchmark import suite, suite_hash
from noita_rl.catalog.cave import (
    SKILLS,
    Skill,
    air_ratio,
    build_cave,
    build_mine,
    build_range,
    build_wand,
    build_workshop_drill,
    steel_ratio,
)
from noita_rl.catalog.curriculum import Curriculum, MixKind, Outcome, StartKind
from noita_rl.catalog.load import load_course
from noita_rl.catalog.nre3 import Material, Room, decode, encode, problem
from noita_rl.cli.compare_cmd import grouped_stats, reason_stats
from noita_rl.cli.replay_cmd import attempt_world, find_attempt
from noita_rl.combat import (
    ACTION_HEAD_SIZES,
    ALT_LOAD,
    FIRE_OFF,
    MOVE_RIGHT,
    MOVEMENT_ACTIONS,
    SHOP_HEAD_INDEX,
    combat_from_buttons,
    combat_to_wire,
    idle_combat_action,
    polar_aim_unit,
)
from noita_rl.curriculum import make_curriculum, sample_task
from noita_rl.env import CourseEnv
from noita_rl.env_params import HeadlessEnvParams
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
from noita_rl.game.exe_patch import PATCHES, TEXT_ADDRESS, patch_exe, undo_edits
from noita_rl.game.fixture import build_packet_bytes, self_check
from noita_rl.game.headless import HeadlessGame
from noita_rl.game.headless_instance import NoitaInstance
from noita_rl.game.session import open_headless
from noita_rl.game.sim import SimGame
from noita_rl.game.step import StepCommand
from noita_rl.generator import make_room
from noita_rl.journal.rows import by_difficulty
from noita_rl.levels.level import from_room
from noita_rl.settings import Settings
from noita_rl.spaces import (
    BIOMES,
    BUTTONS,
    DEPTH_INDEX,
    ENEMY_IN_SIGHT,
    ENEMY_START,
    ITEM_FEATURES,
    ITEM_START,
    MAP_PATCH,
    MAP_START,
    MEMORY_START,
    PACKET_BYTES,
    RAY_START,
    SENSOR_VECTOR_SIZE,
    SHOT_FEATURES,
    SHOT_START,
    WAND_POWERS,
    AgentPacket,
    Item,
    ItemKind,
    Objective,
    Reason,
    Shot,
    Target,
    parse_packet,
    sensor_vector,
)
from noita_rl.training.games import GamePool
from noita_rl.training.trainer import Trainer
from noita_rl.world import WORLD_SUITES, WorldEnv, parse_stats, world_suite_hash

_REWARD_EPS = 1e-6
_RETURN_EPS = 1e-9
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
_GAE_EPS = 1e-5
_BATCH_ROWS = 64
_SLOW_STEP_S = 0.05
_POOL_STEPS = 300
_MEMORY_END = 40
_POOL_LEAD = 5
_TRAIN_STEPS = 400
_EXPERTS = 4
_EXPERT_HOLD = 8
_PARSE_DEPTH = 12.0
_PARSE_COALMINE = 40
_DIFFICULTY_BIN = 0.2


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


def _closed_floor(room: Room) -> bool:
    above = room.goal.y0 - 1
    return all(room.tiles[above * room.width + x] != Material.AIR for x in range(room.width))


def test_fixture() -> None:
    errors = self_check()
    check("fixture.self_check", not errors, "; ".join(errors))
    raw = build_packet_bytes()
    check("fixture.packet_bytes", len(raw) == PACKET_BYTES, f"len {len(raw)}")
    check("fixture.parse_round_trip", parse_packet(raw).has_goal)
    packet = parse_packet(raw)
    check("fixture.own_kills", (packet.own_kills, packet.own_damage) == (2, 1.5))
    check("fixture.bag", (packet.bag, packet.free_slots) == (1, 2))
    load = idle_combat_action()
    load[5] = ALT_LOAD
    mask = combat_to_wire(load)[0]
    check("combat.load", mask == 1 << BUTTONS.index("load"), str(mask))
    check("fixture.wands", packet.wands[:2] == ((0.12, 0, 0, 512, 20), (5.0, 60, 60, 180, 3)))
    check("fixture.shots", packet.shots == [Shot(30.0, -20.0, -250.0, 100.0, 60, 90, 1)])
    unshot = np.flatnonzero(sensor_vector(replace(packet, shots=[])) != sensor_vector(packet))
    check("sensor.shots", unshot.tolist() == list(range(SHOT_START, SHOT_START + SHOT_FEATURES)))
    ground = Item(-40.0, 5.0, ItemKind.WAND, 230, (12.0, 10, 5, 300, 8))
    check("fixture.items", packet.items == [ground], str(packet.items))
    bare = sensor_vector(replace(packet, items=[]))
    check("sensor.items", not bare[ITEM_START : ITEM_START + ITEM_FEATURES].any())
    rich = np.flatnonzero(sensor_vector(replace(packet, gold=230)) != sensor_vector(packet))
    check("sensor.item_affordable", rich.tolist() == [ITEM_START + 4], str(rich))
    seen = np.flatnonzero(sensor_vector(packet)[MAP_START:]).tolist()
    check("sensor.map", seen == [0, 2, 1023], str(seen))
    check("sensor.map_kinds", (*packet.terrain[:4], packet.terrain[-1]) == (2, 0, 1, 0, 2))
    empty = replace(packet, wands=(packet.wands[0], (0.0,) * 5, *packet.wands[2:]))
    check("sensor.other_wand", (sensor_vector(empty) != sensor_vector(packet)).sum() == WAND_POWERS)


def test_sensor_and_spaces() -> None:
    packet = packet_from_fixture()
    vec = sensor_vector(packet)
    check("sensor.dim", vec.shape == (SENSOR_VECTOR_SIZE,))
    check("sensor.finite", bool(np.all(np.isfinite(vec))))
    for name in ("air", "flight", "x", "y"):
        changed = sensor_vector(replace(packet, **{name: getattr(packet, name) / 2})) != vec
        check(f"sensor.{name}", changed.sum() == 1)
    areas = [sensor_vector(replace(packet, biome_id=biome)) for biome in range(BIOMES)]
    hot = [area[DEPTH_INDEX + 1 : DEPTH_INDEX + 1 + BIOMES] for area in areas]
    check("sensor.biome", np.array_equal(hot, np.eye(BIOMES)))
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
    env = CourseEnv(SimGame(_scratch / "sim"), room=1, action_repeat=4)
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
    skill_rows = [
        {**rows[0], "skill": "gap", "is_success": "False"},
        {**rows[1], "skill": "gap", "is_success": "False"},
        {**rows[2], "skill": "lava", "is_success": "False"},
        {**rows[3], "skill": "gap", "is_success": "True"},
    ]
    skills = {row.reason: row for row in grouped_stats(skill_rows, "skill")}
    check(
        "compare.gap_success",
        skills["gap"].successes == _GAP_SKILL_WINS and skills["gap"].count == _GAP_SKILL_TOTAL,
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
    check("probe.living_cost", held["living_cost"])
    check("probe.fail_fast", held["fail_fast"])
    check("probe.success_ranks", held["success_ranks"])
    check("probe.goal_shaping", held["goal_shaping"])
    check("probe.run_ok", not probe_run_checks(traces))
    broken = dict(traces)
    broken["left"] = ProbeTrace("left", "timeout", -0.09, 90, 6.0, 20.0, 100.0, 4.0, 0, 0, 0, 0)
    lava = dict(traces)
    lava["right_short"] = ProbeTrace(
        "right_short", "none", -0.2, 30, 2.0, 50.0, 100.0, 3.5, 0, 0, 0, 0
    )
    lava_held = {row.name: row.held for row in probe_findings(lava, course="lava")}
    check("probe.lava_hurts", lava_held["lava_hurts"])
    check("probe.run_catches_left", bool(probe_run_checks(broken)))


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


def test_flat_room_checks() -> None:
    good = packet_from_fixture()
    check("flat.checks_ok", not flat_room_checks(good))
    bad_pkt = replace(good, enemies_alive=1)
    check("flat.checks_catch", bool(flat_room_checks(bad_pkt)))


def test_agents() -> None:
    packet = packet_from_fixture()
    obs = sensor_vector(packet)
    env_stub = CourseEnv(SimGame(_scratch / "agents"), room=1)
    rnd = RandomAgent(env_stub.observation_space, env_stub.action_space, seed=0)
    a = rnd.act(obs)
    check("random_agent.act", env_stub.action_space.contains(a))
    agent = agent_class("ppo")(env_stub.observation_space, env_stub.action_space, {}, 0)
    b = agent.act(obs)
    check("ppo.act", env_stub.action_space.contains(b))


def test_load_course_and_config() -> None:
    rooms = load_course("flat,step")
    check("course.flat_step", len(rooms) == _COURSE_PAIR_LEN)
    check("course.room_tokens", all(r.startswith("NRE") for r in rooms))
    skills = load_course("skills")
    check("course.skills_boot", len(skills) == 1 and skills[0].startswith("NRE"))
    repo = Path(__file__).resolve().parents[2]
    cfg = Settings.from_toml(repo / "configs" / "ppo_mines.toml")
    check("config.num_envs", cfg.num_envs == _TRAIN_NUM_ENVS)
    check("config.world", cfg.headless.world == "mines")
    check("config.fast", cfg.headless.fast)
    cost = [
        Settings.from_toml(repo / "configs" / f"transfer_memory_{name}.toml").headless.own_blast
        for name in ("shop", "blast", "blast_high")
    ]
    check("config.own_blast", cost[0] == 0.0 and cost[0] < cost[1] < cost[2], str(cost))


def _way_down(room: Room) -> bool:
    todo, seen = [room.spawn - 1], {room.spawn - 1}
    while todo:
        cell = todo.pop()
        if cell // room.width >= room.goal.y0:
            return True
        for near in (cell - 1, cell + 1, cell - room.width, cell + room.width):
            if near not in seen and room.tiles[near] in (Material.AIR, Material.WATER):
                seen.add(near)
                todo.append(near)
    return False


def test_catalog() -> None:
    for skill in SKILLS:
        for d in (0, 3):
            for seed in range(_CATALOG_SEEDS):
                room = build_cave(skill=skill, difficulty=d, seed=seed)
                check(
                    f"cave.{skill.value}.d{d}.s{seed}.legal",
                    problem(room) is None,
                    problem(room) or "",
                )
                check(
                    f"cave.{skill.value}.d{d}.s{seed}.cave",
                    steel_ratio(room.tiles) == 0.0
                    and _AIR_RATIO_LO <= air_ratio(room.tiles) <= _AIR_RATIO_HI,
                    f"steel={steel_ratio(room.tiles):.3f} air={air_ratio(room.tiles):.3f}",
                )
    for d in range(4):
        mines = [build_mine(difficulty=d, seed=seed) for seed in range(100)]
        check(f"mine.d{d}.legal", all(problem(room) is None for room in mines))
        check(f"mine.d{d}.way_down", all(_way_down(room) for room in mines))
        ranges = [build_range(difficulty=d, seed=seed) for seed in range(100)]
        check(f"range.d{d}.legal", all(problem(room) is None for room in ranges))
        check(f"range.d{d}.enemies", all(len(room.objects) == d + 1 for room in ranges))
        wands = [build_wand(difficulty=d, seed=seed) for seed in range(100)]
        check(f"wand.d{d}.legal", all(problem(room) is None for room in wands))
        check(
            f"wand.d{d}.shuffled",
            {room.name[-2] in "123" for room in wands if "_far_" in room.name} == {True, False},
        )
        check(f"wand.d{d}.closed_floor", all(_closed_floor(room) for room in wands if room.goal))
    big = build_cave(skill=Skill.GAP, difficulty=3, seed=42)
    check("cave.nre3", big.width == _CAVE_BIG_WIDTH and encode(big).startswith("NRE3:"))
    a = build_cave(skill=Skill.LAVA, difficulty=2, seed=1)
    b = build_cave(skill=Skill.LAVA, difficulty=2, seed=2)
    check("cave.jitter", a.tiles != b.tiles)
    compose = build_cave(skill=Skill.GAP, difficulty=2, seed=9, second=Skill.LAVA)
    check("cave.compose_lava", _LAVA_MATERIAL in compose.tiles and problem(compose) is None)
    workshop = build_workshop_drill(difficulty=0, seed=7)
    check(
        "cave.workshop_drill",
        workshop.name.startswith("workshop_") and problem(workshop) is None,
        problem(workshop) or "",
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
    check("curriculum.all_skills", seen == set(SKILLS))
    check("curriculum.has_rehearsal", MixKind.REHEARSAL in mixes)
    hold = Curriculum(failure_p=0.0)
    seeds = {hold.sample(random.Random(0)).seed for _ in range(_HELDOUT_SAMPLES)}
    check("curriculum.heldout", seeds.isdisjoint(hold.evaluate_seeds()))
    c0, c1 = Curriculum(failure_p=0.0), Curriculum(failure_p=0.0)
    r0, r1 = random.Random(0), random.Random(1)
    stream0 = [c0.sample(r0).seed for _ in range(8)]
    stream1 = [c1.sample(r1).seed for _ in range(8)]
    check("curriculum.worker_streams", stream0 != stream1, f"{stream0} vs {stream1}")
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
    check("curriculum.failure_restart", StartKind.FAILURE in starts)
    check("catalog.roundtrip", decode(encode(big)).spawn == big.spawn)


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


def test_holy_starts() -> None:
    params = HeadlessEnvParams(world="mines", holy_every=4)
    games = [open_headless(_scratch, _scratch / "holy", params, index=i).game for i in range(8)]
    spots = [game._instance.holy for game in games]
    check("headless.holy_every", spots == [True, False, False, False] * 2, str(spots))
    off = open_headless(_scratch, _scratch / "holy", HeadlessEnvParams(world="mines"), index=0)
    check("headless.holy_off", not off.game._instance.holy)
    both = HeadlessEnvParams(world="mines", holy_every=4, bomb_every=4)
    games = [open_headless(_scratch, _scratch / "holy", both, index=i).game for i in range(8)]
    spots = [(game._instance.holy, game._instance.bomb) for game in games]
    expected = [(True, False), (False, False), (False, False), (False, True)] * 2
    check("headless.bomb_every", spots == expected, str(spots))
    check("headless.bomb_off", not off.game._instance.bomb)


def test_stall_limit() -> None:
    env = CourseEnv(SimGame(_scratch / "stall"), action_repeat=4, stall_limit=3)
    env.reset(seed=0)
    still = np.zeros(len(env.action_space.nvec), dtype=np.int64)
    ends = [env.step(still)[3:] for _ in range(3)]
    check("gym.stall_waits", not ends[0][0] and not ends[1][0])
    check("gym.stall_ends", ends[2][0] and ends[2][1]["reason"] == "stalled")
    env.reset()
    check("gym.stall_resets", not env.step(still)[3])


def test_end_costs() -> None:
    totals = {}
    for costs in ({}, {"death_cost": 1.0, "move_cost": 0.001, "stall_cost": 2.0}):
        for end in (Reason.DIED, Reason.TIMEOUT, None):
            game = SimGame(_scratch / "costs")
            env = CourseEnv(game, action_repeat=4, stall_limit=3, **costs)
            env.reset(seed=0)
            still = np.zeros(len(env.action_space.nvec), dtype=np.int64)
            total = env.step(still)[1]
            if end is None:
                total += env.step(still)[1] + env.step(still)[1]
            else:
                step = game.step
                game.step = lambda command, step=step, end=end: replace(
                    step(command), terminal=True, reason=end
                )
                total += env.step(still)[1]
            totals[bool(costs), end] = total
    extra = [round(totals[True, end] - totals[False, end], 6) for end in (2, 4, None)]
    check("gym.end_costs", extra == [-1.002, -0.002, -2.002], str(extra))


def test_world_memory() -> None:
    course = CourseEnv(SimGame(_scratch / "course"), action_repeat=4)
    world = WorldEnv(SimGame(_scratch / "world"), action_repeat=4)
    right = combat_from_buttons(("right",))
    seen = [(course.reset()[0], world.reset()[0])]
    seen += [(course.step(right)[0], world.step(right)[0]) for _ in range(40)]
    check("world.memory", all(np.array_equal(a, b) for a, b in seen))
    check("world.memory_fills", seen[-1][1][MEMORY_START:MAP_START].sum() > 1)


def test_crash_count() -> None:
    game = HeadlessGame(NoitaInstance(_scratch / "game", _scratch / "crash", []))
    game.restarts = 3
    counts = []
    for terminal in (False, True):
        packet = packet_from_fixture(terminal=terminal)
        game._act = lambda _command, packet=packet: packet
        game.step(StepCommand(repeat=1))
        counts.append(game.restarts)
    check("headless.crashes_in_a_row", counts == [3, 0], str(counts))


def test_replay() -> None:
    env = CourseEnv(SimGame(_scratch / "replay"), random_world=True, rng_seed=3)
    seeds = [env.reset()[1]["seed"] for _ in range(2)]
    header = "step,env,steps,terminal,x,y,move,vert,aim_bin,aim_r,fire,alt,wand,shop"
    ends = [(3, 4, False), (0, 4, False), (3, 8, True), (3, 4, False), (3, 8, False)]
    ends += [(3, 8, False), (3, 4, False)]
    rows = [
        f"{step},{env_id},{steps},{terminal},{step}.0,0.0,2,0,0,0,0,0,0,0"
        for step, (env_id, steps, terminal) in enumerate(ends, 1)
    ]
    trace = _scratch / "replay.csv"
    trace.write_text("\n".join([header, *rows]) + "\n", encoding="utf-8")
    attempt = find_attempt(trace, 5)
    check("replay.attempt", (attempt.env_id, attempt.number) == (3, 2))
    check("replay.moves", [move.step for move in attempt.moves] == [4, 5, 6])
    check("replay.world", attempt_world(attempt.env_id, attempt.number) == seeds[1])
    env.reset(options={"world_seed": seeds[0]})
    check("replay.world_set", env.game.world_seed == seeds[0])


def test_workshop_step() -> None:
    env = CourseEnv(SimGame(_scratch / "workshop"), action_repeat=4)
    env.reset(seed=0)
    env._packet = replace(env._packet, in_workshop=True)
    *_, truncated, info = env.step(env.action_space.sample())
    check("gym.workshop_step", not truncated, info["reason"])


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
    check("ppo.ready", agent.ready_to_update())
    metrics = agent.update()
    check(
        "ppo.metrics",
        "policy_loss" in metrics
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
    check("ppo.skill_critic.ready", critic.ready_to_update())
    skill_metrics = critic.update()
    check("ppo.skill_critic.metrics", "explained_var" in skill_metrics)
    info = {"depth": 0, "room": 1, "room_count": 1, "skill": "gap", "difficulty": 0}
    action = agent.act(obs, explore=False)
    shared = {"obs": obs, "action": action, "reward": 1.0, "next_obs": obs, "info": info}
    _, ret_term = agent._gae([Transition(**shared, terminated=True, truncated=False)])
    _, ret_trunc = agent._gae([Transition(**shared, terminated=False, truncated=True)])
    _, ret_live = agent._gae([Transition(**shared, terminated=False, truncated=False)])
    check("ppo.peb.term_is_r", abs(ret_term[0] - 1.0) < _REWARD_EPS)
    check("ppo.peb.trunc_is_live", abs(ret_trunc[0] - ret_live[0]) < _GAE_EPS)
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
    check("ppo.count.first", abs(count_rewards[0] - 1.0) < _REWARD_EPS)
    check("ppo.count.second", abs(count_rewards[1] - 0.5**0.5) < _REWARD_EPS)
    env.close()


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
    actions = agent.act_batch(obs, range(len(obs)))
    shop, combat = actions[::2], actions[1::2]
    check("ppo.batch_legal", all(env.action_space.contains(row) for row in actions))
    check("ppo.batch_shop", not shop[:, :SHOP_HEAD_INDEX].any())
    check("ppo.batch_combat", not combat[:, SHOP_HEAD_INDEX].any())
    check("ppo.batch_aim", not combat[combat[:, 4] == FIRE_OFF][:, 2:4].any())
    env.close()


def test_aim_blocked() -> None:
    ahead = [Target(20.0, -30.0, 1.0), Target(40.0, 0.0, 1.0)]
    kinds = {"second": (1, 2 + ENEMY_IN_SIGHT), "none": (1, 2), "both": (5, 6)}
    allowed = {}
    for name, enemy_kinds in kinds.items():
        packet = replace(packet_from_fixture(), enemies=ahead, enemy_kinds=enemy_kinds)
        blocked = aim_blocked(torch.as_tensor(sensor_vector(packet))[None, :])[0]
        allowed[name] = [i for i in range(24) if not blocked[i]]
    check("ppo.aim_second", allowed["second"] == [0, 1, 23], str(allowed["second"]))
    check("ppo.aim_nearest", allowed["both"] == [19, 20, 21], str(allowed["both"]))
    check("ppo.aim_free", len(allowed["none"]) == len(range(24)))
    env = _sim_env(_scratch / "aim", 4)
    agent = agent_class("ppo")(env.observation_space, env.action_space, {}, 0)
    packet = replace(packet_from_fixture(), enemies=ahead, enemy_kinds=kinds["second"])
    actions = agent.act_batch(np.stack([sensor_vector(packet)] * 200), range(200))
    fired = actions[actions[:, 4] != FIRE_OFF]
    check("ppo.aim_sampled", set(fired[:, 2].tolist()) == {0, 1, 23})
    env.close()


def test_ppo_empty_slots() -> None:
    encoder = mlp([4, 8, 8])
    slots = torch.randn(_BATCH_ROWS, 6, 4)
    slots[::2, :, 2] = 0.0
    present = (slots[:, :, 2:3] > 0).float()
    expected = (encoder(slots) * present).sum(dim=1) / present.sum(dim=1).clamp(min=1)
    check("ppo.empty_slots", torch.allclose(_mean_present(encoder, slots), expected, atol=1e-5))


def test_ppo_attention() -> None:
    env = _sim_env(_scratch / "attention", 4)
    agents = [
        agent_class("ppo")(
            env.observation_space, env.action_space, {"hidden": 32, "attention": attention}, 0
        )
        for attention in (False, True)
    ]
    mean, attending = (agent.encoder for agent in agents)
    obs = torch.randn(_BATCH_ROWS, env.observation_space.shape[0])
    obs[0, ENEMY_START:RAY_START] = 0.0
    start = attending(obs)
    check("ppo.attention_starts_as_mean", torch.allclose(mean(obs), start, atol=1e-5))
    start.square().sum().backward()
    learnt = [p.grad for p in attending.queries.parameters()]
    check("ppo.attention_learns", all(g.isfinite().all() and g.any() for g in learnt))
    agents[1].optimizer.step()
    check("ppo.attention_used", not torch.allclose(attending(obs), start, atol=1e-3))
    env.close()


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


def test_ppo_memory() -> None:
    env = _sim_env(_scratch / "memory", 4)
    config = {"hidden": 32, "num_steps": 100, "epochs": 1, "memory": True}
    agent = agent_class("ppo")(env.observation_space, env.action_space, config, 0)
    agent.num_envs = 2
    obs = np.random.default_rng(0).normal(size=(2, env.observation_space.shape[0]))
    obs = obs.astype(np.float32)
    for step in range(100):
        actions = agent.act_batch(obs, [0, 1])
        for env_id in (0, 1):
            ended = env_id == 0 and step == _MEMORY_END
            played = Transition(
                obs[env_id],
                actions[env_id],
                0.0,
                obs[env_id],
                ended,
                truncated=False,
                env_id=env_id,
            )
            agent.observe(played)
    windows = agent._take_windows()
    acted = torch.stack([step.info["memory"][1] for window in windows for step in window])
    check("ppo.memory_resets", not windows[0][_MEMORY_END + 1].info["memory"][0].any())
    batch = agent._flatten(windows)
    everything = batch.recall(np.arange(len(batch.chunks)))
    replayed = agent._remember(agent.encoder(batch.obs), *everything)
    check("ppo.memory_replay", torch.allclose(acted[-1], replayed[-1], atol=0.05))
    check("ppo.memory_differs", not torch.allclose(acted[100], acted[-1], atol=1e-3))
    env.close()


def test_ppo_map() -> None:
    env = _sim_env(_scratch / "map", 4)
    agent = agent_class("ppo")(env.observation_space, env.action_space, {"hidden": 32}, 0)
    obs = np.random.default_rng(0).normal(size=(4, env.observation_space.shape[0]))
    obs = obs.astype(np.float32)
    obs[:, MAP_START:] = 0.0
    walls = obs.copy()
    walls[:, MAP_START:] = np.random.default_rng(1).integers(3, size=walls[:, MAP_START:].shape) / 2
    clear, seen = (agent._normalize(rows, update=False) for rows in (obs, walls))
    check("ppo.map_raw", np.array_equal(seen[:, MAP_START:].numpy(), walls[:, MAP_START:]))
    check("ppo.map_silent", torch.equal(agent.encoder(clear), agent.encoder(seen)))
    for _ in range(2):
        agent.optimizer.zero_grad()
        agent.encoder(seen).sum().backward()
        agent.optimizer.step()
    check("ppo.map_learns", all(p.grad.any() for p in agent.encoder.map.parameters()))
    check("ppo.map_used", not torch.allclose(agent.encoder(clear), agent.encoder(seen)))
    env.close()


def _expert_moves(agent: PpoAgent, rows: np.ndarray, *, explore: bool) -> np.ndarray:
    agent.start_episode()
    return np.stack([agent.act(obs, explore=explore, env_ids=[0, 1], frozen=True) for obs in rows])


def _expert_update(agent: PpoAgent, rows: np.ndarray) -> dict[str, float]:
    agent.num_envs = 2
    rewards = np.random.default_rng(1).normal(size=len(rows))
    for step, (obs, reward) in enumerate(zip(rows, rewards, strict=True)):
        actions = agent.act_batch(obs, [0, 1])
        for env_id in (0, 1):
            played = Transition(
                obs[env_id],
                actions[env_id],
                float(reward),
                obs[env_id],
                terminated=env_id == 0 and step == _EXPERT_HOLD,
                truncated=False,
                env_id=env_id,
            )
            agent.observe(played)
    return agent.update()


_PLAIN = {"hidden": 32, "num_steps": _MEMORY_END, "epochs": 2, "memory": True}
_ROUTED = {**_PLAIN, "experts": _EXPERTS, "expert_width": 32}


def _expert_rows(env: CourseEnv) -> np.ndarray:
    rows = np.random.default_rng(0).normal(size=(_MEMORY_END, 2, env.observation_space.shape[0]))
    return rows.astype(np.float32)


def test_ppo_experts() -> None:
    env = _sim_env(_scratch / "experts", 4)
    plain_config, config, rows = _PLAIN, _ROUTED, _expert_rows(env)

    def make(settings: dict[str, object]) -> PpoAgent:
        return agent_class("ppo")(env.observation_space, env.action_space, settings, 0)

    plain, fresh = make(plain_config), make(config)
    sampled = _expert_moves(plain, rows, explore=True)
    check(
        "ppo.experts_start_as_plain",
        np.array_equal(sampled, _expert_moves(fresh, rows, explore=True)),
    )
    plain.save(_scratch / "experts" / "plain")
    loaded = load_agent(_scratch / "experts" / "plain", env.observation_space, env.action_space)
    check("ppo.experts_old_save", loaded.experts is None)
    late = make(config)
    late.load_weights(_scratch / "experts" / "plain")
    greedy = _expert_moves(plain, rows, explore=False)
    check(
        "ppo.experts_on_old_save", np.array_equal(greedy, _expert_moves(late, rows, explore=False))
    )
    torch.manual_seed(0)
    for expert in late.experts:
        torch.nn.init.normal_(expert[-1].weight, std=4.0)
    torch.nn.init.constant_(late.router.bias[0], 50.0)
    check("ppo.experts_used", not np.array_equal(greedy, _expert_moves(late, rows, explore=False)))
    late.knocked = {1, 2, 3}
    check(
        "ppo.experts_others_off",
        not np.array_equal(greedy, _expert_moves(late, rows, explore=False)),
    )
    late.knocked = {0}
    check("ppo.experts_knocked", np.array_equal(greedy, _expert_moves(late, rows, explore=False)))
    late.knocked, late.shuffled = set(), True
    _expert_moves(late, rows, explore=False)
    check("ppo.experts_shuffle_one", late.controls == {0: 0, 1: 0}, str(late.controls))
    mixed = make(config)
    mixed.shuffled = True
    mixed.start_episode()
    seen = []
    for obs in rows:
        mixed.act(obs[:1], env_ids=[0], frozen=True)
        seen.append((mixed._routes[0][1], mixed.controls[0]))
    own, control = zip(*seen, strict=True)
    kept = all(control[t] == control[t - 1] for t in range(1, len(own)) if own[t] == own[t - 1])
    drawn = all(control[t] in own[: t + 1] for t in range(len(own)))
    check("ppo.experts_shuffle_keeps_timing", kept and drawn and len(set(own)) > 1, str(seen))
    env.close()


def test_ppo_experts_learn() -> None:
    env = _sim_env(_scratch / "experts_learn", 4)
    plain_config, config, rows = _PLAIN, _ROUTED, _expert_rows(env)

    def make(settings: dict[str, object]) -> PpoAgent:
        return agent_class("ppo")(env.observation_space, env.action_space, settings, 0)

    learner = make({**config, "switch_cost": 0.1, "balance": 0.1})
    before = [p.clone() for p in (*learner.experts.parameters(), *learner.router.parameters())]
    learner.act(rows[0], env_ids=[0, 1])
    check("ppo.experts_act_learns_stats", learner._rms.count > 1)
    learner.start_episode()
    learner.observe = lambda played, observe=learner.observe: (
        observe(played),
        lives.append(played),
    )
    lives: list[Transition] = []
    metrics = _expert_update(learner, rows)
    first = [played.info["expert"][0] for played in lives if played.env_id == 0]
    check(
        "ppo.experts_new_life",
        first[_EXPERT_HOLD + 1] == -1 and min(first[1 : _EXPERT_HOLD + 1]) >= 0,
    )
    after = [*learner.experts.parameters(), *learner.router.parameters()]
    moved = [not torch.equal(a, b) for a, b in zip(before, after, strict=True)]
    check("ppo.experts_learn", all(moved), str(moved))
    shares = sum(metrics[f"router/share_{index}"] for index in range(_EXPERTS))
    check("ppo.experts_metrics", abs(shares - 1.0) < _GAE_EPS and "router/switch" in metrics)
    held = make({**config, "expert_hold": _EXPERT_HOLD})
    held.start_episode()
    routes = []
    for obs in rows[: 3 * _EXPERT_HOLD]:
        held.act(obs[:1], env_ids=[0], frozen=True)
        routes.append(held._routes[0])
    chose = [route[2] for route in routes]
    same = all(route[1] == routes[t - t % _EXPERT_HOLD][1] for t, route in enumerate(routes))
    check("ppo.experts_hold", chose == ([True] + [False] * (_EXPERT_HOLD - 1)) * 3 and same)
    check("ppo.experts_hold_learns", np.isfinite(_expert_update(held, rows)["policy_loss"]))
    one = make({**plain_config, "experts": 1, "expert_width": 32 * _EXPERTS})
    sizes = [sum(p.numel() for p in agent.experts.parameters()) for agent in (one, learner)]
    check("ppo.experts_one_size", one.router is None and abs(sizes[0] / sizes[1] - 1) < 0.02)  # noqa: PLR2004
    check("ppo.experts_one_learns", np.isfinite(_expert_update(one, rows)["policy_loss"]))
    env.close()


def _outlook_window() -> list[Transition]:
    steps = []
    health, dealt = 1.0, 0.0
    for t in range(300):
        before, after = np.zeros((2, 15), dtype=np.float32)
        before[2], before[14] = health, t / 512
        health -= {70: 0.25, 99: 0.75}.get(t, 0.0)
        info = {"own_damage": dealt}
        dealt += {40: 0.5, 120: 0.25}.get(t, 0.0)
        after[2], after[14] = health, (t + 1) / 512
        died, cut = {99: (True, False), 199: (False, True)}.get(t, (False, False))
        steps.append(Transition(before, before, 0.0, after, died, cut, info))
        if died or cut:
            health, dealt = 1.0, 0.0
    return steps


def test_ppo_foresight() -> None:
    goals, known = outlook(_outlook_window())
    check("ppo.foresight_lost", np.allclose(goals[[6, 7, 36, 71], 2], [0.0, 0.25, 1.0, 0.75]))
    check("ppo.foresight_near", np.allclose(goals[[62, 63, 70, 71], 0], [0.0, 0.25, 0.25, 0.0]))
    check("ppo.foresight_dealt", np.allclose(goals[[8, 9, 40, 41], 4], [0.0, 0.5, 0.5, 0.0]))
    check("ppo.foresight_dealt_next", np.allclose(goals[[99, 100, 121], 5], [0.0, 0.25, 0.0]))
    check("ppo.foresight_depth", np.allclose(goals[[0, 0, 90], [6, 8, 8]] * 512, [8, 64, 10]))
    check("ppo.foresight_death_known", bool(known[:100].all()))
    check("ppo.foresight_cut", bool(known[136, 2]) and not known[137:200, 2].any())
    check("ppo.foresight_window_end", bool(known[292, 0]) and not known[293:].any())
    env = _sim_env(_scratch / "foresight", 4)
    config = {"hidden": 32, "num_steps": 128, "epochs": 4, "memory": True, "foresight": 0.3}
    agent = agent_class("ppo")(env.observation_space, env.action_space, config, 0)
    obs = np.random.default_rng(0).normal(size=(129, env.observation_space.shape[0]))
    obs = obs.astype(np.float32)
    for step in range(128):
        action = agent.act_batch(obs[step : step + 1], [0])[0]
        info = {"own_damage": 0.0}
        agent.observe(
            Transition(
                obs[step], action, 0.0, obs[step + 1], terminated=False, truncated=False, info=info
            )
        )
    before = agent.foresight.weight.clone()
    stats = agent.update()
    check("ppo.foresight_learns", not torch.equal(before, agent.foresight.weight), str(stats))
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
        rows = list(csv.DictReader(file))
    check("trainer.trace", len(rows) == trainer.step)
    maps = [zlib.decompress(b64decode(row["terrain"])) for row in rows if row["terrain"]]
    check("trainer.trace_map", bool(maps) and all(len(cells) == MAP_PATCH**2 for cells in maps))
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
    memory = bytearray(patched)
    for address, before, after in undo_edits(exe, PATCHES):
        at = address - TEXT_ADDRESS
        if memory[at : at + len(before)] == before:
            memory[at : at + len(before)] = after
    check("exe_patch.undone", bytes(memory) == exe)
    for label, wrong in (("missing", b"another build"), ("ambiguous", exe + exe)):
        try:
            patch_exe(wrong, ["nowait"])
        except ValueError:
            ok(f"exe_patch.{label}")
        else:
            bad(f"exe_patch.{label}", "patched another version of noita.exe")


def test_branch_features() -> None:
    rooms = suite("movement_v1")
    check("benchmark.movement_v1.hash", suite_hash(rooms) == "b852e7be36f2dcb1", suite_hash(rooms))
    check("benchmark.movement_v1.playable", all(problem(r.room) is None for r in rooms))
    generated = make_room("movement", 0.6, 7)
    check("generator.deterministic", make_room("movement", 0.6, 7).tiles == generated.tiles)
    check("generator.playable", problem(generated) is None)
    check(
        "world.world_v1.hash",
        world_suite_hash(WORLD_SUITES["world_v1"]) == "660c27cf45830172",
        world_suite_hash(WORLD_SUITES["world_v1"]),
    )
    stats = parse_stats("underground_depth=12\nbiomes=coalmine@40\n")
    check(
        "world.parse_stats",
        stats["underground_depth"] == _PARSE_DEPTH
        and stats["biomes"]["coalmine"] == _PARSE_COALMINE,
    )
    level = from_room(generated)
    check("levels.from_room", level.problem() is None, str(level.problem()))
    check("levels.nrl1", level.encode().startswith("NRL1;"))
    rule = make_curriculum({"rule": "fixed", "track": "movement", "difficulty": 0.3})
    task = sample_task(rule.params(), np.random.default_rng(0))
    check("curriculum.movement.task", task.track == "movement")
    bins = by_difficulty([{"difficulty": "0.25", "is_success": "True"}])
    check("compare.by_difficulty", _DIFFICULTY_BIN in bins)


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
    test_agents()
    test_ppo_update()
    test_ppo_batch()
    test_aim_blocked()
    test_ppo_empty_slots()
    test_ppo_attention()
    test_ppo_uneven_games()
    test_ppo_memory()
    test_ppo_foresight()
    test_ppo_map()
    test_ppo_experts()
    test_ppo_experts_learn()
    test_game_pool()
    test_trainer()
    test_gym_space_contains()
    test_world_seed()
    test_holy_starts()
    test_stall_limit()
    test_end_costs()
    test_world_memory()
    test_crash_count()
    test_replay()
    test_workshop_step()
    test_channel_lockstep()
    test_file_channel_roundtrip()
    test_exe_patch()
    test_branch_features()
    print(f"\n=== {_tally.passed} passed, {_tally.failed} failed ===")
    return 1 if _tally.failed else 0


if __name__ == "__main__":
    sys.exit(main())
