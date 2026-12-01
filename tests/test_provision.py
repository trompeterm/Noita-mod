from pathlib import Path

import pytest

from noita_rl.modsettings import (
    encode_mod_settings,
    fastlz_literals,
    parse_mod_settings,
    read_mod_settings,
)
from noita_rl.provision import flat_room, provision, step_room

ROOT = Path(__file__).resolve().parents[1]


def lua_model():
    lupa = pytest.importorskip("lupa")
    lua = lupa.LuaRuntime()
    lua.execute((ROOT / "mod/files/editor/model.lua").read_text(encoding="utf-8"))
    return lua.globals().EditorModel


def test_mod_settings_round_trip_every_type():
    settings = {"s": "agent", "t": True, "f": False, "n": 2.0, "none": None, "long": "x" * 1000}
    data = encode_mod_settings(settings)
    compressed, uncompressed = int.from_bytes(data[:4], "little"), int.from_bytes(data[4:8], "little")
    assert compressed != uncompressed  # Noita ignores a body stored uncompressed
    assert parse_mod_settings(data) == settings


def test_fastlz_literals_decode():
    from noita_rl.modsettings import fastlz_decompress

    for size in (1, 31, 32, 33, 1000):
        data = bytes(range(256)) * 4
        data = data[:size]
        assert fastlz_decompress(fastlz_literals(data), size) == data


def test_rooms_are_valid_in_the_mod_model():
    M = lua_model()
    assert flat_room("my_room").encode() == M.encode(M.new())
    for room in (flat_room(), step_room()):
        decoded = M.decode(room.encode())
        assert decoded is not None
        assert M.problem(decoded) is None


def test_provision_writes_an_agent_course(tmp_path):
    (tmp_path / "_version_hash.txt").write_text("abc123\n")
    provision(tmp_path, [flat_room(), step_room()], slot=2, internal_size=(640, 360))
    settings = read_mod_settings(tmp_path / "save00" / "mod_settings.bin")
    assert settings["noita_rl.mode"] == "agent"
    assert settings["noita_rl.play_course"] == "2"
    assert settings["noita_rl.course_slot_2"] == "flat,step"
    assert settings["noita_rl.room_step"] == step_room().encode()
    assert 'name="noita_rl"' in (tmp_path / "save00" / "mod_config.xml").read_text()
    config = (tmp_path / "save_shared" / "config.xml").read_text()
    for expected in ('last_started_game_version_hash="abc123"', 'mods_disclaimer_accepted="1"',
                     'application_pause_when_unfocused="0"', 'internal_size_w="640"', 'window_w="1280"'):
        assert expected in config
