import json
from copy import deepcopy
from pathlib import Path

from noita_rl.compiler.compile import compile_scenario, render_manifest_lua


def test_compile_scenario_is_deterministic(tmp_path: Path):
    root = Path(__file__).resolve().parents[1]
    scenario = root / "examples" / "scenarios" / "movement_basics.json"
    first = compile_scenario(scenario, tmp_path / "a")
    second = compile_scenario(scenario, tmp_path / "b")
    assert (first / "materials.png").read_bytes() == (second / "materials.png").read_bytes()
    assert (first / "manifest.lua").read_text(encoding="utf-8") == (
        second / "manifest.lua"
    ).read_text(encoding="utf-8")
    manifest_scenario = json.loads((first / "scenario.json").read_text(encoding="utf-8"))
    assert manifest_scenario["id"] == "movement_basics"


def test_manifest_includes_exact_selected_wand_stats():
    root = Path(__file__).resolve().parents[1]
    document = deepcopy(json.loads(
        (root / "examples" / "scenarios" / "combat_arena.json").read_text(encoding="utf-8")
    ))
    selected_wand = {
        "shuffle": False,
        "spells_per_cast": 2,
        "cast_delay": 0.12,
        "recharge_time": 0.31,
        "mana_max": 240,
        "mana_charge": 95,
        "capacity": 6,
        "spread": -2,
        "speed_multiplier": 1.1,
    }
    document["player"]["inventory"] = [{
        "entity": "data/entities/items/wand_level_02.xml",
        "spells": ["MANA_REDUCE", "SPITTER"],
        "wand": selected_wand,
    }]
    manifest = render_manifest_lua(document, {"000000": "air"})
    assert "wand = {" in manifest
    assert "mana_max = 240" in manifest
    assert "spells_per_cast = 2" in manifest
    assert 'spells = {"MANA_REDUCE", "SPITTER"}' in manifest
