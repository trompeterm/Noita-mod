"""Levels (noita_rl.levels and mod/files/level/level.lua): the format on both sides, the
reachability check, the skill composer, the hand-built library, the catalog and the
skill_ladder curriculum."""

import json
import random
import struct

import numpy as np
import pytest

pytest.importorskip("lupa")

from noita_rl.curriculum import SkillLadder, make_curriculum, make_task_room, sample_task  # noqa: E402
from noita_rl.envs.toy import ToyCourseEnv  # noqa: E402
from noita_rl.generator import make_room  # noqa: E402
from noita_rl.levels import catalog as catalog_module  # noqa: E402
from noita_rl.levels.catalog import BUILTIN, Catalog  # noqa: E402
from noita_rl.levels.compose import LevelTask, make_level  # noqa: E402
from noita_rl.levels.level import Entity, Level, Wand, from_room, load_level  # noqa: E402
from noita_rl.levels.library import load_library  # noqa: E402
from noita_rl.levels.reach import check  # noqa: E402
from noita_rl.levels.skills import SKILLS  # noqa: E402
from noita_rl.provision import Room, step_room  # noqa: E402
from test_editor import EDITOR, ROOT, game, lua  # noqa: E402, F401 (fixtures)

LEVEL_LUA = ROOT / "mod/files/level/level.lua"
@pytest.fixture(autouse=True)
def generated_caves_only(request, monkeypatch):
    """Without Noita installed, difficulty 0.9+ falls back to generated caves; tests do the
    same everywhere (test_area_* use the real biome or a made-up one)."""
    if not request.node.name.startswith("test_area"):
        monkeypatch.setattr("noita_rl.levels.biome.load_biome", lambda *args, **kwargs: None)


def decode(L, text):
    """NoitaLevel.decode: the level, or (nil, why)."""
    got = L.decode(text)
    return got if isinstance(got, tuple) else (got, None)


MIX = (("jump", 0.8), ("fly", 0.7), ("hazard", 0.6), ("collect", 0.7), ("evade", 0.5))


def rich_level() -> Level:
    """Everything the old format couldn't hold: any material, entity, size and time."""
    level = Level("rich_level", 40, 24, 8, palette=["air", "rock_static"], seconds=47.5, hp=6,
                  objective="reach_goal", require=["collect_gold", "kill_all"],
                  wands=[Wand("data/entities/items/wand_level_02.xml", ["BOMB", "LIGHT_BULLET"])])
    level.tiles = [1] * (40 * 24)
    level.fill(1, 1, 38, 20, "air")
    level.fill(12, 19, 16, 20, "acid")
    level.fill(20, 21, 24, 21, "templebrick_static")
    level.spawn = level.center(3, 20)
    level.goal_cells(34, 17, 37, 20)
    level.entities += [Entity("data/entities/animals/shotgunner_weak.xml", *level.center(28, 20), "enemy"),
                       Entity("data/entities/items/pickup/goldnugget_200.xml", *level.center(8, 15), "gold", 200),
                       Entity("data/entities/props/physics_box_explosive.xml", *level.center(6, 20), "prop")]
    return level


# ----- the format -------------------------------------------------------------------------------


def test_level_json_and_nrl1_round_trip(tmp_path):
    level = rich_level()
    assert level.problem() is None
    back = Level.from_json(level.to_json())
    assert back.encode() == level.encode()
    assert load_level(level.save(tmp_path / "rich.json")).encode() == level.encode()
    data = json.loads(level.to_json())
    assert data["legend"]["!"] == "acid" and data["rows"][19][12] == "!"  # readable ASCII art
    assert level.encode().startswith("NRL1;name rich_level;size 40 24 8;mat ")


def test_bad_levels_are_refused():
    level = rich_level()
    level.require.append("survive")
    assert "survive" in level.problem()
    level = rich_level()
    level.palette[1] = "rock static"
    assert "space" in level.problem()
    level = rich_level()
    level.spawn = level.center(0, 20)  # inside the wall
    assert "spawn" in level.problem()
    with pytest.raises(ValueError, match="can't be played"):
        level.encode()


def test_editor_rooms_convert_exactly(lua):  # noqa: F811
    """A converted room is the same room to the mod: as an NRL1 level, it has the cells,
    spawn, goal, entities, objective and time the mod gets from the NRE2 blueprint."""
    L = lua.globals().NoitaLevel
    M = lua.globals().EditorModel
    for room in (step_room("step"), make_room("movement", 0.6, 3)):
        room.objects = {5 * 32 + 9: 1, 16 * 32 + 20: 3}
        old = L.from_room(M.decode(room.encode()))
        new, why = decode(L, from_room(room).encode())
        assert new is not None, why
        assert (old.spawn_x, old.spawn_y, old.frames, old.objective) == (new.spawn_x, new.spawn_y, new.frames, new.objective)
        assert [old.goal[k] for k in ("x0", "y0", "x1", "y1")] == [new.goal[k] for k in ("x0", "y0", "x1", "y1")]
        for i in range(1, 32 * 20 + 1):
            assert old.palette[old.tiles[i]] == new.palette[new.tiles[i]]
        olds = sorted((e.path, e.x, e.y, e.role) for e in old.entities.values())
        news = sorted((e.path, e.x, e.y, e.role) for e in new.entities.values())
        assert olds == news


