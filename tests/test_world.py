"""World mode (mod/files/agent/world.lua) and the world benchmark (noita_rl.world)."""
import threading
import time
from types import SimpleNamespace

import numpy as np
import pytest
from lupa.lua51 import LuaRuntime

from noita_rl.channel import FileChannel, button_mask
from noita_rl.env import MOVEMENT_ACTIONS
from noita_rl.telemetry.agent_packet import BUTTONS, SENSOR_VECTOR_SIZE, Objective, Reason, Target
from noita_rl.world import (
    WORLD_SUITES,
    WorldNoitaEnv,
    attack_mask,
    check_seed,
    format_world,
    load_world_result,
    paired_difference,
    parse_stats,
    score_interval,
    summarize_world,
    world_baselines,
    world_suite_hash,
)
from test_agent import AGENT, AGENT_MOCKS, BIT, FFI_MOCK
from test_editor import EDITOR, ROOT, game, lua  # noqa: F401 (fixtures)

WORLD = ROOT / "mod/files/agent/world.lua"

WORLD_MOCKS = '''
function BiomeMapGetName(x, y) if y > 100 then return "$biome_coalmine" end return "_EMPTY_" end
world_seed_stat = "7"
function StatsGetValue(name)
    if name == "enemies_killed" then return "3" elseif name == "world_seed" then return world_seed_stat end
end
enemies = {}
function EntityGetInRadiusWithTag(x, y, r, tag) if tag == "enemy" then return enemies end return {} end
globals = {}
function GlobalsSetValue(key, value) globals[key] = value end
function GlobalsGetValue(key, default) return globals[key] or default end
added = {}
function EntityAddComponent2(entity, kind, fields) table.insert(added, {entity, kind, fields}); return #added end
function EntityGetAllChildren() return nil end
function EntityLoad() return 0 end
function EntityGetFilename(entity) return "data/entities/animals/fire_blob.xml" end
'''
DAMAGE_LOG = ROOT / "mod/files/agent/damage_log.lua"


def load_world(lua_runtime, tmp_path, frames=600):
    lua_runtime.execute(BIT)
    lua_runtime.execute(FFI_MOCK)
    lua_runtime.execute(AGENT.read_text())
    lua_runtime.execute(AGENT_MOCKS)
    lua_runtime.execute(WORLD_MOCKS)
    lua_runtime.execute(WORLD.read_text())
    lua_runtime.execute(f'''
        settings["noita_rl.mode"] = "world"
        settings["noita_rl.world_seed"] = 7
        settings["noita_rl.world_frames"] = {frames}
        settings["noita_rl.channel"] = [[{tmp_path}]]
        px, py = 227, -85
    ''')
    lua_runtime.execute((EDITOR / "editor.lua").read_text())


