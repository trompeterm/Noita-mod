"""The real-game mode, and the rule it exists for: an agent can't tell it from a room."""
import numpy as np
import pytest
from lupa.lua51 import LuaRuntime

from noita_rl.channel import FileChannel
from noita_rl.telemetry.agent_packet import ARROW_RANGE, Objective, Reason, sensor_vector
from noita_rl.world import WorldNoitaEnv
from test_agent import AGENT, AGENT_MOCKS, BIT, FFI_MOCK, strip_packet
from test_editor import EDITOR, ROOT, game, lua  # noqa: F401 (fixtures)
from test_headless import FakeInstance

WORLD = ROOT / "mod/files/agent/world.lua"

# One situation, described relative to the player: lava to the right, water to the left, a
# hurt enemy, a gold nugget, and a player who is moving, burning and low on fuel and air.
SITUATION = '''
function ModTextFileGetContent() return nil end
function BiomeMapGetName(x, y) return biome or "$biome_coalmine" end
player_values = {hp = 2, max_hp = 4, materials_that_damage = "acid,lava", air_in_lungs = 3,
    air_in_lungs_max = 7, is_on_fire = true, mLiquidCount = 0, mFlyingTimeLeft = 1.5, fly_time_max = 3,
    is_on_ground = false, mActiveItem = 0, money = 25}
local get = ComponentGetValue2
function ComponentGetValue2(component, key)
    if component == "DamageModelComponent" and key == "hp" then return hp end
    if component == "enemy_damage" then return key == "hp" and 0.75 or 1 end
    if type(component) == "table" then -- a lava probe: the game says what it is lying in
        local place = places[component.entity]
        if key == "mLiquidCount" then return 4 end
        if key == "mLiquidMaterialWeAreIn" then return place[1] > px and 1 or 2 end
        return nil
    end
    if key == "mVelocity" then return -30, 55 end
    if player_values[key] ~= nil then return player_values[key] end
    return get(component, key)
end
function CellFactory_GetName(id) return id == 1 and "lava" or "water" end
local first = EntityGetFirstComponentIncludingDisabled
function EntityGetFirstComponentIncludingDisabled(id, kind)
    if id == 900 then return kind == "DamageModelComponent" and "enemy_damage" or nil end
    return first(id, kind)
end
function EntityGetInRadiusWithTag(x, y, radius, tag)
    places[900], places[901] = {px + 60, py - 20}, {px - 35, py + 4}
    return tag == "enemy" and {900} or tag == "gold_nugget" and {901} or {}
end
'''


def play(lua_runtime, settings: str, at: tuple[int, int], frames: int = 3):
    lua_runtime.execute(BIT)
    lua_runtime.execute(AGENT.read_text())
    lua_runtime.execute(WORLD.read_text())
    lua_runtime.execute(AGENT_MOCKS)
    lua_runtime.execute(SITUATION)
    lua_runtime.execute(settings)
    lua_runtime.execute((EDITOR / "editor.lua").read_text())
    lua_runtime.execute(f"frame = 100; boot(); hp = 2; px, py = {at[0]}, {at[1]}")
    for _ in range(frames):
        lua_runtime.execute("frame = frame + 1; noita_editor_pre_update(); noita_editor_update()")
    if lua_runtime.eval("#strip") > 0:  # nothing is drawn if there is a channel
        return strip_packet(lua_runtime)


def in_room(lua_runtime, goal: str = "nil"):
    return play(lua_runtime, f'''
        local room = EditorModel.new()
        room.goal, room.objective = {goal}, 4
        settings["noita_rl.room_a"] = EditorModel.encode(room)
        settings["noita_rl.course_slot_1"] = "a"
        settings["noita_rl.mode"] = "agent"
    ''', (120, 100))


def in_world(lua_runtime, at=(-1234, 5678), frames: int = 3, channel: str = ""):
    return play(lua_runtime, f'''
        settings["noita_rl.mode"] = "world"
        settings["noita_rl.world_frames"] = 10
        settings["noita_rl.channel"] = [[{channel}]]
    ''', at, frames)