def test_lua_reads_what_python_writes(lua):  # noqa: F811
    level = rich_level()
    L = lua.globals().NoitaLevel
    got, why = decode(L, level.encode())
    assert got is not None, why
    assert (got.cols, got.rows, got.cell, got.frames, got.hp) == (40, 24, 8, level.frames, 6)
    for row in range(24):
        for col in range(40):
            assert got.palette[got.tiles[row * 40 + col + 1]] == level.get(col, row)
    assert list(L.needs(got).values()) == ["reach_goal", "collect_gold", "kill_all"]
    assert L.problem(got) is None
    assert L.counts(got) == (1, 200)
    assert list(got.wands[1].spells.values()) == ["BOMB", "LIGHT_BULLET"]
    rewards = L.rewards(got)
    assert (rewards.goal_reached, rewards.enemy_kill, rewards.pickup_gold) == (5.0, 1.0, 0.02)
    assert decode(L, "NRL1;name x;size 2 2 8;mat air;tiles 3:1")[0] is None  # too few tiles


def test_lua_builds_every_cell_with_the_right_material(lua):  # noqa: F811
    level = rich_level()
    lua.execute("stamps = {}; function stamp(file, x, y, colors) table.insert(stamps, {file, x, y, colors}) end")
    L = lua.globals().NoitaLevel
    L.build(decode(L, level.encode())[0], 1000, 0, lua.globals().stamp, "terrain/")
    built = {}
    for call in lua.globals().stamps.values():
        file, x, y, colors = call[1], call[2], call[3], call[4]
        if file.endswith("clear.png"):
            continue
        width = int(file.rsplit("_", 1)[1].removesuffix(".png"))  # strip_8_<cells>.png
        assert file.startswith("mods/noita_rl/files/level/strip_8_")
        for i in range(width):
            cell = ((x - 1000) // 8 + i, y // 8)
            assert cell not in built
            built[cell] = colors["ffc0ffee"]
    expected = {(c, r): level.get(c, r) for r in range(24) for c in range(40) if level.get(c, r) != "air"}
    assert built == expected
    for name in ("strip_8_1", "strip_8_64", "strip_4_16"):
        assert (ROOT / "mod/files/level" / f"{name}.png").is_file()


# ----- reachability -----------------------------------------------------------------------------


def test_reachability_rejects_broken_levels():
    level = from_room(Room("open"))
    assert check(level).ok and check(level).goal_steps > 0
    sealed = from_room(Room("sealed"))
    sealed.fill(26, 13, 30, 17, "steel_static")
    assert check(sealed).unmet == ["reach_goal"]
    for height, ok in ((9, True), (11, True), (12, False)):
        wall = from_room(Room("wall"))
        wall.fill(10, 18 - height, 10, 17, "steel_static")
        assert check(wall).ok is ok, height
    buried = from_room(Room("buried"))
    buried.objective = "collect_gold"
    buried.entities.append(Entity("data/entities/items/pickup/goldnugget_50.xml", *buried.center(10, 18), "gold", 50))
    assert check(buried).unmet == ["collect_gold"]
    lava = from_room(Room("lava"))
    lava.fill(1, 17, 25, 17, "lava")  # nowhere to stand: the spawn is in it
    assert not check(lava).ok


def test_the_check_passes_rooms_solved_in_game():
    """make_room('movement') rooms were solved by scripted policies in headless Noita."""
    for d in (0.0, 0.3, 0.6, 0.9, 1.0):
        for seed in range(8):
            assert check(from_room(make_room("movement", d, seed))).ok, (d, seed)


# ----- composing levels -------------------------------------------------------------------------


@pytest.mark.parametrize("skill", sorted(SKILLS))
def test_every_skill_makes_playable_levels_at_every_setting(skill):
    for d in (0.0, 0.5, 1.0):
        for natural in (0.0, 0.6, 1.0):
            for seed in range(3):
                level = make_level(LevelTask(skill, d, seed, mix=0.5, mix_skills=MIX, natural=natural))
                assert level.problem() is None and check(level).ok
                assert level.objective == SKILLS[skill].objective
                assert 10 <= level.seconds <= 120 and level.cols <= 96 and level.rows <= 64


def test_levels_repeat_and_vary():
    task = LevelTask("hazard", 0.6, 7, mix=0.4, mix_skills=MIX, natural=0.5)
    assert make_level(task).encode() == make_level(task).encode()
    others = {make_level(LevelTask("hazard", 0.6, s)).encode() for s in range(10)}
    assert len(others) == 10
    sides = {make_level(LevelTask("jump", 0.4, s)).spawn[0] < 128 for s in range(20)}
    assert sides == {True, False}  # the goal is on either side


def test_difficulty_mix_and_naturalness_change_levels():
    def mean(values):
        return sum(values) / len(values)

    easy = [make_level(LevelTask("jump", 0.0, s)) for s in range(12)]
    hard = [make_level(LevelTask("jump", 1.0, s)) for s in range(12)]
    assert mean([len(lv.meta["built"]) for lv in hard]) > mean([len(lv.meta["built"]) for lv in easy])
    assert mean([lv.cols for lv in hard]) > mean([lv.cols for lv in easy])
    plain = [make_level(LevelTask("jump", 0.5, s, mix=0.0, mix_skills=MIX)) for s in range(12)]
    mixed = [make_level(LevelTask("jump", 0.5, s, mix=1.0, mix_skills=MIX)) for s in range(12)]
    assert all(lv.meta["skills"] == ["jump"] for lv in plain)
    assert mean([len(lv.meta["skills"]) for lv in mixed]) > 2
    assert any("collect_gold" in lv.require for lv in mixed)  # combined task: gold and the exit
    box = make_level(LevelTask("fly", 0.5, 1, natural=0.0))
    cave = make_level(LevelTask("fly", 0.5, 1, natural=1.0))
    assert "steel_static" in box.palette and "rock_static" not in box.palette
    assert "steel_static" not in cave.palette and "rock_static" in cave.palette


def test_library_rooms_are_used_alone_and_as_segments(tmp_path):
    room = from_room(make_room("movement", 0.3, 2), name="my_lesson")
    room.save(tmp_path / "levels" / "my_lesson.json")
    (tmp_path / "library.toml").write_text(
        '[[room]]\nname = "my_lesson"\nskills = ["jump"]\ndifficulty = 0.3\n\n'
        '[[room]]\nname = "not_there"\nskills = ["jump"]\ndifficulty = 0.3\n', encoding="utf-8")
    library = load_library(str(tmp_path / "library.toml"))
    assert [e.name for e in library.entries] == ["my_lesson"] and library.missing == ["not_there"]
    assert library.pick("jump", 0.9, random.Random(0)) is None  # too far from its difficulty
    used = [make_level(LevelTask("jump", 0.35, s, library=1.0, library_path=str(tmp_path / "library.toml"),
                                 mix=0.5, mix_skills=MIX)) for s in range(10)]
    assert all(any(b == "room:my_lesson" for b in lv.meta["built"]) for lv in used)
    assert all(check(lv).ok for lv in used)
    with pytest.raises(ValueError, match="unknown skills"):
        (tmp_path / "bad.toml").write_text('[[room]]\nname = "x"\nskills = ["juggle"]\n', encoding="utf-8")
        load_library(str(tmp_path / "bad.toml"))


def test_the_repository_library_loads():
    library = load_library()
    assert not library.missing
    for entry in library.entries:
        assert check(entry.level).ok


# ----- the catalog ------------------------------------------------------------------------------


def _wak(files: dict[str, bytes]) -> bytes:
    names = [(name.encode(), data) for name, data in files.items()]
    header = 16 + sum(12 + len(n) for n, _ in names)
    toc, body, offset = b"", b"", header
    for name, data in names:
        toc += struct.pack("<3I", offset, len(data), len(name)) + name
        body += data
        offset += len(data)
    return struct.pack("<4I", 0, len(names), header, 0) + toc + body


def test_catalog_reads_the_games_data(tmp_path):
    png = b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", 64, 32) + b"\0" * 5
    files = {
        "data/materials.xml": b'<Materials><CellData name="air" wang_color="ff000042"/>'
                              b'<CellData name="rock_static" cell_type="liquid" liquid_sand="1" liquid_static="1" '
                              b'wang_color="ff353923" tags="[static],[solid]"/>'
                              b'<CellData name="lava" cell_type="liquid" wang_color="ffff6000" tags="[lava],[liquid]"/>'
                              b'<CellDataChild _parent="rock_static" name="rock_hard" wang_color="ff003344"/>'
                              b'<CellData name="sand" cell_type="liquid" liquid_sand="1" wang_color="ffebcd00"/>'
                              b"</Materials>",
        "data/scripts/biomes/coalmine.lua": b'g_small_enemies = { total_prob = 0,\n'
                                            b'{ prob = 0.5, min_count = 1, max_count = 2, entity = "data/entities/animals/zombie_weak.xml" },\n'
                                            b'-- { prob = 9, min_count = 1, max_count = 1, entity = "data/entities/animals/commented.xml" },\n'
                                            b'}\ng_scenes = { { prob = 1, material_file = "data/biome_impl/coalmine/a.png", visual_file = "" } }',
        "data/biome_impl/coalmine/a.png": png,
        "data/entities/animals/zombie_weak.xml": b'<Entity tags="zombie"><Base file="data/entities/animals/zombie.xml">'
                                                 b'<DamageModelComponent hp="0.2"></DamageModelComponent></Base></Entity>',
        "data/entities/animals/zombie.xml": b'<Entity tags="enemy,mortal"><DamageModelComponent hp="0.6"/></Entity>',
        "data/entities/items/pickup/goldnugget_50.xml": b"<Entity/>",
    }
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "data.wak").write_bytes(_wak(files))
    built = catalog_module.build_catalog(tmp_path)
    kinds = {name: info["kind"] for name, info in built["materials"].items()}
    assert kinds == {"air": "air", "rock_static": "solid", "lava": "liquid", "rock_hard": "solid", "sand": "powder"}
    assert built["materials"]["lava"].get("hazard") and built["materials"]["rock_hard"]["wang_color"] == "ff003344"
    assert built["spawn_tables"]["coalmine"]["small_enemies"] == [
        {"prob": 0.5, "min": 1, "max": 2, "entity": "data/entities/animals/zombie_weak.xml"}]
    weak = built["enemies"]["data/entities/animals/zombie_weak.xml"]
    assert weak["tier"] == 0 and weak["hp"] == 0.2 and "enemy" in weak["tags"]  # inherited
    assert built["pixel_scenes"]["coalmine"][0]["size"] == [64, 32]
    assert built["gold"] == {"data/entities/items/pickup/goldnugget_50.xml": 50}


