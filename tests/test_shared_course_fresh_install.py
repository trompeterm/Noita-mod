"""A teammate's first run: a clean copy of the repo, `install-mod` into an empty Noita mods
folder, Noita settings with no rooms or courses of their own, then RL agent mode on each
shared course in courses/. Every room must load from the course file and be completable."""
import shutil

import pytest

from noita_rl import cli
from noita_rl.courses import load_courses
from noita_rl.telemetry.agent_packet import Reason
from test_agent import AGENT_MOCKS, BIT, _upvalue_run, strip_packet
from test_editor import ROOT, game, lua  # noqa: F401 (fixtures)

COURSES = [course["name"] for course in load_courses(ROOT / "courses")]


@pytest.fixture
def teammate_install(tmp_path, monkeypatch):
    """What a teammate has after cloning and running `uv run noita-rl install-mod`."""
    clone = tmp_path / "clone"
    shutil.copytree(ROOT / "mod", clone / "mod")
    shutil.copytree(ROOT / "courses", clone / "courses")
    installed = tmp_path / "Noita" / "mods" / "noita_rl"
    monkeypatch.setattr(cli, "noita_is_running", lambda: False)
    args = cli.build_parser().parse_args(["install-mod", "--no-export", "--source", str(clone / "mod"), "--dest", str(installed)])
    assert cli.cmd_install_mod(args) == 0
    assert cli.stale_mod_files(clone / "mod", installed) == []
    return installed


@pytest.mark.skipif(not COURSES, reason="no shared courses in courses/")
@pytest.mark.parametrize("name", COURSES)
def test_a_teammate_can_run_the_agent_on_a_shared_course(name, teammate_install, game):  # noqa: F811
    course = next(c for c in load_courses(ROOT / "courses") if c["name"] == name)
    files = teammate_install / "files"
    game.execute(BIT)
    game.execute((files / "agent" / "agent.lua").read_text())
    game.execute(AGENT_MOCKS)
    game.execute((files / "shared_courses.lua").read_text())
    # Their Noita settings: only the two choices they make in Mod settings. No rooms, no slots.
    game.execute(f'settings = {{["noita_rl.mode"] = "agent", ["noita_rl.play_course"] = "repo:{name}"}}')
    game.execute((files / "editor" / "editor.lua").read_text())

    game.execute("frame = 100; boot(); frame = 101; noita_editor_update()")
    packet = strip_packet(game)
    assert (packet.room_index, packet.room_count, packet.terminal) == (1, len(course["rooms"]), False)

    frame = 101
    for index in range(1, len(course["rooms"]) + 1):
        packet = strip_packet(game)
        assert packet.room_index == index and not packet.terminal, f"room {index} did not start"
        # Walk the player into this room's goal (as the agent would), in world coordinates.
        goal = game.eval("EditorModel.goal_rect(" + _upvalue_run("room") + ")")
        ox = (index - 1) * 512
        frame += 1
        game.execute(f"px, py = {ox + (goal[1] + goal[3]) / 2}, {(goal[2] + goal[4]) / 2}; "
                     f"frame = {frame}; noita_editor_update()")
        packet = strip_packet(game)
        assert packet.terminal and packet.reason == Reason.SUCCESS, f"room {index} ({course['rooms'][index - 1]})"
        frame += 31  # the result is held for 30 frames, then the next room starts
        game.execute(f"frame = {frame}; noita_editor_update()")

    assert strip_packet(game).room_index == 1  # finished the course: back to room 1
    created = game.eval('(function() local n = {} for k in pairs(settings) do '
                        'if string.find(k, "noita_rl.room_", 1, true) then table.insert(n, k) end end '
                        'return table.concat(n, ",") end)()')
    assert created == ""  # played entirely from the course file


@pytest.mark.skipif(not COURSES, reason="no shared courses in courses/")
def test_a_teammate_sees_the_shared_courses_in_mod_settings(teammate_install, lua):  # noqa: F811
    lua.execute("""
        settings, next_values = {}, {}
        function ModSettingGet(key) return settings[key] end
        function ModSettingGetNextValue(key) return next_values[key] end
        function ModSettingSetNextValue(key, value) next_values[key] = value end
        function mod_setting_get_id(mod_id, setting) return mod_id .. "." .. setting.id end
        function mod_setting_tooltip() end
        mod_setting_group_x_offset = 0
        click = nil
        function GuiButton() local c = click; click = nil; return c == "left", false end
    """)
    installed = str(teammate_install).replace("\\", "/")
    # settings.lua loads mods/noita_rl/files/shared_courses.lua; point that path at the install.
    lua.execute(f"""
        function dofile(path)
            if path == "mods/noita_rl/files/shared_courses.lua" then
                local f = assert(io.open("{installed}/files/shared_courses.lua"))
                local source = f:read("*a"); f:close()
                assert(loadstring(source))()
            end
        end
    """)
    lua.execute((teammate_install / "settings.lua").read_text())
    lua.execute('click = "left"; mod_settings[2].ui_fn("noita_rl", 1, true, 1, mod_settings[2])')
    assert lua.eval('next_values["noita_rl.play_course"]') == f"repo:{COURSES[0]}"
