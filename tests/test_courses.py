"""Shared courses: export from Noita's settings to courses/*.json, bundle into the mod on
install, and play or load them in game without any local rooms."""
import json
import shutil

import pytest

from noita_rl import cli
from noita_rl.courses import Blueprint, course_document, load_course, render_lua
from test_editor import EDITOR, ROOT, editor_message, game, lua, write_mod_settings  # noqa: F401


@pytest.fixture
def blueprints(lua):  # noqa: F811
    """Two valid rooms made by the real editor model."""
    lua.execute("""
        local M = EditorModel
        first = M.new(); first.name = "jump_gap"
        M.paint(first, 18 * M.width + 15, "material", 6) -- lava in the floor
        M.paint(first, 10 * M.width + 20, "entity", 3)  -- a gold pickup
        second = M.new(); second.name = "walk"
    """)
    return {"jump_gap": lua.eval("EditorModel.encode(first)"), "walk": lua.eval("EditorModel.encode(second)")}


def test_course_document_embeds_rooms_with_a_readable_preview(blueprints):
    doc = course_document("basics", ["walk", "jump_gap", "walk"], blueprints, "walk, then jump a pit")
    assert doc["rooms"] == ["walk", "jump_gap", "walk"] and set(doc["room_blueprints"]) == {"walk", "jump_gap"}
    room = doc["room_blueprints"]["jump_gap"]
    assert room["objective"] == "reach_goal" and room["time_limit_s"] == 30
    preview = room["preview"]
    assert len(preview) == 20 and all(len(row) == 32 for row in preview)
    assert preview[0] == "=" * 32 and preview[16][3] == "P"  # steel ceiling, player spawn
    assert preview[18][14] == "L" and preview[10][19] == "g"  # lava in the floor, gold
    assert preview[14][27:31] == "GGGG"  # the goal zone
    with pytest.raises(ValueError, match="no saved blueprint"):
        course_document("basics", ["walk", "missing"], blueprints)
    with pytest.raises(ValueError, match="Course name"):
        course_document("Bad Name", ["walk"], blueprints)


def test_a_tampered_course_file_is_rejected(tmp_path, blueprints):
    path = tmp_path / "basics.json"
    doc = course_document("basics", ["walk"], blueprints)
    doc["room_blueprints"]["walk"]["blueprint"] = doc["room_blueprints"]["walk"]["blueprint"][:-50]
    path.write_text(json.dumps(doc))
    with pytest.raises(ValueError, match="walk"):
        load_course(path)
    (tmp_path / "renamed.json").write_text(json.dumps(course_document("basics", ["walk"], blueprints)))
    with pytest.raises(ValueError, match="file name"):
        load_course(tmp_path / "renamed.json")


def test_python_decoder_matches_the_mod(lua, blueprints):  # noqa: F811
    room = Blueprint.decode(blueprints["jump_gap"])
    assert room.name == "jump_gap" and room.goal == (27, 14, 30, 17)
    assert room.spawn == lua.eval(f'EditorModel.decode("{blueprints["jump_gap"]}").spawn')
    with pytest.raises(ValueError):
        Blueprint.decode("NRE2:nonsense")


def test_export_command_writes_the_slot_from_noita_settings(tmp_path, blueprints, capsys):
    settings = tmp_path / "mod_settings.bin"
    write_mod_settings(settings, {
        "noita_rl.agent_overlay": True,  # a bool setting (4 bytes in Noita's format)
        "noita_rl.course_slot_2": "walk,jump_gap",
        "noita_rl.room_walk": blueprints["walk"], "noita_rl.room_jump_gap": blueprints["jump_gap"],
    })
    out = tmp_path / "courses"
    args = ["courses", "export", "--slot", "2", "--name", "basics", "--settings", str(settings), "--dir", str(out)]
    assert cli.main(args) == 0
    assert load_course(out / "basics.json")["rooms"] == ["walk", "jump_gap"]
    assert cli.main(args) == 1 and "--overwrite" in capsys.readouterr().out  # never silently replaced
    assert cli.main([*args, "--overwrite", "--description", "two rooms"]) == 0
    assert cli.main(["courses", "export", "--slot", "5", "--name", "x", "--settings", str(settings),
                     "--dir", str(out)]) == 1  # empty slot
    assert cli.main(["courses", "list", "--settings", str(settings), "--dir", str(out)]) == 0
    listed = capsys.readouterr().out
    assert "basics" in listed and "two rooms" in listed and "slot 2: 2 rooms" in listed


