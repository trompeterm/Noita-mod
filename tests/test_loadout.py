from pathlib import Path

from lupa import LuaRuntime


def test_loadout_applies_exact_wand_chassis_before_spells():
    lua = LuaRuntime(unpack_returned_tuples=True)
    lua.execute(
        """
        dofile_once = function() end
        calls = {}
        function record(kind, ...)
            table.insert(calls, {kind=kind, values={...}})
        end
        function edit_component(entity, kind, fn)
            local vars = {money=0, hp=0, max_hp=0}
            fn(99, vars)
        end
        function EntityGetAllChildren(entity)
            if entity == 1 then return {10} end
            if entity == 20 then return {21, 22} end
            return nil
        end
        function EntityGetName(entity) return entity == 10 and "inventory_quick" or "" end
        function EntityLoad(path) record("load", path); return 20 end
        function EntityGetFirstComponentIncludingDisabled(entity, kind)
            if entity == 20 and kind == "AbilityComponent" then return 30 end
            if entity == 21 and kind == "ItemActionComponent" then return 31 end
            return nil
        end
        function EntityKill(...) record("entity_kill", ...) end
        function ComponentSetValue2(...) record("set", ...) end
        function ComponentObjectSetValue2(...) record("object", ...) end
        function AddGunAction(...) record("spell", ...) end
        function GamePickUpInventoryItem(...) record("pickup", ...) end
        function GameKillInventoryItem(...) record("kill", ...) end
        """
    )
    path = Path(__file__).resolve().parents[1] / "mod" / "files" / "scripts" / "loadout.lua"
    lua.execute(path.read_text(encoding="utf-8"))
    lua.execute(
        """
        scenario = {player={gold=0, hp=4, inventory={{
            entity="wand.xml", spells={"DAMAGE", "LIGHT_BULLET"},
            wand={shuffle=false, spells_per_cast=2, cast_delay=0.1, recharge_time=0.4,
                  mana_max=250, mana_charge=80, capacity=7, spread=-2, speed_multiplier=1.2}
        }}}}
        noita_rl_apply_loadout(1, scenario)
        """
    )
    calls = lua.globals().calls
    object_calls = [calls[index] for index in range(1, len(calls) + 1) if calls[index]["kind"] == "object"]
    fields = {(call["values"][2], call["values"][3]): call["values"][4] for call in object_calls}
    assert fields[("gun_config", "actions_per_round")] == 2
    assert fields[("gun_config", "deck_capacity")] == 7
    assert fields[("gunaction_config", "fire_rate_wait")] == 6
    assert fields[("gunaction_config", "speed_multiplier")] == 1.2
    spell_calls = [calls[index] for index in range(1, len(calls) + 1) if calls[index]["kind"] == "spell"]
    assert [call["values"][2] for call in spell_calls] == ["DAMAGE", "LIGHT_BULLET"]
    killed = [calls[index]["values"][1] for index in range(1, len(calls) + 1)
              if calls[index]["kind"] == "entity_kill"]
    assert killed == [21]
