"""Room augmentation (mod/files/editor/augment.lua) and its Python bridge."""
import json
from pathlib import Path

import pytest

from noita_rl.augment import AugmentError, RoomAugmenter
from noita_rl.cli import main
from noita_rl.compiler.compile import compile_scenario, rasterize_room
from noita_rl.schema import validate_document

ROOT = Path(__file__).resolve().parents[1]
SCENARIOS = ROOT / "examples/scenarios"
LESSONS = ["lesson_01", "lesson_02"]
NO_RANDOMNESS = {"mirror": 0, "spawn_jitter": 0, "goal_jitter": 0, "object_jitter": 0,
                 "material_swap": 0, "enemy_swap": 0, "platforms": 0}


@pytest.fixture(scope="module")
def aug():
    return RoomAugmenter()


@pytest.fixture(scope="module")
def M(aug):
    return aug._model


def load(name):
    return json.loads((SCENARIOS / f"{name}.json").read_text(encoding="utf-8"))


def room_signature(scenario):
    """Everything about a room an episode depends on, independent of tile-rect merging."""
    return (rasterize_room(scenario["room"]).tobytes(), json.dumps(scenario["room"]["spawns"], sort_keys=True),
            json.dumps(scenario["termination"], sort_keys=True))


@pytest.mark.parametrize("name", LESSONS)
def test_editor_scenarios_convert_back_to_the_same_room(aug, M, name):
    scenario = load(name)
    regenerated = json.loads(M.json(M.to_scenario(aug.blueprint(scenario))))
    assert room_signature(regenerated) == room_signature(scenario)


def test_non_grid_rooms_are_rejected_with_a_reason(aug):
    with pytest.raises(AugmentError, match="256 x 160"):
        aug.blueprint(load("movement_basics"))
    scenario = load("lesson_01")
    scenario["room"]["tiles"][1]["rect"][0] += 3
    with pytest.raises(AugmentError, match="aligned"):
        aug.blueprint(scenario)
    scenario = load("lesson_01")
    scenario["room"]["spawns"]["entities"][0]["entity"] = "data/entities/animals/boss_centipede.xml"
    with pytest.raises(AugmentError, match="unsupported entity"):
        aug.blueprint(scenario)


@pytest.mark.parametrize("name", LESSONS)
def test_strength_zero_and_disabled_options_leave_the_room_unchanged(aug, name):
    scenario = load(name)
    for variant, info in (aug.augment(scenario, 5, strength=0), aug.augment(scenario, 5, **NO_RANDOMNESS)):
        assert room_signature(variant) == room_signature(scenario)
        assert not info["mirrored"] and info["platforms"] == 0


def test_same_seed_same_variant_different_seeds_differ(aug):
    scenario = load("lesson_01")
    assert aug.augment(scenario, 123) == aug.augment(scenario, 123)
    signatures = {room_signature(aug.augment(scenario, seed)[0]) for seed in aug.seeds(9, 20, "all")}
    assert len(signatures) >= 15


def test_mirror_flips_spawn_goal_and_objects_and_twice_is_identity(M, aug):
    room = aug.blueprint(load("lesson_01"))
    once = M.mirror(room)
    sx, sy = M.cell_xy(room.spawn)
    mx, my = M.cell_xy(once.spawn)
    assert (mx, my) == (M.width - 1 - sx, sy)
    assert (once.goal.x0, once.goal.x1) == (M.width - 1 - room.goal.x1, M.width - 1 - room.goal.x0)
    assert len(list(once.objects.keys())) == len(list(room.objects.keys()))
    assert M.encode(M.mirror(once)) == M.encode(room)


def test_augment_never_modifies_its_input(M, aug):
    room = aug.blueprint(load("lesson_02"))
    before = M.encode(room)
    for seed in range(1, 30):
        M.augment(room, seed)
    assert M.encode(room) == before


@pytest.mark.parametrize("name", LESSONS)
def test_every_variant_stays_a_valid_solvable_lesson(aug, M, name, tmp_path):
    scenario = load(name)
    fallbacks = 0
    for seed in aug.seeds(1, 60, "all"):
        variant, info = aug.augment(scenario, seed)
        fallbacks += info["fallback"]
        assert validate_document("scenario", variant) == []
        room = aug.blueprint(variant)
        assert M.problem(room) is None
        covered = M.reachable(room)
        g = room.goal
        assert any(covered[y * M.width + x + 1] for y in range(g.y0, g.y1 + 1) for x in range(g.x0, g.x1 + 1))
        # Rewards, loadout, world seed and time limit come from the original lesson.
        for key in ("rewards", "player", "seed", "id"):
            assert variant[key] == scenario[key]
        assert variant["termination"]["max_steps"] == scenario["termination"]["max_steps"]
    assert fallbacks <= 3
    assert compile_scenario(SCENARIOS / f"{name}.json", tmp_path).exists()