def test_the_strip_colour_is_no_materials_colour():
    catalog = catalog_module.load_catalog()
    assert all(m.get("wang_color") != "ffc0ffee" for m in catalog.materials.values())
    builtin = Catalog(BUILTIN)
    assert builtin.kind("lava") == "liquid" and builtin.is_hazard("lava") and builtin.kind("foo_static") == "solid"


# ----- the skill ladder ---------------------------------------------------------------------------


def finish(rule, skill, success, n=None):
    changed = False
    for _ in range(n or rule.settings["window"]):
        d = rule.level[skill]
        changed |= rule.observe({"track": "skills", "skill": skill, "difficulty": d, "is_success": success})
    return changed


def test_skill_ladder_teaches_in_order_then_mixes_and_naturalizes():
    rule = make_curriculum({"rule": "skill_ladder", "order": ["jump", "fly", "hazard"], "window": 4,
                            "step": 0.5, "unlock_at": 0.5, "mix_from": 0.5, "natural_from": 0.5,
                            "adapt": "window"})
    assert isinstance(rule, SkillLadder)
    assert rule.active() == ["jump"] and rule.params()["natural"] == 0
    assert finish(rule, "jump", True) and rule.level["jump"] == 0.5
    assert rule.active() == ["jump", "fly"]  # unlocked
    assert not finish(rule, "hazard", True)  # not active yet: ignored
    finish(rule, "jump", True)
    finish(rule, "jump", True)  # at 1.0: mastered
    assert rule.mastered == {"jump"} and rule.active() == ["fly"]
    finish(rule, "fly", False)  # failing never goes below 0
    assert rule.level["fly"] == 0.0
    finish(rule, "fly", True)
    params = rule.params()
    assert set(params["mixable"]) == {"jump", "fly"} and params["mix"] > 0
    for skill in ("fly", "hazard", "hazard", "hazard", "fly"):
        finish(rule, skill, True)
    assert rule.mastered == {"jump", "fly", "hazard"} and rule.active() == []
    params = rule.params()
    assert params["natural"] == 1.0 and params["mix"] == 0.6 and params["skills"] == {}
    # Every task now replays a mastered skill with the full mix.
    task = sample_task(params, np.random.default_rng(0))
    assert task.replay and task.skill in rule.mastered and task.mix == 0.6