def test_world_mode_plays_the_real_world_until_death(game, tmp_path):  # noqa: F811
    load_world(game, tmp_path)
    channel = FileChannel(tmp_path)
    game.execute("frame = 100; noita_editor_spawn(1)")
    assert game.eval("#stamps") == 0  # no room is built: the world is Noita's own
    channel.send(button_mask({"right"}), repeat=4)
    game.execute("enemies = {300}; frame = 101; noita_editor_pre_update(); noita_editor_update()")
    seq, p = channel.read()
    assert (seq, p.frame, p.x, p.y, p.steps, p.max_steps) == (0, 101, 0, 0, 1, 600)
    assert p.objective == Objective.SURVIVE and not p.has_goal and p.enemies_alive == 1 and not p.terminal
    game.execute("frame = 102; noita_editor_pre_update()")
    assert game.eval("control.mButtonDownRight") is True and game.eval("enabled") is False
    channel.send(0, repeat=4)
    # Down the surface first (biome "_EMPTY_" above y = 100): depth, but not underground.
    game.execute("py = 15; frame = 103; noita_editor_pre_update(); noita_editor_update()")
    stats = parse_stats((tmp_path / "noita_rl_world.txt").read_text())
    assert stats["max_depth"] == 100 and stats["underground_depth"] == 0 and stats["deepest_biome"] == "_EMPTY_"
    game.execute("py = 215; px = 250; frame = 105; noita_editor_pre_update(); noita_editor_update()")
    _, p = channel.read()
    assert (p.x, p.y) == (23, 300)
    # Reward: 0.01 per px of underground depth (surface depth earns nothing) + 0.001 per px
    # of new ground covered sideways.
    assert p.episode_return == pytest.approx(0.01 * 300 + 0.001 * 23, abs=0.002)
    stats = parse_stats((tmp_path / "noita_rl_world.txt").read_text())
    assert stats["max_depth"] == 300 and stats["underground_depth"] == 300
    assert stats["deepest_biome"] == "$biome_coalmine" and stats["seed"] == 7 and stats["game_seed"] == 7
    assert stats["enemies_killed"] == 3 and stats["terminal"] == 0
    assert stats["last_damage"] == ""  # nothing has hurt the player yet
    # The player carries the damage logger, which remembers what hurt it last.
    assert game.eval("added[1][2]") == "LuaComponent"
    assert game.eval("added[1][3].script_damage_received") == "mods/noita_rl/files/agent/damage_log.lua"
    game.execute(DAMAGE_LOG.read_text())
    game.execute('damage_received(-0.5, "$damage_healing", 0, false, 0)')  # healing: ignored
    game.execute('damage_received(0.4, "$damage_fire", 42, true, 0)')
    channel.send(0, repeat=4)
    game.execute("py = 0; hp = 0; frame = 106; noita_editor_update()")  # died: a decision at once
    _, p = channel.read()
    assert p.terminal and p.reason == Reason.DIED and p.steps == 6
    assert p.reward == pytest.approx(-5) and p.episode_return == pytest.approx(3.023 - 5, abs=0.002)
    stats = parse_stats((tmp_path / "noita_rl_world.txt").read_text())
    assert stats["terminal"] == 1 and stats["max_depth"] == 300 and stats["reason"] == Reason.DIED
    assert stats["last_damage"] == "$damage_fire by fire_blob"  # what killed it
    assert game.eval("settings['noita_rl.debug_stage']") == "world_spawn"


def test_world_mode_ends_on_time_and_when_the_player_is_gone(game, tmp_path):  # noqa: F811
    load_world(game, tmp_path, frames=10)
    channel = FileChannel(tmp_path)
    game.execute("frame = 100; noita_editor_spawn(1)")
    channel.send(0, repeat=20)
    game.execute("frame = 101; noita_editor_update()")
    channel.read()
    channel.send(0, repeat=20)  # the mod waits for Python at the ending, so answer first
    game.execute("frame = 110; noita_editor_update()")
    _, p = channel.read()
    assert p.terminal and p.reason == Reason.TIMEOUT and p.steps == 10
    assert p.episode_return == 0  # running out of time costs nothing; dying costs 5
    # A player that stops existing (polymorph, ...) ends the episode as a death, and the game
    # keeps answering instead of going silent.
    second = tmp_path / "second"
    second.mkdir()
    load_world(game, second)
    channel = FileChannel(second)
    game.execute("frame = 100; noita_editor_spawn(1)")
    channel.send(0, repeat=4)
    game.execute("frame = 101; noita_editor_update()")
    channel.read()
    channel.send(0, repeat=4)
    game.execute("alive[1] = false; frame = 102; noita_editor_pre_update(); noita_editor_update()")
    _, p = channel.read()
    assert p.terminal and p.reason == Reason.DIED and p.hp == 0


def test_init_keeps_the_vanilla_world_only_in_world_mode():
    init = (ROOT / "mod/init.lua").read_text()
    gate = init.index('if not NOITA_RL_WORLD then')
    assert gate < init.index("ModMagicNumbersFileAdd") < init.index("end\n-- Crash breadcrumb")
    assert 'ModSettingGet("noita_rl.world_seed")' in init


