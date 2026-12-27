dofile_once("data/scripts/gun/procedural/gun_action_utils.lua")

local function noita_rl_clear_inventory(player_entity, inventory)
	local inventory_items = EntityGetAllChildren(inventory)
	if inventory_items == nil then
		return
	end
	for _, item_entity in ipairs(inventory_items) do
		GameKillInventoryItem(player_entity, item_entity)
		EntityRemoveFromParent(item_entity)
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

local function noita_rl_add_spells_to_wand(wand_entity, spells)
	if spells == nil or #spells == 0 then
		return
	end
	if ModSettingGet("noita_rl.fixed_wand_spells") == true then
		for _, card in ipairs(EntityGetAllChildren(wand_entity) or {}) do
			if EntityGetFirstComponentIncludingDisabled(card, "ItemActionComponent") then
				EntityRemoveFromParent(card)
				EntityKill(card)
			end
		end
	end
	for _, action_id in ipairs(spells) do
		AddGunAction(wand_entity, action_id)
	end
end

local function noita_rl_set_wand(wand_entity, stats)
	for _, comp in ipairs(EntityGetComponentIncludingDisabled(wand_entity, "LuaComponent") or {}) do
		local script = ComponentGetValue2(comp, "script_source_file") or ""
		if string.find(script, "gun/procedural/", 1, true) then EntityRemoveComponent(wand_entity, comp) end
	end
	for _, card in ipairs(EntityGetAllChildren(wand_entity) or {}) do EntityKill(card) end
	local ability = EntityGetFirstComponentIncludingDisabled(wand_entity, "AbilityComponent")
	if ability == nil then return end
	if stats.mana then
		ComponentSetValue2(ability, "mana_max", stats.mana)
		ComponentSetValue2(ability, "mana", stats.mana)
	end
	if stats.charge then ComponentSetValue2(ability, "mana_charge_speed", stats.charge) end
	local gun = {capacity = "deck_capacity", reload = "reload_time", per_round = "actions_per_round"}
	for key, field in pairs(gun) do
		if stats[key] then ComponentObjectSetValue2(ability, "gun_config", field, stats[key]) end
	end
	if stats.shuffle then ComponentObjectSetValue2(ability, "gun_config", "shuffle_deck_when_empty", stats.shuffle ~= 0) end
	if stats.delay then ComponentObjectSetValue2(ability, "gunaction_config", "fire_rate_wait", stats.delay) end
	if stats.spread then ComponentObjectSetValue2(ability, "gunaction_config", "spread_degrees", stats.spread) end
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
			if item.material then
				AddMaterialInventoryMaterial(ent, item.material, 1000)
			end
			if item.stats then noita_rl_set_wand(ent, item.stats) end
			noita_rl_add_spells_to_wand(ent, item.spells)
			GamePickUpInventoryItem(player_entity, ent, false)
		end
	end
end
