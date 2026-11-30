from pathlib import Path

from lupa import LuaRuntime


def test_room_converts_display_hp_to_noita_internal_hp():
    lua = LuaRuntime(unpack_returned_tuples=True)
    lua.execute(
        """
        hp_values = {}
        function EntityLoad(path, x, y) return 42 end
        function EntityGetFirstComponentIncludingDisabled(entity, kind) return 7 end
        function ComponentSetValue2(component, field, value) hp_values[field] = value end
        function EntityAddTag(entity, tag) end
        function LoadPixelScene(...) end
        function EntitySetTransform(...) end
        """
    )
    path = Path(__file__).resolve().parents[1] / "mod" / "files" / "scripts" / "room.lua"
    lua.execute(path.read_text(encoding="utf-8"))
    lua.execute(
        """
        noita_rl_room_spawn_entities({
            origin={x=0,y=0},
            entities={{entity="enemy.xml", x=10, y=20, display_hp=125, tags={"enemy"}}}
        })
        """
    )
    assert lua.globals().hp_values["hp"] == 5
    assert lua.globals().hp_values["max_hp"] == 5
    assert lua.globals().hp_values["max_hp_old"] == 5