def test_parse_stats():
    stats = parse_stats("seed=7\nmax_depth=312.5\ndeepest_biome=$biome_coalmine\n"
                        "biomes=_EMPTY_@10,$biome_coalmine@400\nenemies_killed=\njunk\n")
    assert stats == {"seed": 7.0, "max_depth": 312.5, "deepest_biome": "$biome_coalmine",
                     "biomes": {"_EMPTY_": 10, "$biome_coalmine": 400}, "enemies_killed": ""}


def test_world_suites_are_frozen():
    # Changing a seed or the time limit makes a new suite (world_v2), never an edit.
    assert world_suite_hash(WORLD_SUITES["world_v1"]) == "660c27cf45830172"


def test_summary_scores_underground_depth_and_skips_crashed_games():
    episodes = [
        {"seed": 1, "reason": "died", "seconds": 30, "depth": 400, "surface_depth": 450, "gold": 10,
         "deepest_biome": "a", "infra_failures": 0, "last_damage": "$damage_lava"},
        {"seed": 2, "reason": "timeout", "seconds": 180, "depth": 0, "surface_depth": 300, "gold": 0,
         "deepest_biome": "b", "infra_failures": 1},
        {"seed": 1, "reason": "timeout", "seconds": 180, "depth": 300, "surface_depth": 300, "gold": 0,
         "deepest_biome": "a", "infra_failures": 0},
        {"seed": 3, "reason": "infra", "infra_failures": 3},
    ]
    summary = summarize_world(episodes)
    assert summary["score"] == pytest.approx(700 / 3) and summary["underground"] == pytest.approx(2 / 3)
    assert summary["mean_surface_depth"] == pytest.approx(350) and summary["repeat_spread"] == 100
    assert summary["survived"] == pytest.approx(2 / 3) and summary["infra_failures"] == 4
    assert summary["death_causes"] == {"$damage_lava": 1}  # only deaths count, not timeouts
    assert "deaths, by what hurt the player last: $damage_lava 1" in format_world("x", summary)
    assert summarize_world([episodes[3]])["score"] is None
    assert summarize_world(episodes[:2])["repeat_spread"] is None


def test_score_interval_resamples_whole_worlds():
    def played(seed, depth):
        return {"seed": seed, "depth": depth}
    # Two games of one world: no other world to draw, so no uncertainty from worlds.
    assert score_interval([played(1, 100), played(1, 300)]) == (200, 200)
    # Worlds at 0 and 350 px (two games each): the interval covers the score, inside those bounds.
    lo, hi = score_interval([played(1, 0), played(1, 0), played(2, 300), played(2, 400)])
    assert 0 <= lo < 175 < hi <= 350
    episodes = [{"seed": s, "reason": "died", "seconds": 1, "depth": d, "gold": 0, "deepest_biome": "a",
                 "infra_failures": 0} for s, d in [(1, 0), (2, 300)]]
    assert "score (mean underground depth): 150 px (95% CI 0-300)" in format_world("x", summarize_world(episodes))


def test_a_game_that_played_the_wrong_world_fails_loudly():
    check_seed({"game_seed": 7.0}, 7)
    check_seed({"game_seed": ""}, 7)  # a Noita without that stat: nothing to compare
    with pytest.raises(RuntimeError, match="played seed 1"):
        check_seed({"game_seed": 1.0}, 7)


def test_baselines_have_distinct_names_and_random_is_repeatable():
    names = [p.name for p in world_baselines()]
    assert len(set(names)) == len(names) and "noop" in names and "random" in names
    random = next(p for p in world_baselines() if p.name == "random")
    random.reset(11)
    first = [random.act(None) for _ in range(20)]
    random.reset(11)
    assert [random.act(None) for _ in range(20)] == first
    random.reset(23)
    assert [random.act(None) for _ in range(20)] != first  # each world gets its own sequence