def test_skill_ladder_ignores_replays_and_stale_levels_and_demotes():
    rule = make_curriculum({"rule": "skill_ladder", "order": ["jump", "fly"], "window": 2, "start": 0.5,
                            "adapt": "window"})
    assert not rule.observe({"track": "skills", "skill": "jump", "difficulty": 0.5, "is_success": True, "replay": True})
    assert not rule.observe({"track": "skills", "skill": "jump", "difficulty": 0.1, "is_success": True})
    assert rule.results["jump"] == type(rule.results["jump"])([], maxlen=2)
    finish(rule, "jump", False)
    assert rule.level["jump"] == 0.45 and rule.version == 1


def test_skill_ladder_state_survives_a_resume(tmp_path):
    from noita_rl.curriculum import load_curriculum_state

    config = {"rule": "skill_ladder", "order": ["jump", "fly"], "window": 3, "start": 0.5, "adapt": "window"}
    rule = make_curriculum(config)
    finish(rule, "jump", True)
    finish(rule, "fly", True, n=2)
    rule.save_state(tmp_path / "latest")
    again = make_curriculum(config)
    assert load_curriculum_state(again, tmp_path)
    assert again.params() == rule.params() and list(again.results["fly"]) == [True, True]


def test_fixed_rule_on_the_skills_track_and_movement_unchanged():
    rule = make_curriculum({"rule": "fixed", "track": "skills", "skills": ["hazard", "fly"], "difficulty": 0.4,
                            "mix": 0.3, "natural": 0.2})
    rng = np.random.default_rng(1)
    tasks = [sample_task(rule.params(), rng) for _ in range(20)]
    assert {t.skill for t in tasks} == {"hazard", "fly"} and {t.difficulty for t in tasks} == {0.4}
    level = make_task_room(tasks[0])
    assert isinstance(level, Level) and level.meta["focus"] == tasks[0].skill
    movement = make_curriculum({"rule": "fixed", "track": "movement", "difficulty": 0.3})
    assert "mix" not in movement.config()
    assert isinstance(make_task_room(sample_task(movement.params(), rng)), Room)
    with pytest.raises(ValueError, match="Unknown fixed curriculum setting"):
        make_curriculum({"rule": "fixed", "track": "movement", "mix": 0.3})


# ----- playing levels -----------------------------------------------------------------------------


def run_right(env, max_steps=400, action=5):
    """Hold right + levitate (action 5): enough to clear low obstacles."""
    for _ in range(max_steps):
        obs, reward, terminated, truncated, info = env.step(action)
        if terminated or truncated:
            return info
    return info


def test_toy_plays_levels_with_hazards_gold_and_enemies():
    env = ToyCourseEnv(layouts=["flat"])
    open_room = from_room(Room("open"))
    obs, info = env.reset(options={"room": 1, "blueprint": open_room})
    assert info["room_name"] == "open" and env.room_names == ["open"]
    assert run_right(env)["is_success"]
    burning = from_room(Room("burning"))
    burning.fill(8, 17, 12, 17, "lava")
    burning.fill(8, 18, 12, 18, "steel_static")
    env.reset(options={"room": 1, "blueprint": burning})
    for _ in range(100):  # walk (no levitation) into the lava
        _, reward, terminated, truncated, info = env.step(2)
        if terminated:
            break
    assert info["reason"] == "died"
    greedy = from_room(Room("greedy"))
    greedy.require = ["collect_gold"]
    greedy.entities.append(Entity("data/entities/items/pickup/goldnugget_50.xml", *greedy.center(15, 17), "gold", 50))
    obs, info = env.reset(options={"room": 1, "blueprint": greedy})
    assert info["telemetry"].gold_left == 1
    info = run_right(env, action=2)  # walk: levitating would pass over the nugget
    assert info["is_success"] and info["telemetry"].gold == 50
    guarded = from_room(Room("guarded"))
    guarded.entities.append(Entity("data/entities/animals/zombie_weak.xml", *guarded.center(10, 17), "enemy"))
    env.reset(options={"room": 1, "blueprint": guarded})
    hit = False
    for _ in range(200):
        _, reward, terminated, truncated, info = env.step(2)
        hit |= reward < -0.1
        if terminated or truncated:
            break
    assert hit and info["telemetry"].hp < 4


