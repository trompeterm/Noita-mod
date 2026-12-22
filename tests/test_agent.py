"""RL agent mode: the Lua packet writer and the Python strip decoder must agree exactly."""
import math
from dataclasses import replace

import numpy as np
import pytest
from lupa.lua51 import LuaRuntime

from noita_rl.telemetry.agent_packet import (
    PACKET_BYTES,
    SENSOR_VECTOR_SIZE,
    Objective,
    Reason,
    decode_agent_strip,
    parse_packet,
    sensor_vector,
)
from test_editor import EDITOR, ROOT, export_two_lessons, game, lua  # noqa: F401 (fixtures)

AGENT = ROOT / "mod/files/agent/agent.lua"

# LuaJIT's bit library, which Noita has and plain Lua 5.1 lacks.
BIT = '''
bit = {}
function bit.bxor(a, b)
    a, b = a % 4294967296, b % 4294967296
    local r, p = 0, 1
    for _ = 1, 32 do
        local x, y = a % 2, b % 2
        if x ~= y then r = r + p end
        a, b, p = (a - x) / 2, (b - y) / 2, p * 2
    end
    if r >= 2147483648 then r = r - 4294967296 end -- LuaJIT returns signed results
    return r
end
'''

SAMPLE = '''
s = {frame = 123456, episode = 7, cmd_seq = 300, room_index = 2, room_count = 3, attempt = 4,
     objective = 2, terminal = true, reason = 2, steps = 600, max_steps = 1800,
     reward = -0.201, episode_return = -3.5, x = 28.25, y = 128, vx = -40.5, vy = 120,
     hp = 2.5, max_hp = 4, gold = 150, on_ground = true, has_goal = true, in_goal = false,
     overlay = true, buttons = 2 + 32 + 1024, aim_x = 0.7071, aim_y = -0.7071, mana = 80, mana_max = 120, goal_dx = 200.5, goal_dy = -14, goal_dist = 200.99,
     enemies_alive = 2, gold_left = 1,
     enemies = {{dx = 30, dy = -2.5, hp = 1.5}, {dx = -100, dy = 0, hp = 0.25}},
     golds = {{dx = 5, dy = 6}}, rays = {}, liquid_rays = {}, danger = {},
     arrow_x = 0.6, arrow_y = -0.8, fuel = 0.4, air = 0.8, wet = 0.2, on_fire = true, in_danger = false}
for i = 1, 16 do s.rays[i] = i * 10; s.liquid_rays[i] = i * 5; s.danger[i] = i == 1 or i == 16 end
'''


@pytest.fixture
def agent(lua):  # noqa: F811
    lua.execute(BIT)
    lua.execute(AGENT.read_text())
    return lua


def packed(agent_lua) -> bytes:
    return bytes(agent_lua.eval("NoitaAgent.pack(s)").values())


def test_lua_packet_round_trips_through_python(agent):
    agent.execute(SAMPLE)
    data = packed(agent)
    assert len(data) % 3 == 0 and len(data) >= PACKET_BYTES
    p = parse_packet(data)
    assert (p.frame, p.episode, p.cmd_seq, p.room_index, p.room_count, p.attempt) == (123456, 7, 44, 2, 3, 4)
    assert p.objective == Objective.KILL_ALL and p.terminal and p.reason == Reason.DIED
    assert (p.steps, p.max_steps, p.reward, p.episode_return) == (600, 1800, -0.201, -3.5)
    assert (p.x, p.y, p.vx, p.vy, p.hp, p.max_hp, p.gold) == (28.3, 128, -40.5, 120, 2.5, 4, 150)
    assert p.on_ground and p.has_goal and not p.in_goal and p.overlay
    assert p.buttons == {"right", "fire", "aim_up"} and (p.aim_x, p.aim_y) == (0.707, -0.707)
    assert (p.mana, p.mana_max, p.goal_dx, p.goal_dy, p.goal_dist) == (80, 120, 200.5, -14, 201.0)
    assert [(e.dx, e.dy, e.hp) for e in p.enemies] == [(30, -2.5, 1.5), (-100, 0, 0.25)]
    assert [(g.dx, g.dy) for g in p.golds] == [(5, 6)]
    assert p.rays == [i * 10 for i in range(1, 17)] and p.liquid_rays == [i * 5 for i in range(1, 17)]
    assert (p.arrow_x, p.arrow_y) == (0.6, -0.8) and p.on_fire and not p.in_danger
    assert (p.fuel, p.air, p.wet) == pytest.approx((0.4, 0.8, 0.2), abs=0.002)
    assert [i for i, hurts in enumerate(p.danger) if hurts] == [0, 15]
    assert sensor_vector(p).shape == (SENSOR_VECTOR_SIZE,)
    corrupt = bytearray(data)
    corrupt[20] ^= 1
    with pytest.raises(ValueError, match="checksum"):
        parse_packet(bytes(corrupt))