def test_variants_keep_enemies_away_from_the_spawn(aug, M):
    lua = aug._lua
    room = lua.eval('''(function()
        local M = EditorModel
        local room = M.new()
        local function cell(x, y) return y * M.width + x + 1 end
        M.paint(room, cell(20, 16), "entity", 2)
        M.paint(room, cell(24, 16), "entity", 1)
        room.objective = 2
        return room
    end)()''')
    for seed in range(1, 80):
        variant, info = M.augment(room, seed)
        assert M.problem(variant) is None
        for index in variant.objects.keys():
            ix, iy = M.cell_xy(index)
            sx, sy = M.cell_xy(variant.spawn)
            assert max(abs(ix - sx), abs(iy - sy)) >= 3


def test_reachability_respects_walls(aug, M):
    lua = aug._lua
    sealed = lua.eval('''(function()
        local M = EditorModel
        local room = M.new()
        for y = 1, 17 do M.paint(room, y * M.width + 16 + 1, "material", 4) end -- steel wall at x = 16
        return room
    end)()''')
    covered = M.reachable(sealed)
    assert covered[sealed.spawn]
    assert not covered[16 * M.width + 20 + 1]  # right of the wall
    # The goal was never reachable, so variants are not required to reach it, only to stay valid.
    variant, _ = M.augment(sealed, 3)
    assert M.problem(variant) is None


def test_variants_never_drop_the_player_into_lava(aug, M):
    lua = aug._lua
    room = lua.eval('''(function()
        local M = EditorModel
        local room = M.new()
        for x = 1, 12 do if x ~= 3 then M.paint(room, 17 * M.width + x + 1, "material", 6) end end
        return room
    end)()''')
    for seed in range(1, 80):
        variant, _ = M.augment(room, seed)
        i = variant.spawn
        while variant.tiles[i + M.width] in (1, 5):  # fall through air and water
            i += M.width
        assert variant.tiles[i + M.width] != 6, seed


def test_seed_splits_are_disjoint_and_cover_a_tenth(aug):
    train = set(aug.seeds(4, 500, "train"))
    held_out = set(aug.seeds(4, 50, "eval"))
    assert len(train) == 500 and len(held_out) == 50
    assert not train & held_out
    assert all(aug.is_holdout_seed(seed) for seed in held_out)
    assert sum(aug.is_holdout_seed(seed) for seed in aug.seeds(4, 1000, "all")) in range(70, 131)


def test_rng_is_exact_and_matches_known_values(M):
    # Pinned values: a change here would change every variant, in-game and in Python.
    rng = M.rng(42)
    assert [rng.int(0, 1000) for _ in range(5)] == [573, 287, 380, 635, 139]
    assert M.variant_seed(1, 0) == 48272


def test_augment_cli_writes_contact_sheet_and_variants(tmp_path, capsys):
    sheet = tmp_path / "sheet.png"
    out = tmp_path / "variants"
    code = main(["augment", str(SCENARIOS / "lesson_01.json"), "--count", "6", "--sheet", str(sheet),
                 "--out-dir", str(out), "--strength", "0.5"])
    assert code == 0
    assert sheet.exists()
    files = sorted(out.glob("*.json"))
    assert len(files) == 6
    for path in files:
        assert validate_document("scenario", json.loads(path.read_text(encoding="utf-8"))) == []
    assert "variant" in capsys.readouterr().out


def test_augment_cli_explains_non_grid_rooms(tmp_path, capsys):
    code = main(["augment", str(SCENARIOS / "movement_basics.json"), "--sheet", str(tmp_path / "s.png")])
    assert code == 1
    assert "256 x 160" in capsys.readouterr().out


def test_material_swap_is_only_reported_when_tiles_change(aug):
    # lesson_01 is steel walls only, and steel is never swapped.
    scenario = load("lesson_01")
    for seed in aug.seeds(2, 30, "all"):
        variant, info = aug.augment(scenario, seed, **{**NO_RANDOMNESS, "material_swap": 1})
        assert not info["materials_swapped"]
        assert room_signature(variant) == room_signature(scenario)