def _obs(x=0.0, y=0.0, on_ground=True, rays=None, vx=40.0):
    """A sensor vector with only what DescendPolicy reads: position, x speed (px/s, walking
    by default), on-ground, terrain rays."""
    import numpy as np

    from noita_rl.telemetry.agent_packet import RAY_RANGE, RAYS

    obs = np.zeros(SENSOR_VECTOR_SIZE, dtype=np.float32)
    obs[0], obs[1], obs[2], obs[5] = x / 256, y / 160, vx / 200, float(on_ground)
    distances = [RAY_RANGE] * RAYS  # open in every direction...
    for k, d in (rays or {}).items():
        distances[k] = d
    start = SENSOR_VECTOR_SIZE - 2 * RAYS
    obs[start:start + RAYS] = np.asarray(distances) / RAY_RANGE
    return obs


FLOOR = {2: 9.0, 4: 6.0, 6: 9.0}  # standing on flat ground: the down rays hit it close by


def test_descend_policy_rules():
    from noita_rl.env import MOVEMENT_ACTIONS
    from noita_rl.world import DescendPolicy

    def act(policy, **kw):
        return MOVEMENT_ACTIONS[policy.act(_obs(**kw))]

    p = DescendPolicy()
    assert act(p, on_ground=False) == ()                            # falling: let it drop
    assert act(p, rays=FLOOR) == ("right",)                          # flat ground: walk right
    assert act(p, rays={**FLOOR, 2: 120.0}) == ("right",)            # a drop ahead: walk off it
    hop = [act(p, x=1.0 + i, rays={**FLOOR, 0: 8.0}) for i in range(10)]  # a wall ahead
    assert hop == [("right", "jump")] * 6 + [("right",)] * 4         # the hop_right rhythm


def test_descend_policy_hops_when_walking_gets_nowhere():
    from noita_rl.env import MOVEMENT_ACTIONS
    from noita_rl.world import DescendPolicy

    p = DescendPolicy(blocked_steps=3)
    # A low step the straight-ahead ray passes over: open ahead, but the player doesn't move.
    actions = [MOVEMENT_ACTIONS[p.act(_obs(x=float(i), vx=0.0, rays=FLOOR))] for i in range(4)]
    assert actions == [("right",), ("right",), ("right", "jump"), ("right", "jump")]


def test_descend_policy_turns_around_when_stuck():
    from noita_rl.env import MOVEMENT_ACTIONS
    from noita_rl.world import DescendPolicy

    p = DescendPolicy(patience=5)
    actions = [MOVEMENT_ACTIONS[p.act(_obs(x=10.0, y=0.0, rays=FLOOR))] for _ in range(8)]
    # The first step sets the mark; 5 more without progress and it turns.
    assert actions == [("right",)] * 5 + [("left",)] * 3
    p.reset()
    assert MOVEMENT_ACTIONS[p.act(_obs(rays=FLOOR))] == ("right",)       # a new game starts right
    # Getting deeper counts as progress: no turn while falling down a slope to the right.
    p = DescendPolicy(patience=5)
    actions = [MOVEMENT_ACTIONS[p.act(_obs(x=10.0, y=float(i * 4), rays=FLOOR))] for i in range(12)]
    assert set(actions) == {("right",)}


class GameClosed(Exception):
    pass