def test_install_bundles_repo_courses_into_the_mod(tmp_path, blueprints, monkeypatch, lua):  # noqa: F811
    repo = tmp_path / "repo"
    shutil.copytree(ROOT / "mod", repo / "mod")
    (repo / "courses").mkdir()
    (repo / "courses" / "basics.json").write_text(json.dumps(course_document("basics", ["walk", "jump_gap"], blueprints)))
    monkeypatch.setattr(cli, "noita_is_running", lambda: False)
    dest = tmp_path / "installed"
    args = cli.build_parser().parse_args(["install-mod", "--source", str(repo / "mod"), "--dest", str(dest)])
    assert cli.cmd_install_mod(args) == 0
    lua.execute((dest / "files" / "shared_courses.lua").read_text())
    assert lua.eval("NOITA_RL_SHARED_COURSES[1].name") == "basics"
    assert lua.eval("NOITA_RL_SHARED_COURSES[1].rooms[2]") == "jump_gap"
    assert lua.eval("EditorModel.decode(NOITA_RL_SHARED_COURSES[1].blueprints.walk).name") == "walk"
    assert cli.stale_mod_files(repo / "mod", dest) == []
    (repo / "courses" / "more.json").write_text(json.dumps(course_document("more", ["walk"], blueprints)))
    assert cli.stale_mod_files(repo / "mod", dest) == ["files/shared_courses.lua"]  # new course: reinstall
    (repo / "courses" / "broken.json").write_text("{}")
    assert cli.cmd_install_mod(args) == 1  # a bad course stops the install, the old one stays


def test_render_lua_escapes_text(blueprints, lua):  # noqa: F811
    doc = course_document("basics", ["walk"], blueprints, 'quote " backslash \\ newline\nend')
    lua.execute(render_lua([doc]))
    assert lua.eval("NOITA_RL_SHARED_COURSES[1].description") == 'quote " backslash \\ newline\nend'


def share(game, blueprints, course="basics", rooms=("walk", "jump_gap")):  # noqa: F811
    doc = course_document(course, list(rooms), blueprints)
    game.execute(render_lua([doc]))


def test_human_mode_plays_a_shared_course_without_local_rooms(game, blueprints):  # noqa: F811
    share(game, blueprints)
    game.execute("""
        settings["noita_rl.mode"] = "human"
        settings["noita_rl.play_course"] = "shared:basics"
    """)
    game.execute((EDITOR / "editor.lua").read_text())
    game.execute("frame = 100; boot(); noita_editor_update()")
    assert game.eval("px") == 28  # playing room 1 of the shared course
    assert game.eval('settings["noita_rl.room_walk"]') is None  # nothing needed locally
    game.execute("frame = 110; px, py = 230, 130; noita_editor_update()")
    assert game.eval("px") == 512 + 28  # on to room 2


def test_a_missing_shared_course_says_how_to_get_it(game):  # noqa: F811
    game.execute("""
        settings["noita_rl.mode"] = "human"
        settings["noita_rl.play_course"] = "shared:nope"
        boot()
    """)
    assert "install-mod" in editor_message(game)


def test_editor_loads_a_shared_course_into_your_library(game, blueprints):  # noqa: F811
    share(game, blueprints)
    game.execute("""
        settings["noita_rl.room_walk"] = "my own different walk"
    """)
    game.execute((EDITOR / "editor.lua").read_text())
    game.execute("boot()")
    for _ in range(9):  # step past the nine local slots to the shared course
        game.execute("buttons[66] = true; noita_editor_update()")
    game.execute("buttons[68] = true; noita_editor_update()")  # Load course
    assert game.eval('settings["noita_rl.course"]') == "walk,jump_gap"
    assert game.eval('settings["noita_rl.room_jump_gap"]') == blueprints["jump_gap"]  # imported
    assert game.eval('settings["noita_rl.room_walk"]') == "my own different walk"  # yours is kept
    assert "Kept your own, different version of: walk" in editor_message(game)
    game.execute("buttons[67] = true; noita_editor_update()")  # Save into a shared slot: refused
    assert "come from the repository" in editor_message(game)


def test_mod_settings_offer_shared_courses(lua, blueprints):  # noqa: F811
    lua.execute("""
        settings, next_values = {}, {}
        function dofile() end
        function ModSettingGet(key) return settings[key] end
        function ModSettingGetNextValue(key) return next_values[key] end
        function ModSettingSetNextValue(key, value) next_values[key] = value end
        function mod_setting_get_id(mod_id, setting) return mod_id .. "." .. setting.id end
        function mod_setting_tooltip() end
        mod_setting_group_x_offset = 0
        click, labels = nil, {}
        function GuiButton(_, _, _, _, text) table.insert(labels, text); local c = click; click = nil; return c == "left", c == "right" end
    """)
    lua.execute(render_lua([course_document("basics", ["walk"], blueprints)]))
    lua.execute((ROOT / "mod/settings.lua").read_text())
    lua.execute("""
        settings["noita_rl.course_slot_3"] = "walk"
        next_values["noita_rl.play_course"] = "3"
        local course = mod_settings[2]
        click = "left"; course.ui_fn("noita_rl", 1, true, 1, course)
    """)
    assert lua.eval('next_values["noita_rl.play_course"]') == "shared:basics"
    lua.execute('mod_settings[2].ui_fn("noita_rl", 1, true, 1, mod_settings[2])')
    assert lua.eval("labels[#labels]").startswith("Course to play: shared basics  (1 rooms: walk")
    lua.execute('click = "left"; mod_settings[2].ui_fn("noita_rl", 1, true, 1, mod_settings[2])')
    assert lua.eval('next_values["noita_rl.play_course"]') == "3"  # wraps around to your slot