def test_toy_runs_the_skill_curriculum():
    from noita_rl.envs import make_env

    rule = make_curriculum({"rule": "skill_ladder", "order": ["jump", "hazard"], "window": 5, "attempts": 1})
    env = make_env("toy", {}, rule.params(), seed=3)
    seen = set()
    for _ in range(6):
        obs, info = env.reset()
        assert info["track"] == "skills" and info["skill"] == "jump" and info["room_name"].startswith("sk_jp_")
        seen.add(info["room_name"])
        info = run_right(env)
        assert {"skill", "mix", "natural", "replay"} <= set(info)
    assert len(seen) == 6


def test_headless_env_sends_levels_as_files(tmp_path):
    from noita_rl.env import HeadlessNoitaEnv
    from test_headless import FakeInstance

    env = HeadlessNoitaEnv(game_dir=tmp_path, workdir=tmp_path, instance=FakeInstance(tmp_path),
                           step_timeout_s=0.5, launch_timeout_s=5)
    try:
        level = make_level(LevelTask("hazard", 0.5, 1))
        obs, info = env.reset(options={"room": 2, "blueprint": level})
        assert env.instance.game.loaded[-1] == (2, "@noita_rl_level.txt")
        assert (tmp_path / "noita_rl_level.txt").read_text(encoding="utf-8") == level.encode()
        assert info["room_name"] == level.name
    finally:
        env.close()


def test_the_mod_loads_a_level_file_from_python(game, tmp_path):  # noqa: F811
    from noita_rl.channel import FileChannel
    from test_agent import AGENT, AGENT_MOCKS, BIT, FFI_MOCK
    from test_editor import export_two_lessons

    game.execute(BIT)
    game.execute(FFI_MOCK)
    game.execute(AGENT.read_text())
    game.execute(AGENT_MOCKS)
    export_two_lessons(game)
    game.execute(f'''
        settings["noita_rl.course_slot_1"] = "lesson_01,lesson_02"
        settings["noita_rl.mode"] = "agent"
        settings["noita_rl.channel"] = [[{tmp_path}]]
        printed = {{}}
        function print(line) table.insert(printed, line) end
        world_state = {{}}  -- the room keeps it daytime
        function GameGetWorldStateEntity() return 777 end
        local first = EntityGetFirstComponent
        function EntityGetFirstComponent(e, kind, ...)
            if e == 777 then return "world" end
            if first then return first(e, kind, ...) end
        end
        local set = ComponentSetValue2
        function ComponentSetValue2(c, key, value, ...)
            if c == "world" then world_state[key] = value; return end
            return set(c, key, value, ...)
        end
        loaded = {{}}
        local load = EntityLoad
        function EntityLoad(path, x, y) table.insert(loaded, path); return load(path, x, y) end
    ''')
    game.execute((EDITOR / "editor.lua").read_text())
    channel = FileChannel(tmp_path)
    game.execute("frame = 100; boot()")
    channel.send(0, repeat=1)
    game.execute("frame = 101; noita_editor_update()")
    episode = channel.read()[1].episode
    level = rich_level()
    (tmp_path / "level.txt").write_text(level.encode(), encoding="utf-8")
    channel.send(0, command=2, blueprint="@level.txt")
    game.execute("frame = 102; noita_editor_update()")
    channel.send(0, repeat=1)
    game.execute("frame = 103; noita_editor_update()")
    p = channel.read()[1]
    assert (p.room_index, p.episode) == (2, episode + 1)
    assert (game.eval("px"), game.eval("py")) == level.spawn
    assert p.max_steps == level.frames and p.objective == 1 and p.max_hp == 6
    assert p.enemies_alive == 1 and p.gold_left == 1
    assert (game.eval("world_state.time"), game.eval("world_state.time_dt")) == (0, 0)
    assert "data/entities/props/physics_box_explosive.xml" in list(game.eval("loaded").values())
    # A missing file starts nothing and says why.
    channel.send(0, command=1, blueprint="@missing.txt")
    game.execute("frame = 104; noita_editor_update()")
    channel.send(0, repeat=1)
    game.execute("frame = 105; noita_editor_update()")
    assert channel.read()[1].episode == episode + 1
    assert "ignored a room from Python" in game.eval("printed[#printed]")


# ----- playing the curriculum yourself ------------------------------------------------------------


def test_the_tour_follows_the_curriculum_from_start_to_end():
    from noita_rl.levels.cli import tour

    levels = tour(count=12, seed=1)
    assert len(levels) == 12
    first, last = levels[0].meta, levels[-1].meta
    assert first["focus"] == "jump" and first["mix"] == 0 and first["natural"] == 0
    assert last["tour"]["progress"] == 1.0 and last["natural"] == 1.0 and last["mix"] > 0
    assert all(check(level).ok for level in levels)