class LuaWorldGame(threading.Thread):
    """The real world.lua (and editor.lua) in a thread, with a tiny world: the player falls
    1 px per frame and moves 1 px per frame while right is held."""

    def __init__(self, directory, settings):
        super().__init__(daemon=True)
        self.stop = threading.Event()
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute((EDITOR / "model.lua").read_text())
        self.lua.globals().py_sleep = self.sleep
        self.lua.execute('''
            settings, alive, frame, hp, px, py, enabled = {}, {}, 1, 4, 227, -85, false
            function dofile_once() end
            function ModSettingGet(key) return settings[key] end
            function ModSettingSet(key, value) settings[key] = value end
            function EntityGetFirstComponentIncludingDisabled(_, kind) return kind end
            function ComponentSetValue2(_, key, value) if key == "enabled" then enabled = value end end
            function ComponentGetValue2(_, key) if key == "hp" then return hp elseif key == "max_hp" then return 4 end end
            function EntityGetTransform() return px, py end
            function EntityGetIsAlive(id) return alive[id] ~= false end
            function GameGetFrameNum() return frame end
            function GuiCreate() return 1 end
            package.preload["ffi"] = function()
                return {cdef = function() end, load = function() return {Sleep = py_sleep} end}
            end
        ''')
        self.lua.execute(BIT)
        self.lua.execute(AGENT.read_text())
        self.lua.execute(AGENT_MOCKS)
        self.lua.execute(WORLD_MOCKS)
        self.lua.execute(WORLD.read_text())
        for key, value in {**settings, "noita_rl.channel": str(directory)}.items():
            self.lua.globals().settings[key] = value
        self.lua.execute((EDITOR / "editor.lua").read_text())
        self.start()

    def sleep(self, ms):
        if self.stop.is_set():  # closed while waiting for Python: end the game thread
            raise GameClosed
        time.sleep(ms / 1000)

    def run(self):
        self.lua.execute("noita_editor_spawn(1)")
        step = self.lua.eval('''function()
            frame = frame + 1
            noita_editor_pre_update()
            py = py + 1
            if control.mButtonDownRight then px = px + 1 end
            if control.mButtonDownLeft then px = px - 1 end
            noita_editor_update()
        end''')
        try:
            while not self.stop.is_set():
                step()
        except Exception:  # GameClosed, raised through Lua
            pass


class FakeWorldInstance:
    def __init__(self, directory):
        self.channel_dir = self.workdir = directory
        self.settings, self.game, self.seeds = {}, None, []

    def start(self):
        self.close()
        for name in ("noita_rl_obs.bin", "noita_rl_act.txt", "noita_rl_world.txt"):
            (self.channel_dir / name).unlink(missing_ok=True)
        self.seeds.append(self.settings["noita_rl.world_seed"])
        self.game = LuaWorldGame(self.channel_dir, self.settings)

    restart = start

    def running(self):
        return self.game is not None and self.game.is_alive()

    def close(self):
        if self.game:
            self.game.stop.set()
            self.game.join(5)
            self.game = None


def test_world_env_starts_a_new_game_per_episode_and_reports_depth(tmp_path):
    instance = FakeWorldInstance(tmp_path)
    env = WorldNoitaEnv(game_dir=tmp_path, workdir=tmp_path, seeds=(5, 9), seconds=1, instance=instance,
                        step_timeout_s=5, launch_timeout_s=10)
    try:
        for expected_seed in (5, 9):
            obs, info = env.reset()
            assert obs.shape == (SENSOR_VECTOR_SIZE,) and info["world_seed"] == expected_seed
            assert info["room_name"] == f"world_s{expected_seed}"
            steps = 0
            while True:
                obs, reward, terminated, truncated, info = env.step(2)  # right
                steps += 1
                assert reward >= 0  # moving right covers new ground; the fake world has no underground
                if terminated or truncated:
                    break
            assert truncated and not terminated and info["reason"] == "timeout"
            world = info["world"]
            assert world["seed"] == expected_seed and world["max_depth"] == pytest.approx(60, abs=2)
            assert world["underground_depth"] == 0  # the fake world is all surface
            assert world["max_x"] > 50 and 14 <= steps <= 16  # 60 frames, 4 per action
        obs, info = env.reset(options={"world_seed": 42})
        assert info["world_seed"] == 42 and instance.seeds == [5.0, 9.0, 42.0]
    finally:
        env.close()


