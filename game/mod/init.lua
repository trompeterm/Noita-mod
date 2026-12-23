dofile_once("data/scripts/lib/utilities.lua")

local world = ModSettingGet("noita_rl.world") or "skills"
if world == "skills" then
	local NOITA_RL_EMPTY_BIOME_COLOR = "ff0d2b4f"
	ModMagicNumbersFileAdd("mods/noita_rl/files/editor/magic_numbers.xml")
	local biomes = ModTextFileGetContent("data/biome/_biomes_all.xml")
	biomes = string.gsub(biomes, "</BiomesToLoad>",
		'<Biome biome_filename="mods/noita_rl/files/editor/empty.xml" height_index="0" color="'
		.. NOITA_RL_EMPTY_BIOME_COLOR .. '"></Biome>\n</BiomesToLoad>')
	ModTextFileSetContent("data/biome/_biomes_all.xml", biomes)
	local NO_PIXEL_SCENES = "<PixelScenes>\n<PixelSceneFiles></PixelSceneFiles>\n"
		.. "<BackgroundImages></BackgroundImages>\n<mBufferedPixelScenes></mBufferedPixelScenes>\n</PixelScenes>\n"
	ModTextFileSetContent("data/biome/_pixel_scenes.xml", NO_PIXEL_SCENES)
	ModTextFileSetContent("data/biome/_pixel_scenes_newgame_plus.xml", NO_PIXEL_SCENES)
end

if ModSettingGet("noita_rl.map_view") then
	local shader = "data/shaders/post_final.frag"
	local output, found = string.gsub(ModTextFileGetContent(shader), "gl_FragColor%.rgb  = color;",
		"float solid = sqrt(color_fg_orig.a); gl_FragColor.rgb = solid == 0.0 ? vec3(0.1, 0.1, 0.15)"
		.. " : mix(vec3(0.1, 0.1, 0.15), min(color_fg_orig.rgb / solid, vec3(1.0)), solid);")
	assert(found == 1, "post_final.frag has another ending")
	ModTextFileSetContent(shader, output)
end

ModSettingSet("noita_rl.debug_stage", "init")
ModSettingSet("noita_rl.debug_trace", "init")

dofile_once("mods/noita_rl/files/editor/editor.lua")

function OnMagicNumbersAndWorldSeedInitialized()
	local skills = (ModSettingGet("noita_rl.world") or "skills") == "skills"
	local seed = skills and 1337 or ModSettingGet("noita_rl.world_seed")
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
