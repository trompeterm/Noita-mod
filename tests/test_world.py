"""World mode (mod/files/agent/world.lua) and the world benchmark (noita_rl.world)."""
import threading
import time

import pytest
from lupa.lua51 import LuaRuntime

from noita_rl.channel import FileChannel, button_mask
from noita_rl.telemetry.agent_packet import SENSOR_VECTOR_SIZE, Objective, Reason
from noita_rl.world import (
    WORLD_SUITES,
    WorldNoitaEnv,
    check_seed,
    parse_stats,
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
'''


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
    stats = parse_stats((tmp_path / "noita_rl_world.txt").read_text())
    assert stats["max_depth"] == 300 and stats["underground_depth"] == 300
    assert stats["deepest_biome"] == "$biome_coalmine" and stats["seed"] == 7 and stats["game_seed"] == 7
    assert stats["enemies_killed"] == 3 and stats["terminal"] == 0
    channel.send(0, repeat=4)
    game.execute("py = 0; hp = 0; frame = 106; noita_editor_update()")  # died: a decision at once
    _, p = channel.read()
    assert p.terminal and p.reason == Reason.DIED and p.steps == 6
    stats = parse_stats((tmp_path / "noita_rl_world.txt").read_text())
    assert stats["terminal"] == 1 and stats["max_depth"] == 300 and stats["reason"] == Reason.DIED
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
         "deepest_biome": "a", "infra_failures": 0},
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
    assert summarize_world([episodes[3]])["score"] is None
    assert summarize_world(episodes[:2])["repeat_spread"] is None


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
                assert reward == 0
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
