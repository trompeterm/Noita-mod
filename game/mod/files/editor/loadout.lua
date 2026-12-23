dofile_once("data/scripts/gun/procedural/gun_action_utils.lua")

local function noita_rl_clear_inventory(player_entity, inventory)
	local inventory_items = EntityGetAllChildren(inventory)
	if inventory_items == nil then
		return
	end
	for _, item_entity in ipairs(inventory_items) do
		GameKillInventoryItem(player_entity, item_entity)
	end
end

local function noita_rl_find_quick_inventory(player_entity)
	local children = EntityGetAllChildren(player_entity)
	if children == nil then
		return nil
	end
	for _, child in ipairs(children) do
		if EntityGetName(child) == "inventory_quick" then
			return child
		end
	end
	return nil
end

local function noita_rl_strip_wand_generation(wand_entity)
	local comps = EntityGetComponent(wand_entity, "LuaComponent")
	if comps == nil then
		return
	end
	for _, comp in ipairs(comps) do
		local src = ComponentGetValue2(comp, "script_source_file") or ""
		if string.find(src, "gun/procedural", 1, true) ~= nil then
			EntityRemoveComponent(wand_entity, comp)
		end
	end
end

local function noita_rl_clear_wand_spells(wand_entity)
	local children = EntityGetAllChildren(wand_entity)
	if children == nil then
		return
	end
	for _, child in ipairs(children) do
		if EntityGetFirstComponentIncludingDisabled(child, "ItemActionComponent") ~= nil then
			EntityKill(child)
		end
	end
	local comps = EntityGetComponent(wand_entity, "ItemActionComponent")
	if comps == nil then
		return
	end
	for _, comp in ipairs(comps) do
		EntityRemoveComponent(wand_entity, comp)
	end
end

local function noita_rl_add_spells_to_wand(wand_entity, spells)
	if spells == nil or #spells == 0 then
		return
	end
	noita_rl_clear_wand_spells(wand_entity)
	for _, action_id in ipairs(spells) do
		AddGunAction(wand_entity, action_id)
	end
end

function noita_rl_apply_loadout(player_entity, scenario)
	if scenario == nil then
		return
	end

	local wallet = 0
	edit_component(player_entity, "WalletComponent", function(comp, vars)
		vars.money = scenario.player.gold
		wallet = vars.money
	end)

	edit_component(player_entity, "DamageModelComponent", function(comp, vars)
		vars.max_hp = scenario.player.hp
		vars.hp = scenario.player.hp
	end)

	local inventory = noita_rl_find_quick_inventory(player_entity)
	if inventory == nil then
		return
	end
	noita_rl_clear_inventory(player_entity, inventory)

	for _, item in ipairs(scenario.player.inventory) do
		local ent = EntityLoad(item.entity, 0, 0)
		if ent ~= nil then
			noita_rl_strip_wand_generation(ent)
			noita_rl_add_spells_to_wand(ent, item.spells)
			GamePickUpInventoryItem(player_entity, ent, false)
			noita_rl_add_spells_to_wand(ent, item.spells)
		end
	end
end