def test_reward_scales_come_from_the_env(tmp_path):
    instance = FakeWorldInstance(tmp_path)
    env = WorldNoitaEnv(game_dir=tmp_path, workdir=tmp_path, seeds=(5,), seconds=1, instance=instance,
                        step_timeout_s=5, launch_timeout_s=10, reward_explore=0.5)
    try:
        env.reset()
        assert instance.settings["noita_rl.world_reward_explore"] == 0.5
        assert instance.settings["noita_rl.world_reward_death"] == 5.0
        _, reward, *_ = env.step(2)  # right: 1 px per frame for 4 frames
        assert reward == pytest.approx(0.5 * 4, abs=0.6)
    finally:
        env.close()


def test_attack_aims_at_the_nearest_enemy():
    def buttons(*enemies):
        mask = attack_mask(SimpleNamespace(enemies=[Target(dx, dy, 1) for dx, dy in enemies]))
        return {name for bit, name in enumerate(BUTTONS) if mask >> bit & 1}
    assert buttons() == {"fire"}  # nothing sensed: straight ahead
    assert buttons((50, 2), (-5, 0)) == {"fire", "aim_right"}  # the first listed is the nearest
    assert buttons((-3, 40)) == {"fire", "aim_down"}  # y is down
    assert buttons((-30, -25)) == {"fire", "aim_left", "aim_up"}


def test_the_attack_action_fires(tmp_path):
    instance = FakeWorldInstance(tmp_path)
    env = WorldNoitaEnv(game_dir=tmp_path, workdir=tmp_path, seeds=(5,), seconds=1, instance=instance,
                        step_timeout_s=5, launch_timeout_s=10, attack=True)
    try:
        assert env.action_space.n == len(MOVEMENT_ACTIONS) + 1
        env.reset()
        _, _, _, _, info = env.step(len(MOVEMENT_ACTIONS))
        assert info["telemetry"].buttons == {"fire"}
    finally:
        env.close()


def test_the_dig_action_is_one_more_action(tmp_path):
    instance = FakeWorldInstance(tmp_path)
    env = WorldNoitaEnv(game_dir=tmp_path, workdir=tmp_path, seeds=(5,), seconds=1, instance=instance,
                        step_timeout_s=5, launch_timeout_s=10, attack=True, dig=True)
    try:
        assert env.action_space.n == len(MOVEMENT_ACTIONS) + 2  # attack, then dig
        env.reset()
        _, _, _, _, info = env.step(len(MOVEMENT_ACTIONS) + 1)
        assert info["telemetry"].buttons == set()  # on the surface: dig does nothing
        env._underground = True  # (the fake world is all surface for 1 s)
        _, _, _, _, info = env.step(len(MOVEMENT_ACTIONS) + 1)
        assert info["telemetry"].buttons == {"dig"}
    finally:
        env.close()


def test_down_is_one_more_movement_action_before_attack(tmp_path):
    instance = FakeWorldInstance(tmp_path)
    env = WorldNoitaEnv(game_dir=tmp_path, workdir=tmp_path, seeds=(5,), seconds=1, instance=instance,
                        step_timeout_s=5, launch_timeout_s=10, attack=True, down=True)
    try:
        assert env.action_space.n == len(MOVEMENT_ACTIONS) + 2
        env.reset()
        _, _, _, _, info = env.step(len(MOVEMENT_ACTIONS))
        assert info["telemetry"].buttons == {"down"}
        _, _, _, _, info = env.step(len(MOVEMENT_ACTIONS) + 1)
        assert info["telemetry"].buttons == {"fire"}
    finally:
        env.close()