def test_a_course_written_to_mod_settings_plays_in_the_mod(lua, tmp_path):  # noqa: F811
    from noita_rl.levels.cli import write_course
    from noita_rl.modsettings import encode_mod_settings, parse_mod_settings

    path = tmp_path / "mod_settings.bin"
    path.write_bytes(encode_mod_settings({
        "noita_rl.mode": ("editor", "agent"),  # changed in the menu, applies at the next new game
        "noita_rl.room_lesson_01": "NRE2:keep",
        "noita_rl.course_slot_1": "lesson_01,old_kept",
        "noita_rl.room_old_kept": "NRL1;name old_kept",  # still in a course: kept
        "noita_rl.room_old_gone": "NRL1;name old_gone",  # generated, in no course: removed
        "other_mod.setting": 3.0,
    }))
    levels = [make_level(LevelTask(skill, 0.7, 2, mix=0.5, mix_skills=MIX, natural=0.8)) for skill in ("hazard", "collect")]
    write_course(levels, 9, path)
    after = parse_mod_settings(path.read_bytes(), pairs=True)
    assert after["noita_rl.mode"] == ("editor", "agent") and after["other_mod.setting"] == (3.0, 3.0)
    assert "noita_rl.room_old_gone" not in after and "noita_rl.room_old_kept" in after
    assert after["noita_rl.course_slot_9"][0] == ",".join(lv.name for lv in levels)
    assert (tmp_path / "mod_settings.bin.bak").exists()
    L = lua.globals().NoitaLevel
    for level in levels:  # what the mod's course_rooms does with each room
        loaded, why = decode(L, after[f"noita_rl.room_{level.name}"][0])
        assert loaded is not None and L.problem(loaded) is None, why
    write_course(levels[:1], 9, path, human=True)
    after = parse_mod_settings(path.read_bytes())
    assert after["noita_rl.mode"] == "human" and after["noita_rl.play_course"] == "9"
    assert f"noita_rl.room_{levels[1].name}" not in after  # dropped from the course: removed


# ----- real biomes (levels.biome) -------------------------------------------------------------------


def corner_template(side, num_color, vary_x, vary_y):
    """A blank herringbone corner template in stbhw's layout, with its header."""
    nc = num_color
    horz_w, horz_h = nc[1] * nc[2] * nc[3] * vary_x, nc[0] * nc[1] * nc[2] * vary_y
    vert_w, vert_h = nc[0] * nc[3] * nc[2] * vary_y, nc[1] * nc[0] * nc[3] * vary_x
    width = max(horz_w * (2 * side + 3), vert_w * (side + 3))
    height = 2 + horz_h * (side + 3) + 2 + vert_h * (2 * side + 3)
    image = np.full((height, width, 3), 255, dtype=np.uint8)
    flat = image[0].reshape(-1)
    for i, value in enumerate(nc[:4] + [vary_x, vary_y, side, 0xC0, 0]):
        flat[width * 3 - 1 - i] = value ^ ((i * 55) & 0xFF)
    return image


def paint_template(image, side, num_color, vary_x, vary_y, paint):
    """Write tile pixels into the template at stbhw's positions (same walk as parse_template)."""
    nc = num_color
    order = {"h": 0, "v": 0}

    def put(kind, xpos, ypos, constraints):
        pixels = paint(kind, order[kind], constraints)
        h, w = pixels.shape[:2]
        image[ypos + 1:ypos + 1 + h, xpos + 1:xpos + 1 + w] = pixels
        order[kind] += 1

    ypos = 2
    for k in range(nc[2]):
        for j in range(nc[1]):
            for i in range(nc[0]):
                for _ in range(vary_y):
                    xpos = 0
                    for _v in range(vary_x):
                        for c in range(nc[3]):
                            for b in range(nc[2]):
                                for a in range(nc[1]):
                                    put("h", xpos, ypos, (a, b, c, i, j, k))
                                    xpos += 2 * side + 3
                    ypos += side + 3
    ypos += 2
    for k in range(nc[3]):
        for j in range(nc[0]):
            for i in range(nc[1]):
                for _ in range(vary_x):
                    xpos = 0
                    for _v in range(vary_y):
                        for c in range(nc[2]):
                            for b in range(nc[3]):
                                for a in range(nc[0]):
                                    put("v", xpos, ypos, (a, b, c, i, j, k))
                                    xpos += side + 3
                    ypos += 2 * side + 3


def made_up_template(side=6, num_color=(1, 2, 1, 2), vary=2, paint=None):
    image = corner_template(side, list(num_color), vary, vary)
    paint_template(image, side, list(num_color), vary, vary, paint)
    return image


def test_area_tiles_are_read_and_laid_like_stbhw():
    from noita_rl.levels.biome import generate, parse_template

    def paint(kind, n, constraints):  # every tile one colour that names it
        shape = (6, 12) if kind == "h" else (12, 6)
        return np.full((*shape, 3), (1 if kind == "h" else 2, n, sum(constraints)), dtype=np.uint8)

    ts = parse_template(made_up_template(paint=paint))
    assert ts.is_corner and ts.num_color[:4] == [1, 2, 1, 2] and ts.short_side == 6
    assert len(ts.h_tiles) == len(ts.v_tiles) == (2 * 1 * 2 * 2) * (1 * 2 * 1 * 2)  # stbhw's counts
    for kind, tiles in (("h", ts.h_tiles), ("v", ts.v_tiles)):
        for n, tile in enumerate(tiles):
            assert (tile.pixels == ((1 if kind == "h" else 2) << 16 | n << 8 | sum(tile.constraints))).all()
    out = generate(ts, 50, 40, random.Random(1))
    names = {(int(v) >> 16, (int(v) >> 8) & 0xFF) for v in np.unique(out)}
    assert all(kind in (1, 2) for kind, _ in names) and len(names) > 8  # covered, and varied
    assert (generate(ts, 50, 40, random.Random(1)) == out).all()


