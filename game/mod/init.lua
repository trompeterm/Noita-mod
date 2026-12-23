dofile_once("data/scripts/lib/utilities.lua")

ModSettingSet("noita_rl.debug_stage", "init")
ModSettingSet("noita_rl.debug_trace", "init")

dofile_once("mods/noita_rl/files/editor/editor.lua")

function OnMagicNumbersAndWorldSeedInitialized()
	local seed = ModSettingGet("noita_rl.world_seed")
	if seed then SetWorldSeed(seed) end
	AutosaveDisable()
end

function OnWorldPreUpdate()
	noita_editor_pre_update()
end

function OnPlayerSpawned(player_entity)
	noita_editor_spawn(player_entity)
end

function OnWorldPostUpdate()
	noita_editor_update()
end