def test_policy_never_sees_where_it_is_or_which_room_it_is_in(agent):
    """Anything that differs only between rooms, or between a room and the real game."""
    agent.execute(SAMPLE)
    p = parse_packet(packed(agent))
    elsewhere = replace(
        p, frame=9, episode=99, cmd_seq=1, room_index=9, room_count=10, attempt=50,
        objective=Objective.SURVIVE, steps=1, max_steps=99999, reward=7, episode_return=70,
        x=-3000, y=9000, gold=0, has_goal=False, in_goal=True, overlay=False,
        goal_dx=0, goal_dy=0, goal_dist=0, enemies_alive=0, gold_left=0, damage_dealt=9, kills=9)
    assert np.array_equal(sensor_vector(p), sensor_vector(elsewhere))


def test_arrow_points_at_the_target_or_down(agent):
    def arrow(x, y, target):
        return agent.eval(f"{{NoitaAgent.arrow({x}, {y}, {target})}}").values()
    assert tuple(arrow(100, 50, "nil")) == (0, 1)
    assert tuple(arrow(100, 50, "{x = 180, y = 50}")) == (0.5, 0)  # shorter once it is close
    assert tuple(arrow(100, 50, "{x = 400, y = 450}")) == pytest.approx((0.6, 0.8))


def render(data: bytes, pitch: float, left: int, top: int, size=(400, 700)) -> np.ndarray:
    """Draw the strip like Noita would: cells of `pitch` pixels, plus a window border."""
    image = np.full((*size, 3), 37, dtype=np.uint8)
    for cell in range(len(data) // 3):
        col, row = cell % 96, cell // 96
        x0, y0 = left + col * pitch, top + row * pitch
        image[math.floor(y0):math.floor(y0 + pitch), math.floor(x0):math.floor(x0 + pitch)] = list(
            data[cell * 3 : cell * 3 + 3])
    return image


@pytest.mark.parametrize("pitch,left,top", [(4, 10, 33), (3, 8, 31), (6, 0, 0), (4.5, 9, 40)])
def test_strip_is_found_and_decoded_at_any_scale(agent, pitch, left, top):
    agent.execute(SAMPLE)
    image = render(packed(agent), pitch, left, top)
    packet, hint = decode_agent_strip(image)
    assert packet.frame == 123456 and packet.rays[15] == 160
    again, _ = decode_agent_strip(image, hint)  # the hint skips the search
    assert again.frame == 123456


def test_combat_packet_carries_all_eleven_enemies_and_dropped_gold(agent):
    agent.execute(SAMPLE)
    agent.execute('''
        s.enemies, s.golds = {}, {}
        s.enemies_alive, s.gold_left = 11, 8
        for i = 1, 11 do s.enemies[i] = {dx = i, dy = 0, hp = 0.5} end
        for i = 1, 8 do s.golds[i] = {dx = i, dy = 5} end
        s.damage_dealt, s.kills = 2.5, 2
    ''')
    packet = parse_packet(packed(agent))
    assert len(packet.enemies) == 11 and packet.enemies[-1].dx == 11
    assert len(packet.golds) == 8 and packet.golds[-1].dx == 8
    assert (packet.damage_dealt, packet.kills) == (2.5, 2)


def test_missing_strip_is_reported(agent):
    with pytest.raises(ValueError, match="not found"):
        decode_agent_strip(np.zeros((300, 300, 3), dtype=np.uint8))


def test_ray_directions_cover_a_full_turn(agent):
    dirs = [agent.eval(f"{{NoitaAgent.ray_direction({i})}}") for i in range(1, 17)]
    assert dirs[0][1] == pytest.approx(1) and dirs[4][2] == pytest.approx(1)  # right, then down


AGENT_MOCKS = '''
-- Entity 1 is the player; every other entity (enemies, gold, lava probes) has its own place.
places = {}
local set_transform, get_transform = EntitySetTransform, EntityGetTransform
function EntitySetTransform(id, x, y)
    if id == 1 then return set_transform(id, x, y) end
    places[id] = {x, y}
end
function EntityGetTransform(id)
    if places[id] then return unpack(places[id]) end
    return get_transform(id)
end
function EntityGetRootEntity(id) return id end
function EntityCreateNew() return EntityLoad() end
function EntityAddComponent2(entity, kind) return {entity = entity, kind = kind} end
keys_down, held_keys, strip, overlay_drawn, control = {}, {}, {}, false, {}
local color = {1, 1, 1}
function InputIsKeyJustDown(key) return keys_down[key] == true end
function InputIsKeyDown(key) return held_keys[key] == true end
local set_value = ComponentSetValue2
function ComponentSetValue2(component, key, a, b)
    if component == "ControlsComponent" and key ~= "enabled" then control[key] = b ~= nil and {a, b} or a end
    return set_value(component, key, a, b)
end
function RaytraceSurfaces(x, y, ex, ey) return true, x + (ex - x) * 0.25, y + (ey - y) * 0.25 end
function RaytraceSurfacesAndLiquiform(x, y, ex, ey) return true, x + (ex - x) * 0.125, y + (ey - y) * 0.125 end
function GuiStartFrame() strip = {}; overlay_drawn = false end
function GuiZSetForNextWidget() end
function GuiColorSetForNextWidget(_, r, g, b) color = {r, g, b} end
function GuiImage(_, id)
    if id >= 3000 and id < 5000 then strip[id - 3000] = color end
end
local text = GuiText
function GuiText(gui, x, y, line)
    if type(line) == "string" and string.find(line, "RL AGENT", 1, true) then overlay_drawn = true end
end
function GuiGetScreenDimensions() return 640, 360 end
function GameGetCameraPos() return 128, 80 end
function MagicNumbersGetValue() return nil end
'''


def strip_packet(lua_runtime):
    cells = lua_runtime.eval("strip")
    data = []
    for cell in range(len(cells) + 1):  # Lua table keyed from 0; len() counts 1..n
        data += [round(c * 255) for c in cells[cell].values()]
    return parse_packet(bytes(data))


def test_agent_mode_plays_the_course_and_obeys_numpad_commands(game):  # noqa: F811
    game.execute(BIT)
    game.execute(AGENT.read_text())
    game.execute(AGENT_MOCKS)
    export_two_lessons(game)
    game.execute('''
        settings["noita_rl.course_slot_1"] = "lesson_01,lesson_02"
        settings["noita_rl.mode"] = "agent"
    ''')
    game.execute((EDITOR / "editor.lua").read_text())  # a new game in agent mode
    game.execute("frame = 100; boot(); frame = 101; noita_editor_update()")
    p = strip_packet(game)
    assert (p.room_index, p.room_count, p.episode, p.terminal) == (1, 2, 1, False)
    assert p.objective == Objective.REACH_GOAL and p.has_goal and p.goal_dx > 150
    assert p.rays[0] == 40 and p.liquid_rays[0] == 20  # mocked hits at 1/4 and 1/8 of range
    assert p.reward == pytest.approx(-0.001) and game.eval("overlay_drawn")
    # Python holds D (right) and J (fire): the mod presses them for the player and aims right.
    game.execute("held_keys = {[7] = true, [13] = true}; frame = 102; noita_editor_pre_update()")
    assert game.eval("enabled") is False  # the real keyboard never moves the agent's player
    assert game.eval("control.mButtonDownRight") is True and game.eval("control.mButtonDownFire") is True
    assert game.eval("control.mButtonDownLeft") is False and game.eval("control.mButtonFrameFire") == 102
    assert tuple(game.eval("control.mAimingVectorNormalized").values()) == (1, 0)
    game.execute("frame = 103; noita_editor_update()")
    p = strip_packet(game)
    assert p.buttons == {"right", "fire"} and (p.aim_x, p.aim_y) == (1, 0)
    # Arrow keys aim: up + left gives a diagonal; letting go of fire keeps the press frame.
    game.execute("held_keys = {[82] = true, [80] = true}; frame = 104; noita_editor_pre_update()")
    ax, ay = game.eval("control.mAimingVectorNormalized").values()
    assert ax == pytest.approx(-0.7071, abs=1e-3) and ay == pytest.approx(-0.7071, abs=1e-3)
    assert game.eval("control.mButtonDownFire") is False
    # W alone jumps and levitates (like vanilla), and the levitation target follows the player.
    game.execute("held_keys = {[26] = true}; py = 100; frame = 105; noita_editor_pre_update()")
    assert game.eval("control.mButtonDownJump") is True and game.eval("control.mButtonDownFly") is True
    assert game.eval("control.mFlyingTargetY") == 100 - 20
    game.execute("py = 60; frame = 106; noita_editor_pre_update()")
    assert game.eval("control.mFlyingTargetY") == 60 - 20  # still climbing: no height cap
    game.execute("held_keys = {}; frame = 107; noita_editor_pre_update()")
    assert game.eval("control.mButtonDownFly") is False and game.eval("control.mFlyingTargetY") == 60
    game.execute("held_keys = {[7] = true}; py = 130")

    game.execute("frame = 130; px, py = 230, 130; noita_editor_update()")  # reach the goal
    p = strip_packet(game)
    assert p.terminal and p.reason == Reason.SUCCESS and p.in_goal
    assert p.reward == pytest.approx(5 - 0.001 + 1.92)  # 192 px to the middle of the nearest goal cell
    game.execute("noita_editor_pre_update()")
    assert game.eval("control.mButtonDownRight") is False  # buttons released while the result shows
    game.execute("frame = 145; noita_editor_update()")
    assert strip_packet(game).terminal  # still holding the result
    game.execute("frame = 160; noita_editor_update()")
    p = strip_packet(game)
    assert (p.room_index, p.episode, p.terminal) == (2, 2, False)
    assert game.eval("px") == 28

    # Python: "1" then Enter -> back to room 1, as a new episode.
    game.execute("keys_down = {[89] = true}; frame = 170; noita_editor_update()")
    game.execute("keys_down = {[88] = true}; frame = 171; noita_editor_update()")
    p = strip_packet(game)
    assert (p.room_index, p.episode, p.cmd_seq, p.attempt) == (1, 3, 1, 1)
    assert game.eval("px") == 28
    # "." restarts the current room; "*" hides the overlay but never the strip.
    game.execute("keys_down = {[99] = true, [85] = true}; frame = 172; noita_editor_update()")
    p = strip_packet(game)
    assert (p.episode, p.attempt, p.overlay) == (4, 2, False)
    assert not game.eval("overlay_drawn")
    game.execute("keys_down = {}; frame = 173; hp = 0; noita_editor_update()")  # dies
    p = strip_packet(game)
    assert p.terminal and p.reason == Reason.DIED
    assert p.reward == pytest.approx(-0.001 - 2 - 3)  # time, a full HP bar, dying


def test_goal_progress_rewards_movement_and_resets_baseline(game):  # noqa: F811
    game.execute(BIT)
    game.execute(AGENT.read_text())
    game.execute(AGENT_MOCKS)
    export_two_lessons(game)
    game.execute('''
        settings["noita_rl.course_slot_1"] = "lesson_01,lesson_02"
        settings["noita_rl.mode"] = "agent"
    ''')
    game.execute((EDITOR / "editor.lua").read_text())
    game.execute("frame = 100; boot(); frame = 101; noita_editor_update()")
    initial = strip_packet(game).episode_return
    game.execute("px = px + 10; frame = 102; noita_editor_update()")
    assert strip_packet(game).reward == pytest.approx(0.099)
    game.execute("px = px - 10; frame = 103; noita_editor_update()")
    assert strip_packet(game).reward == pytest.approx(-0.101)
    assert strip_packet(game).episode_return - initial == pytest.approx(-0.002)
    game.execute("px = px + 20; frame = 104; noita_editor_update()")
    game.execute("keys_down = {[99] = true}; frame = 105; noita_editor_update()")
    assert strip_packet(game).reward == pytest.approx(-0.001)
    assert strip_packet(game).episode_return == pytest.approx(-0.001)
    # Moving to a different course room resets the baseline at that room's world origin.
    game.execute("keys_down = {[90] = true}; frame = 106; noita_editor_update()")
    game.execute("keys_down = {[88] = true}; frame = 107; noita_editor_update()")
    assert strip_packet(game).room_index == 2
    assert strip_packet(game).reward == pytest.approx(-0.001)


def test_goal_rooms_charge_for_health_lost_not_for_time_spent_hurting(game):  # noqa: F811
    game.execute(BIT)
    game.execute(AGENT.read_text())
    game.execute(AGENT_MOCKS)
    export_two_lessons(game)
    game.execute('''
        settings["noita_rl.course_slot_1"] = "lesson_01,lesson_02"
        settings["noita_rl.mode"] = "agent"
    ''')
    game.execute((EDITOR / "editor.lua").read_text())
    game.execute("frame = 100; boot(); frame = 101; noita_editor_update()")
    before = strip_packet(game).episode_return
    for _ in range(10):  # 10 burning frames that take a quarter of the health in all
        game.execute("hp = hp - 0.1; frame = frame + 1; noita_editor_update()")
    assert strip_packet(game).episode_return - before == pytest.approx(-0.01 - 2 * 0.25, abs=0.002)


def test_goal_distance_uses_rectangle_edges_and_world_origin(lua):  # noqa: F811
    lua.execute("room = EditorModel.new()")
    distance = lua.eval("function(x, y) return EditorModel.goal_distance(room, 512, 0, x, y) end")
    assert distance(512 + 216, 112) == 0
    assert distance(512 + 230, 130) == 0
    assert distance(512 + 213, 108) == 5
    lua.execute("room.goal = nil")
    assert distance(0, 0) is None


def test_combat_rewards_damage_aim_gold_and_terminal_events(game):  # noqa: F811
    game.execute(BIT)
    game.execute(AGENT.read_text())
    game.execute(AGENT_MOCKS)
    game.execute('''
        local room = EditorModel.new()
        room.objective = 2
        room.objects = {[520] = 2, [540] = 2}
        settings["noita_rl.room_fighting"] = EditorModel.encode(room)
        settings["noita_rl.course_slot_1"] = "fighting"
        settings["noita_rl.mode"] = "agent"
        enemy_hp, positions, enemies = {}, {}, {}
        gold_drop, blocked = false, false
        local load = EntityLoad
        function EntityLoad(path, x, y)
            local id = load()
            if not path then return id end -- a lava probe
            positions[id] = {x, y}
            enemy_hp[id] = 0.5
            table.insert(enemies, id)
            return id
        end
        function EntityGetTransform(id)
            if positions[id] then return unpack(positions[id]) end
            return px, py
        end
        local component = EntityGetFirstComponentIncludingDisabled
        function EntityGetFirstComponentIncludingDisabled(id, kind)
            if enemy_hp[id] and kind == "DamageModelComponent" then return id end
            return component(id, kind)
        end
        local value = ComponentGetValue2
        function ComponentGetValue2(comp, key)
            if enemy_hp[comp] then
                if key == "hp" then return enemy_hp[comp] end
                if key == "max_hp" then return 0.5 end
            end
            if key == "max_hp" then return 4 end
            return value(comp, key)
        end
        function RaytraceSurfaces() return blocked, px, py end
        function EntityGetRootEntity(id) return id end
        function EntityKill(id) killed[id] = true; alive[id] = false end
        function EntityGetInRadiusWithTag(_, _, _, tag)
            if gold_drop and tag == "gold_nugget" then return {999} end
            return tag == "enemy" and enemies or {}
        end
        function tick()
            frame = frame + 1
            noita_editor_pre_update()
            noita_editor_update()
        end
    ''')
    game.execute((EDITOR / "editor.lua").read_text())
    game.execute("frame = 100; boot(); tick()")
    assert strip_packet(game).enemies_alive == 2
    game.execute("positions[enemies[1]] = {px + 20, py}; positions[enemies[2]] = {px - 20, py}; enemy_hp[enemies[1]] = 0.25; tick()")
    p = strip_packet(game)
    assert p.reward == pytest.approx(0.499) and p.damage_dealt == pytest.approx(0.5)
    game.execute("enemy_hp[enemies[1]] = 0.5; tick(); enemy_hp[enemies[1]] = 0.25; tick()")
    assert strip_packet(game).reward == pytest.approx(-0.001)  # repeated damage after healing
    game.execute("held_keys = {[13] = true, [79] = true}; blocked = true; tick()")
    assert strip_packet(game).reward == pytest.approx(-0.001)
    game.execute("blocked = false; tick()")
    assert strip_packet(game).reward == pytest.approx(0)  # aim bonus offsets frame cost
    game.execute("for i = 1, 250 do tick() end")
    assert strip_packet(game).reward == pytest.approx(-0.001)  # capped aim credit
    game.execute("alive[enemies[1]] = false; positions[999] = {px + 4, py}; gold_drop = true; tick()")
    p = strip_packet(game)
    assert p.reward == pytest.approx(1.499) and p.damage_dealt == pytest.approx(1) and p.kills == 1
    assert p.gold_left == 1 and p.golds[0].dx == 4
    game.execute("money = 10; hp = 3.6; tick()")
    assert strip_packet(game).reward == pytest.approx(-0.101)  # gold +0.1, damage -0.2, time -0.001
    game.execute("alive[enemies[2]] = false; tick()")
    p = strip_packet(game)
    assert p.terminal and p.reason == Reason.SUCCESS and p.reward == pytest.approx(4.999)
    assert p.kills == 2 and p.damage_dealt == pytest.approx(2)
    game.execute("keys_down = {[99] = true}; tick(); keys_down = {}; gold_drop = false")
    p = strip_packet(game)
    assert p.kills == 0 and p.damage_dealt == 0 and p.enemies_alive == 2
    assert p.gold_left == 0 and game.eval("killed[999]")
    game.execute("hp = 0; tick()")
    p = strip_packet(game)
    assert p.reason == Reason.DIED and p.reward == pytest.approx(-5.001)
    game.execute("keys_down = {[99] = true}; held_keys = {}; tick(); keys_down = {}; frame = frame + 1800; tick()")
    p = strip_packet(game)
    assert p.reason == Reason.TIMEOUT and p.reward == pytest.approx(-1.001)


def test_window_input_posts_key_messages_to_noita_only():
    pytest.importorskip("win32con")
    import win32con

    from noita_rl.platform.windows.input import NoitaWindowInput, key_lparam

    sent = []
    keys = NoitaWindowInput(1234, post=lambda *message: sent.append(message))
    keys.hold({"right", "aim_up"})
    assert {(m[1], m[2]) for m in sent} == {(win32con.WM_KEYDOWN, 0x44), (win32con.WM_KEYDOWN, win32con.VK_UP)}
    assert all(m[0] == 1234 for m in sent)
    up = [m for m in sent if m[2] == win32con.VK_UP][0]
    assert up[3] >> 24 & 1 == 1  # arrows are extended keys, or SDL reads them as numpad keys
    sent.clear()
    keys.hold({"right"})  # held keys are re-sent, released ones get a key-up
    assert (1234, win32con.WM_KEYUP, win32con.VK_UP, key_lparam(win32con.VK_UP, True, True)) in sent
    assert (win32con.WM_KEYDOWN, 0x44) in {(m[1], m[2]) for m in sent}
    with pytest.raises(ValueError):
        keys.hold({"teleport"})


def test_configure_noita_backs_up_and_sets_background_options(tmp_path):
    from noita_rl.noita_config import configure

    config = tmp_path / "config.xml"
    original = '<Config application_pause_when_unfocused="1" backbuffer_width="1280" fullscreen="1" />'
    config.write_text(original, encoding="utf-8")
    before, backup = configure(config)
    assert before == {"application_pause_when_unfocused": "1", "fullscreen": "1"}
    text = config.read_text(encoding="utf-8")
    assert 'application_pause_when_unfocused="0"' in text and 'fullscreen="0"' in text
    assert 'backbuffer_width="1280"' in text and backup.read_text(encoding="utf-8") == original
    assert configure(config)[1] is None  # already set: no change, backup kept


def test_agent_command_keys():
    pytest.importorskip("win32con")
    from noita_rl.platform.windows.input import agent_command_keys

    assert agent_command_keys(12) == [(0x61, False), (0x62, False), (0x0D, True)]
    assert agent_command_keys(None) == [(0x0D, True)]
    with pytest.raises(ValueError):
        agent_command_keys(0)


FFI_MOCK = '''
sleeps = 0
package.preload["ffi"] = function()
    return {cdef = function() end, load = function() return {Sleep = function() sleeps = sleeps + 1 end} end}
end
'''


def test_file_channel_runs_the_game_in_lockstep_with_python(game, tmp_path):  # noqa: F811
    from noita_rl.channel import FileChannel, button_mask

    game.execute(BIT)
    game.execute(FFI_MOCK)
    game.execute(AGENT.read_text())
    game.execute(AGENT_MOCKS)
    export_two_lessons(game)
    game.execute(f'''
        settings["noita_rl.course_slot_1"] = "lesson_01,lesson_02"
        settings["noita_rl.mode"] = "agent"
        settings["noita_rl.channel"] = [[{tmp_path}]]
    ''')
    game.execute((EDITOR / "editor.lua").read_text())
    channel = FileChannel(tmp_path)
    game.execute("frame = 100; boot()")
    # Python's first action is waiting before the mod's first decision frame.
    channel.send(button_mask({"right"}), repeat=4)
    game.execute("frame = 101; noita_editor_update()")
    seq, p = channel.read()
    assert (seq, p.frame, p.room_index, p.episode) == (0, 101, 1, 1)  # tagged with the seq before
    game.execute("held_keys = {[4] = true}; frame = 102; noita_editor_pre_update()")
    # The buttons come from the action mask (right), not the keyboard (A = left).
    assert game.eval("control.mButtonDownRight") is True and game.eval("control.mButtonDownLeft") is False
    for frame in (102, 103, 104):  # between decisions the game runs without waiting
        game.execute(f"frame = {frame}; noita_editor_update()")
        assert channel.read()[1].frame == 101
    channel.send(0, command=2, repeat=1)  # start course room 2
    game.execute("frame = 105; noita_editor_update()")
    seq, p = channel.read()
    assert (seq, p.frame, p.buttons) == (1, 105, frozenset({"right"}))
    channel.send(0, repeat=4)
    game.execute("frame = 106; noita_editor_update()")  # the command takes effect, then a decision
    seq, p = channel.read()
    assert (seq, p.frame, p.room_index, p.episode, p.cmd_seq) == (2, 106, 2, 2, 1)
    # An episode ending is a decision frame at once, whatever repeat said.
    channel.send(0, repeat=4)
    game.execute("frame = 107; hp = 0; noita_editor_update()")
    seq, p = channel.read()
    assert (seq, p.frame, p.terminal, p.reason) == (3, 107, True, Reason.DIED)
    # Python goes quiet: after the timeout the game runs on, reporting every frame.
    game.execute('''(function()
        local i = 1
        while true do
            local name, value = debug.getupvalue(noita_editor_update, i)
            if name == "E" then value.channel.timeout_ms = 5; return end
            i = i + 1
        end
    end)()''')
    game.execute("hp = 4; frame = 111; noita_editor_update(); frame = 112; noita_editor_update()")
    seq, p = channel.read()
    assert (seq, p.frame) == (4, 112) and game.eval("sleeps") >= 5


def test_sandboxed_mod_has_no_channel(lua, tmp_path):  # noqa: F811
    lua.execute(BIT)
    lua.execute(AGENT.read_text())
    assert lua.eval(f"NoitaAgent.open_channel([[{tmp_path}]])") is None  # no ffi
    assert lua.eval("NoitaAgent.open_channel('', function() end)") is None
    assert lua.eval(f"NoitaAgent.open_channel([[{tmp_path}]], function() end)") is not None


def test_the_channel_carries_what_the_strip_would_show(tmp_path):
    """The strip isn't drawn if there is a channel, and packets are only made when they are due:
    also at a death between two decisions, with lava in sight."""
    from noita_rl.channel import FileChannel
    from test_world import SITUATION

    def play(runtime, directory):
        runtime.execute(BIT)
        runtime.execute(FFI_MOCK)
        runtime.execute(AGENT.read_text())
        runtime.execute(AGENT_MOCKS)
        runtime.execute(SITUATION)
        export_two_lessons(runtime)
        runtime.execute(f'''
            settings["noita_rl.course_slot_1"] = "lesson_01,lesson_02"
            settings["noita_rl.mode"] = "agent"
            settings["noita_rl.channel"] = [[{directory}]]
        ''')
        runtime.execute((EDITOR / "editor.lua").read_text())
        runtime.execute("frame = 100; boot()")
        channel = FileChannel(directory) if directory else None
        packets = []
        for frame, hp in ((101, 4), (102, 4), (103, 3), (104, 3), (105, 3), (106, 2), (107, 0)):
            if channel and frame in (101, 105, 107):
                channel.send(0, repeat=4)
            runtime.execute(f"frame = {frame}; hp = {hp}; px = px + 1; noita_editor_pre_update(); noita_editor_update()")
            packets.append(channel.read()[1] if channel else strip_packet(runtime))
        assert not channel or runtime.eval("#strip") == 0
        return packets

    runtimes = [LuaRuntime(unpack_returned_tuples=True) for _ in range(2)]
    for runtime in runtimes:
        runtime.execute((EDITOR / "model.lua").read_text())
        game.__wrapped__(runtime)
    strip, channel = play(runtimes[0], ""), play(runtimes[1], tmp_path)
    assert [p.frame for p in channel] == [101, 101, 101, 101, 105, 105, 107]
    assert channel[0] == strip[0] and channel[4] == strip[4] and channel[6] == strip[6]
    assert strip[6].terminal and any(strip[6].danger)
