from pathlib import Path

import pytest

from noita_rl import benchmark, generator
from noita_rl.cli import build_parser
from noita_rl.generator import LAVA, ROCK, make_room
from noita_rl.provision import STEEL, WIDTH

ROOT = Path(__file__).resolve().parents[1]
GRID = [(d / 20, seed) for d in range(21) for seed in range(12)]


def interior(room):
    """Materials inside the steel shell (walls, floor rows 18-19 and ceiling excluded)."""
    return {room.tiles[y * WIDTH + x] for y in range(1, 18) for x in range(1, WIDTH - 1)}


def test_same_arguments_give_the_same_room():
    assert make_room("movement", 0.6, 7).encode() == make_room("movement", 0.6, 7).encode()
    rooms = {make_room("movement", 0.6, seed).encode() for seed in range(20)}
    assert len(rooms) > 15


def test_room_does_not_depend_on_process_hash_seed():
    # random.Random(str) hashes with SHA-512, not Python's per-process salted hash().
    import subprocess
    import sys

    code = "from noita_rl.generator import make_room; print(make_room('movement', 0.7, 3).encode())"
    outputs = {subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True,
                              env={**__import__("os").environ, "PYTHONHASHSEED": str(salt)}).stdout
               for salt in (1, 2)}
    assert outputs == {make_room("movement", 0.7, 3).encode() + "\n"}


def test_generated_rooms_are_playable_in_the_mod_model():
    lupa = pytest.importorskip("lupa")
    lua = lupa.LuaRuntime()
    lua.execute((ROOT / "mod/files/editor/model.lua").read_text(encoding="utf-8"))
    model = lua.globals().EditorModel
    for difficulty, seed in GRID:
        room = make_room("movement", difficulty, seed)
        assert model.valid_name(room.name), room.name
        decoded = model.decode(room.encode())
        assert decoded is not None, room.name
        assert model.problem(decoded) is None, (room.name, model.problem(decoded))


def test_generated_rooms_are_never_benchmark_rooms():
    held_out = {generator._layout(b.room) for b in benchmark.suite("movement_v1")}
    assert not any(generator._layout(make_room("movement", d, s)) in held_out for d, s in GRID)


def test_difficulty_unlocks_obstacles():
    for difficulty, seed in GRID:
        found = interior(make_room("movement", difficulty, seed))
        if difficulty < 0.1:
            assert found == {1}, (difficulty, seed)  # empty: just walk to the goal
        if difficulty < 0.2:
            assert ROCK not in found
        if difficulty < 0.4:
            assert LAVA not in found
    hard = [interior(make_room("movement", 1.0, s)) for s in range(30)]
    assert any(LAVA in f for f in hard) and any(STEEL in f for f in hard)


def test_goal_is_on_either_side_at_every_difficulty():
    for difficulty in (0.0, 0.5, 1.0):
        rooms = [make_room("movement", difficulty, s) for s in range(40)]
        left = sum(r.goal[0] < r.spawn[0] for r in rooms)
        assert 8 <= left <= 32, difficulty


def test_make_room_rejects_bad_arguments():
    with pytest.raises(ValueError):
        make_room("flying", 0.5, 0)
    with pytest.raises(ValueError):
        make_room("movement", 1.5, 0)
    with pytest.raises(ValueError):
        make_room("movement", 0.5, -1)


def test_room_command_prints_rooms(capsys):
    args = build_parser().parse_args(["room", "movement", "0.5", "--count", "2", "--blueprint"])
    assert args.func(args) == 0
    out = capsys.readouterr().out
    assert "gmv_d050_s0" in out and "gmv_d050_s1" in out and "NRE2:" in out


def test_room_names_give_back_their_arguments():
    from noita_rl.generator import parse_room_name

    assert parse_room_name(make_room("movement", 0.6, 14).name) == ("movement", 0.6, 14)
    with pytest.raises(ValueError):
        parse_room_name("flat")