def made_up_biome():
    """Floors with gaps to fall through, and a red enemy marker in every tile."""
    from noita_rl.levels.biome import Biome, parse_template

    def paint(kind, n, constraints):
        h, w = (6, 12) if kind == "h" else (12, 6)
        tile = np.zeros((h, w, 3), dtype=np.uint8)
        for row in ([h - 1] if kind == "h" else [5, 11]):
            tile[row, :] = 255
            gap = (n * 3 + row) % (w - 3) + 1
            tile[row, gap:gap + 2] = 0
        tile[1, 1] = (255, 0, 0)
        return tile

    ts = parse_template(made_up_template(paint=paint))
    return Biome("coalmine", ts, materials={}, spawns={0xFF0000: "spawn_small_enemies"},
                 rock=[("rock_static", 0.0, 9.0)], rare=[])


def test_area_from_a_made_up_biome():
    from noita_rl.levels.biome import make_area

    biome = made_up_biome()
    for d, skill in ((0.9, "jump"), (1.0, "evade"), (0.95, "collect"), (0.9, "survive")):
        level = make_area(LevelTask(skill, d, 2), biome)
        assert level.cell == 10 and level.problem() is None and check(level).ok
        assert level.meta["source"] == "biome"
        if skill == "survive":
            assert level.objective == "survive" and level.goal is None
            continue
        spawn_row = level.cell_of(*level.spawn)[1]
        goal_row = level.cell_of(level.goal[0], level.goal[3])[1]
        assert spawn_row < level.rows / 3 and goal_row - spawn_row >= level.rows * 0.35
    evade = make_area(LevelTask("evade", 1.0, 2), biome)
    assert (evade.cols, evade.rows) == (96, 72) and any(e.role == "enemy" for e in evade.entities)
    assert make_area(LevelTask("jump", 0.9, 2), biome).encode() == make_area(LevelTask("jump", 0.9, 2), biome).encode()


def test_area_difficulty_09_and_up_uses_the_biome(monkeypatch):
    from noita_rl.levels import biome as bm

    monkeypatch.setattr(bm, "load_biome", lambda *a, **k: made_up_biome())
    assert make_level(LevelTask("fly", 0.95, 1)).meta["source"] == "biome"
    assert make_level(LevelTask("fly", 0.85, 1)).meta.get("source") != "biome"


def test_area_from_the_installed_game():
    from noita_rl.levels.biome import find_game_data, load_biome

    if find_game_data() is None:
        pytest.skip("Noita isn't installed here")
    level = make_level(LevelTask("evade", 1.0, 0, mix=0.5))
    assert level.meta["built"] == ["area:coalmine"] and check(level).ok
    assert {"wood_static", "rock_static_wet"} <= set(level.palette)
    assert load_biome().tileset.short_side == 13


# ----- starting inventories ---------------------------------------------------------------------------


def test_inventories_are_the_ones_a_new_game_can_start_with():
    from noita_rl.levels.inventory import BOLT_SPELLS, BOMB_SPELLS, ODD_LIQUIDS, starting_inventory

    seen_spells, flasks = set(), set()
    for seed in range(400):
        (bolt, bomb), (flask,) = starting_inventory(random.Random(seed))
        s = bolt.stats
        assert 2 <= s["capacity"] <= 3 and 20 <= s["reload"] <= 28 and 9 <= s["delay"] <= 15
        assert 25 <= s["charge"] <= 40 and 80 <= s["mana"] <= 130 and 1 <= len(bolt.spells) <= s["capacity"]
        assert len(set(bolt.spells)) == 1 and bolt.spells[0] in ("LIGHT_BULLET", *BOLT_SPELLS)
        b = bomb.stats
        assert b["capacity"] == 1 and 1 <= b["reload"] <= 10 and 3 <= b["delay"] <= 8 and 80 <= b["mana"] <= 110
        assert bomb.spells[0] in BOMB_SPELLS
        seen_spells.update(bolt.spells + bomb.spells)
        flasks.add(flask)
    assert seen_spells == {"LIGHT_BULLET", *BOLT_SPELLS, *BOMB_SPELLS}
    assert {"water", "blood", "mud", *ODD_LIQUIDS[:2]} <= flasks
    (bolt, bomb), flask = starting_inventory(random.Random(0), after_death=False)
    assert set(bolt.spells) == {"LIGHT_BULLET"} and bomb.spells == ["BOMB"] and flask == ["water"]