def test_history_stacks_recent_observations_and_the_last_action(tmp_path):
    instance = FakeWorldInstance(tmp_path)
    env = WorldNoitaEnv(game_dir=tmp_path, workdir=tmp_path, seeds=(5,), seconds=1, instance=instance,
                        step_timeout_s=5, launch_timeout_s=10, history=3)
    n, actions = SENSOR_VECTOR_SIZE, len(MOVEMENT_ACTIONS)
    try:
        assert env.observation_space.shape == (3 * n + actions,)
        first, _ = env.reset()
        assert first.shape == (3 * n + actions,) and (first[:n] == first[2 * n:3 * n]).all()
        assert not first[3 * n:].any()  # no action yet
        second, *_ = env.step(2)
        assert (second[n:2 * n] == first[2 * n:3 * n]).all()  # shifted one back
        assert second[3 * n + 2] == 1 and second[3 * n:].sum() == 1
        assert second[2 * n] != first[2 * n]  # moved right: x changed
    finally:
        env.close()


def test_progress_appends_time_since_getting_deeper_and_the_offset_to_the_deepest_point(tmp_path):
    instance = FakeWorldInstance(tmp_path)
    env = WorldNoitaEnv(game_dir=tmp_path, workdir=tmp_path, seeds=(5,), seconds=1, instance=instance,
                        step_timeout_s=5, launch_timeout_s=10, progress=True)
    n, k = SENSOR_VECTOR_SIZE, WorldNoitaEnv.PROGRESS_SIZE
    try:
        assert env.observation_space.shape == (n + k,)
        first, _ = env.reset()
        assert first.shape == (n + k,) and not first[n:n + 3].any()  # at the deepest point, not stalled
        def at(x, y):  # an observation with the player at (x, y) px
            obs = np.zeros(n, dtype=np.float32)
            obs[0], obs[1] = x / 256, y / 160
            return obs
        env._progress(at(0, 100), new=True)
        for step in range(1, 4):  # sideways, or deeper by less than PROGRESS_PX: stalled
            extra = env._progress(at(10 * step, 100 + step), new=False)
            assert extra[0] == pytest.approx(step / WorldNoitaEnv.STALL_STEPS)
        assert extra[1] == pytest.approx(30 / 256) and extra[3] == pytest.approx(0.1)
        extra = env._progress(at(30, 120), new=False)  # deeper: progress, a new deepest point
        assert not extra[:3].any() and extra[3] == pytest.approx(0.12)
    finally:
        env.close()


def test_reward_west_zero_pays_only_for_ground_covered_east(tmp_path):
    instance = FakeWorldInstance(tmp_path)
    env = WorldNoitaEnv(game_dir=tmp_path, workdir=tmp_path, seeds=(5,), seconds=1, instance=instance,
                        step_timeout_s=5, launch_timeout_s=10, reward_explore=0.5, reward_west=0)
    try:
        env.reset()
        assert instance.settings["noita_rl.world_reward_west"] == 0
        _, reward, *_ = env.step(2)  # right: paid
        assert reward == pytest.approx(0.5 * 4, abs=0.6)
        for _ in range(3):  # back left, past the spawn: west of it is not paid
            _, reward, *_ = env.step(1)
            assert reward == 0
    finally:
        env.close()


def test_prelaunch_starts_the_next_game_while_this_one_plays(tmp_path):
    folders = [tmp_path / "slot0", tmp_path / "slot1"]
    for folder in folders:
        folder.mkdir()
    instances = [FakeWorldInstance(folder) for folder in folders]
    env = WorldNoitaEnv(game_dir=tmp_path, workdir=tmp_path, seeds=None, seconds=1, prelaunch=True,
                        make_instance=lambda slot: instances[slot], seed_rng=[0, 3],
                        step_timeout_s=5, launch_timeout_s=10)
    try:
        seen = []
        for _ in range(3):
            _, info = env.reset()
            seen.append((env.instance, info["world_seed"]))
            assert env._spare is not None  # the next game is already on its way
            while True:
                *_, terminated, truncated, info = env.step(0)
                if terminated or truncated:
                    break
            assert info["world"]["seed"] == seen[-1][1]  # stats from the game that was played
        # The two games take turns, and every world is a fresh training world.
        assert [s[0] for s in seen] == [instances[0], instances[1], instances[0]]
        seeds = [s[1] for s in seen]
        assert len(set(seeds)) == 3 and all(seed >= 1000 for seed in seeds)
    finally:
        env.close()
    assert not any(instance.running() for instance in instances)


