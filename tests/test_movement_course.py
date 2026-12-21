"""The hand-drawn movement course: valid rooms, and generated files that match the drawings."""
import importlib.util

from noita_rl.envs import course_rooms
from test_editor import ROOT, lua  # noqa: F401 (fixture)

spec = importlib.util.spec_from_file_location("build_movement", ROOT / "courses/build_movement.py")
build_movement = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build_movement)


def test_rooms_are_playable_and_the_mod_reads_them(lua):  # noqa: F811
    rooms = course_rooms(str(ROOT / "courses/movement.json"))
    assert rooms == list(build_movement.build().values()) and len(rooms) == 10
    for text in rooms:
        lua.globals().text = text
        assert lua.eval("EditorModel.decode(text) ~= nil")
        assert lua.eval("EditorModel.problem(EditorModel.decode(text))") is None
        assert lua.eval("EditorModel.encode(EditorModel.decode(text)) == text")


def test_generated_files_are_up_to_date():
    for path, text in build_movement.files().items():
        assert path.read_text(encoding="utf-8") == text, f"run courses/build_movement.py ({path.name})"


def load(lua_runtime, number):
    lua_runtime.globals().text = list(build_movement.build().values())[number - 1]
    lua_runtime.execute("""
        room = EditorModel.decode(text)
        paths = EditorModel.goal_paths(room)
        function left(x, y) return EditorModel.path_distance(room, paths, 0, 0, x, y) end
        function straight(x, y) return EditorModel.goal_distance(room, 0, 0, x, y) end
    """)
    return lua_runtime.eval("left"), lua_runtime.eval("straight")


def test_progress_follows_the_way_around_the_platform(lua):  # noqa: F811
    left, straight = load(lua, 4)  # the goal is right below a wide platform
    # Walking off the platform costs straight-line progress but earns path progress.
    assert straight(60, 29) > straight(132, 29) and left(60, 29) < left(132, 29) - 60
    way = [(132, 29), (90, 29), (40, 29), (16, 32), (16, 80), (60, 110), (112, 125)]
    distances = [left(x, y) for x, y in way]
    assert distances == sorted(distances, reverse=True) and distances[-1] == 0


def test_progress_paths_avoid_lava_but_not_water(lua):  # noqa: F811
    left, _ = load(lua, 5)
    assert left(124, 140) is None  # deep in the lava
    over_lava = left(28, 132)
    left, _ = load(lua, 9)
    assert left(124, 140) is not None and left(28, 132) <= over_lava


def test_every_room_has_a_way_to_its_goal(lua):  # noqa: F811
    for number in range(1, 11):
        load(lua, number)
        assert lua.eval("paths[room.spawn]") is not None


def test_a_walled_off_goal_has_no_path(lua):  # noqa: F811
    load(lua, 1)
    lua.execute("""
        for y = 0, EditorModel.height - 1 do room.tiles[y * EditorModel.width + 17] = 4 end
        paths = EditorModel.goal_paths(room)
    """)
    assert lua.eval("paths[room.spawn]") is None


def test_unseen_rooms_are_playable_and_not_in_training(lua):  # noqa: F811
    def layout(text):
        return text.split(":")[1:5]  # everything but the name

    rooms = course_rooms(str(ROOT / "courses/movement_test.json"))
    assert rooms == list(build_movement.build_test().values()) and len(rooms) == 20
    trained = [layout(text) for text in build_movement.build().values()]
    for text in rooms:
        assert layout(text) not in trained
        lua.globals().text = text
        assert lua.eval("EditorModel.problem(EditorModel.decode(text))") is None
        assert lua.eval("EditorModel.goal_paths(EditorModel.decode(text))[EditorModel.decode(text).spawn]") is not None
