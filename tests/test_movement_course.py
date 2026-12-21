"""The hand-drawn movement course: valid rooms, and generated files that match the drawings."""
import importlib.util

from test_editor import ROOT, lua  # noqa: F401 (fixture)

from noita_rl.envs import course_rooms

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