@pytest.fixture
def two_games():
    """Two separate mocked games: one to play a room in, one to play the real game in."""
    games = []
    for _ in range(2):
        runtime = LuaRuntime(unpack_returned_tuples=True)
        runtime.execute((EDITOR / "model.lua").read_text())
        games.append(game.__wrapped__(runtime))
    return games


def test_same_situation_looks_identical_in_a_room_and_in_the_real_game(two_games):
    room, world = in_room(two_games[0]), in_world(two_games[1])
    assert room.objective == Objective.SURVIVE and (room.x, room.y) != (world.x, world.y)
    # The situation really is in there, so this isn't comparing blanks.
    assert room.enemies and room.golds and room.on_fire and 0 < room.fuel < 1 and 0 < room.air < 1
    assert room.danger[0] and not room.danger[8]  # lava on the right hurts, water on the left doesn't
    assert np.array_equal(sensor_vector(room), sensor_vector(world))


def test_a_goal_zone_only_changes_the_arrow(two_games):
    room = in_room(two_games[0], "{x0 = 27, y0 = 14, x1 = 30, y1 = 17}")
    world = in_world(two_games[1])
    changed = np.flatnonzero(sensor_vector(room) != sensor_vector(world))
    assert set(changed) <= {10, 11} and len(changed)
    assert (world.arrow_x, world.arrow_y) == (0, 1)
    dx, dy = 29 * 8 - 120, 16 * 8 - 100
    assert (room.arrow_x, room.arrow_y) == pytest.approx((dx / ARROW_RANGE, dy / ARROW_RANGE), abs=1e-3)


def test_world_episode_tracks_depth_and_ends_on_death(game, tmp_path):  # noqa: F811
    game.execute(FFI_MOCK)
    game.execute("biome = '_EMPTY_'")
    channel = FileChannel(tmp_path)
    channel.send(0, repeat=1000)  # let the game run on
    in_world(game, at=(28, 400), channel=str(tmp_path))
    p = channel.read()[1]
    assert game.eval("#stamps") == 0 and not p.terminal  # no room is built
    stats = tmp_path / "noita_rl_world.txt"
    assert stats.read_text() == "depth=0\nbiome=_EMPTY_\n"  # walking downhill outside is not progress
    game.execute("biome = '$biome_coalmine'; frame = 104; noita_editor_update()")
    assert stats.read_text() == "depth=268\nbiome=$biome_coalmine\n"  # spawned at y = 132
    channel.send(0)  # the ending asks for an action at once
    game.execute("hp = 0; frame = 105; noita_editor_update()")
    p = channel.read()[1]
    assert p.terminal and p.reason == Reason.DIED and p.steps == 5


def test_world_episode_ends_on_time(game):  # noqa: F811
    p = in_world(game, frames=12)
    assert p.terminal and p.reason == Reason.TIMEOUT and p.steps == 10 and p.max_steps == 10


def test_init_keeps_vanilla_generation_only_in_world_mode():
    init = (ROOT / "mod/init.lua").read_text()
    guard, painting = init.index("if not NOITA_RL_WORLD then"), init.index("_biomes_all.xml")
    assert guard < painting


def test_each_world_episode_is_a_new_game_with_the_next_seed(tmp_path):
    instance = FakeInstance(tmp_path)
    instance.settings = {}
    env = WorldNoitaEnv(game_dir=tmp_path, workdir=tmp_path, instance=instance, seed=5, seconds=60,
                        step_timeout_s=0.5, launch_timeout_s=5)
    try:
        for expected in (5, 6):
            _, info = env.reset()
            assert info["world_seed"] == expected == instance.settings["noita_rl.world_seed"]
            assert instance.settings["noita_rl.world_frames"] == 3600
        assert instance.starts == 2
        (tmp_path / "noita_rl_world.txt").write_text("depth=268\nbiome=$biome_coalmine\n")
        assert env.step(2)[-1]["depth"] == 268
        # The restarted game writes its own stats; the crashed episode keeps the old ones.
        (tmp_path / "noita_rl_world.txt").write_text("depth=0\nbiome=_EMPTY_\n")
        instance.game.frozen.set()
        info = env.step(2)[-1]
        assert (info["reason"], info["depth"]) == ("crash", 268)
    finally:
        env.close()