def test_training_logs_depth_per_world_episode(tmp_path, capsys):
    from noita_rl.training.logger import RunLogger, read_rows

    logger = RunLogger(tmp_path)
    info = {"reason": "died", "steps": 600, "room_name": "world_s1234",
            "world": {"underground_depth": 312.46, "max_depth": 400.0, "deepest_biome": "$biome_coalmine"}}
    logger.episode(info, -1.9, 150, 600)
    row = read_rows(tmp_path / "episodes.csv")[0]
    assert (row["room_name"], row["depth"], row["surface_depth"], row["biome"]) == ("world_s1234", "312.5", "400.0", "$biome_coalmine")
    assert "world_s1234 depth 312" in capsys.readouterr().out


def test_a_frozen_game_is_dropped_and_the_next_world_takes_over(tmp_path):
    folders = [tmp_path / "slot0", tmp_path / "slot1"]
    for folder in folders:
        folder.mkdir()
    instances = [FakeWorldInstance(folder) for folder in folders]
    env = WorldNoitaEnv(game_dir=tmp_path, workdir=tmp_path, seeds=None, seconds=1, prelaunch=True,
                        make_instance=lambda slot: instances[slot], step_timeout_s=5, launch_timeout_s=10)
    try:
        _, first = env.reset()
        env.step(0)
        env.instance.game.stop.set()  # the game dies mid-episode
        *_, terminated, truncated, info = env.step(0)
        assert truncated and not terminated and info["reason"] == "crash" and info["world"] == {}
        assert env.restarts == 0  # nothing relaunched in the middle of a step
        _, second = env.reset()  # the prelaunched world, at once
        assert second["world_seed"] != first["world_seed"] and env.instance is instances[1]
        *_, info = env.step(0)
        assert info["reason"] == "none"
    finally:
        env.close()


def test_paired_difference_compares_on_shared_worlds(tmp_path):
    def games(*seed_depths):
        return [{"seed": s, "reason": "died", "depth": d} for s, d in seed_depths]
    a = games((1, 300), (1, 500), (2, 100), (3, 50))
    b = games((1, 200), (2, 100), (2, 140), (4, 900))  # seed 4: not in a, ignored
    d = paired_difference(a, b)
    assert d["seeds"] == 2 and d["difference"] == pytest.approx((200 - 20) / 2)
    assert d["ahead"] == 1 and d["behind"] == 1 and d["ci"][0] <= d["difference"] <= d["ci"][1]
    import json
    path = tmp_path / "r.json"
    path.write_text(json.dumps({"score_actions": "greedy", "policies": {"sampled": {"episodes": a},
                                                                         "greedy": {"episodes": b}}}))
    assert load_world_result(str(path)) == (f"{path}:greedy", b)
    assert load_world_result(f"{path}:sampled")[1] == a


def test_reward_cell_pays_once_per_new_cell_once_underground(tmp_path):
    instance = FakeWorldInstance(tmp_path)
    env = WorldNoitaEnv(game_dir=tmp_path, workdir=tmp_path, seeds=(5,), seconds=5, instance=instance,
                        step_timeout_s=5, launch_timeout_s=10, reward_explore=0, reward_depth=0, reward_cell=1.0)
    try:
        env.reset()
        rewards = []
        while True:
            # right; the fake world falls 1 px/frame from y -85 and is underground below y 100
            _, reward, terminated, truncated, _ = env.step(2)
            rewards.append(reward)
            if terminated or truncated:
                break
        surface = rewards[:(100 + 85) // 4 - 1]  # 4 frames per step
        assert not any(surface)  # new cells on the surface pay nothing
        # then about 115 px right and down in 32 px cells: a few new cells, each paid once
        assert 2 <= sum(rewards) <= 10 and set(rewards) <= {0.0, 1.0}
    finally:
        env.close()