def test_generated_levels_carry_an_inventory_to_the_mod(lua):  # noqa: F811
    level = make_level(LevelTask("jump", 0.3, 4))
    assert len(level.wands) == 2 and len(level.potions) == 1 and level.wands[0].stats
    assert Level.from_json(level.to_json()).encode() == level.encode()
    L = lua.globals().NoitaLevel
    got, why = decode(L, level.encode())
    assert got is not None, why
    bolt, bomb, flask = (got.wands[i] for i in (1, 2, 3))
    assert bolt.entity == level.wands[0].entity and list(bolt.spells.values()) == level.wands[0].spells
    assert {k: bolt.stats[k] for k in level.wands[0].stats} == level.wands[0].stats
    assert flask.entity == L.FLASK and flask.material == level.potions[0]
    # Applying it: the wand's own random script and spells go, the level's stats and spells come.
    lua.execute("function dofile_once() end")
    lua.execute((ROOT / "mod/files/editor/loadout.lua").read_text())
    lua.execute('''
        log = {}
        local next_id = 100
        function EntityLoad(path) next_id = next_id + 1; table.insert(log, "load " .. path); return next_id end
        function edit_component() end
        function EntityGetAllChildren(e) if e == 1 then return {50} end return {e * 10} end
        function EntityGetName(e) return e == 50 and "inventory_quick" or "" end
        function GameKillInventoryItem() end
        function EntityGetComponentIncludingDisabled(e, kind)
            return {"lua_rng", "lua_other"}
        end
        function ComponentGetValue2(c, key)
            if c == "lua_rng" then return "data/scripts/gun/procedural/starting_wand.lua" end
            return "data/scripts/other.lua"
        end
        function EntityRemoveComponent(e, c) table.insert(log, "remove " .. c) end
        function EntityKill(e) table.insert(log, "kill " .. e) end
        function EntityGetFirstComponentIncludingDisabled(e, kind) return "ability" .. e end
        function ComponentSetValue2(c, key, value) table.insert(log, c .. " " .. key .. "=" .. tostring(value)) end
        function ComponentObjectSetValue2(c, obj, key, value) table.insert(log, c .. " " .. obj .. "." .. key .. "=" .. tostring(value)) end
        function AddGunAction(e, action) table.insert(log, "spell " .. e .. " " .. action) end
        function AddMaterialInventoryMaterial(e, material, amount) table.insert(log, "fill " .. e .. " " .. material .. " " .. amount) end
        function GamePickUpInventoryItem(p, e) table.insert(log, "pick " .. e) end
    ''')
    lua.globals().noita_rl_apply_loadout(1, lua.eval("function(w) return {player = {hp = 4, gold = 0, inventory = w}} end")(got.wands))
    log = list(lua.eval("log").values())
    stats = level.wands[0].stats
    assert "remove lua_rng" in log and "remove lua_other" not in log and "kill 1010" in log
    assert f"ability101 mana_max={stats['mana']}" in log
    assert f"ability101 gun_config.deck_capacity={stats['capacity']}" in log
    assert f"ability101 gunaction_config.fire_rate_wait={stats['delay']}" in log
    assert "ability102 gun_config.shuffle_deck_when_empty=true" in log
    assert log.count(f"spell 101 {level.wands[0].spells[0]}") == len(level.wands[0].spells)
    assert f"fill 103 {level.potions[0]} 1000" in log and "pick 103" in log


# ----- adapting to each room -------------------------------------------------------------------------


def room(rule, skill, tries, solved, difficulty=None):
    d = rule.level[skill] if difficulty is None else difficulty
    return rule.observe({"track": "skills", "skill": skill, "difficulty": d, "is_success": solved,
                         "room_done": True, "room_solved": solved, "room_tries": tries})


def test_skill_ladder_adapts_after_every_room():
    rule = make_curriculum({"rule": "skill_ladder", "order": ["jump", "fly"], "start": 0.5, "step": 0.1})
    assert rule.params()["attempts"] == 5
    assert room(rule, "jump", 1, True) and rule.level["jump"] == 0.6  # first try: harder
    assert room(rule, "jump", 2, True) and rule.level["jump"] == 0.65  # second try: a bit harder
    assert not room(rule, "jump", 4, True) and rule.level["jump"] == 0.65  # took a while: same
    assert room(rule, "jump", 5, False) and rule.level["jump"] == 0.55  # never solved: easier
    unfinished = {"track": "skills", "skill": "jump", "difficulty": 0.55, "is_success": False,
                  "room_done": False, "room_tries": 2}
    assert not rule.observe(unfinished)  # another try of the same room comes next
    assert not room(rule, "jump", 1, True, difficulty=0.1)  # an old room from another env
    rule.level["jump"] = 1.0
    for _ in range(2):
        room(rule, "jump", 1, True)
    assert "jump" not in rule.mastered
    room(rule, "jump", 1, True)
    assert "jump" in rule.mastered and rule.active() == ["fly"]
    again = make_curriculum({"rule": "skill_ladder", "order": ["jump", "fly"], "start": 0.5, "step": 0.1})
    again.load_state(rule.state())
    assert again.params() == rule.params()


def test_a_failed_room_is_tried_again_then_replaced():
    from noita_rl.envs import make_env

    params = {**make_curriculum({"rule": "fixed", "track": "skills", "skills": ["jump"], "difficulty": 0.3,
                                 "attempts": 3}).params()}
    env = make_env("toy", {"layouts": ["flat"]}, params, seed=5)
    names, ends = [], []
    for _ in range(4):
        obs, info = env.reset()
        names.append(info["room_name"])
        while True:
            obs, reward, terminated, truncated, info = env.step(0)  # stand still: time runs out
            if terminated or truncated:
                ends.append((info["room_try"], info["room_done"], info["room_tries"]))
                break
    assert names[0] == names[1] == names[2] != names[3]
    assert ends[:3] == [(1, False, 1), (2, False, 2), (3, True, 3)] and ends[3][0] == 1
