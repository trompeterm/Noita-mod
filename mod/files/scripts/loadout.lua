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

local function noita_rl_hash_string(value)
	local hash = 0
	for i = 1, #value do
		hash = (hash * 131 + string.byte(value, i)) % 4294967296
	end
	return hash
end

local function noita_rl_add_spells_to_wand(wand_entity, spells)
	if spells == nil or #spells == 0 then
		return
	end
	for _, action_id in ipairs(spells) do
		AddGunAction(wand_entity, action_id)
	end
end

local function noita_rl_clear_wand_spells(wand_entity)
	local children = EntityGetAllChildren(wand_entity) or {}
	for _, child in ipairs(children) do
		if EntityGetFirstComponentIncludingDisabled(child, "ItemActionComponent") ~= nil then
			EntityKill(child)
		end
	end
end

local function noita_rl_apply_wand_stats(wand_entity, stats)
	if stats == nil then return end
	local ability = EntityGetFirstComponentIncludingDisabled(wand_entity, "AbilityComponent")
	if ability == nil then return end
	ComponentSetValue2(ability, "mana_max", stats.mana_max)
	ComponentSetValue2(ability, "mana", stats.mana_max)
	ComponentSetValue2(ability, "mana_charge_speed", stats.mana_charge)
	ComponentObjectSetValue2(ability, "gun_config", "shuffle_deck_when_empty", stats.shuffle)
	ComponentObjectSetValue2(ability, "gun_config", "actions_per_round", stats.spells_per_cast)
	ComponentObjectSetValue2(ability, "gun_config", "reload_time", math.floor(stats.recharge_time * 60 + 0.5))
	ComponentObjectSetValue2(ability, "gun_config", "deck_capacity", stats.capacity)
	ComponentObjectSetValue2(ability, "gunaction_config", "fire_rate_wait", math.floor(stats.cast_delay * 60 + 0.5))
	ComponentObjectSetValue2(ability, "gunaction_config", "spread_degrees", stats.spread)
	ComponentObjectSetValue2(ability, "gunaction_config", "speed_multiplier", stats.speed_multiplier)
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
			noita_rl_clear_wand_spells(ent)
			noita_rl_apply_wand_stats(ent, item.wand)
			noita_rl_add_spells_to_wand(ent, item.spells)
			GamePickUpInventoryItem(player_entity, ent, false)
		end
	end
end

function noita_rl_collect_inventory_slots(player_entity)
	local slots = {}
	for i = 1, 10 do
		slots[i] = { occupied = 0, item_kind = 0, filename_hash = 0, wand_capacity = 0, spell_count = 0, spell0_id = 0 }
	end

	local inventory = noita_rl_find_quick_inventory(player_entity)
	if inventory == nil then
		return slots
	end
	local items = EntityGetAllChildren(inventory)
	if items == nil then
		return slots
	end

	for index, item in ipairs(items) do
		if index > 10 then
			break
		end
		local filename = EntityGetFilename(item) or ""
		local kind = 0
		if EntityHasTag(item, "wand") then
			kind = 1
		elseif EntityHasTag(item, "item_pickup") then
			kind = 2
		end
		local spell_count = 0
		local spell0_id = 0
		local capacity = 0
		local ability = EntityGetFirstComponentIncludingDisabled(item, "AbilityComponent")
		if ability ~= nil then
			capacity = ComponentObjectGetValue2(ability, "gun_config", "deck_capacity") or 0
			local children = EntityGetAllChildren(item) or {}
			for _, child in ipairs(children) do
				local action = EntityGetFirstComponentIncludingDisabled(child, "ItemActionComponent")
				if action ~= nil then
					spell_count = spell_count + 1
					if spell_count == 1 then
						spell0_id = noita_rl_hash_string(ComponentGetValue2(action, "action_id") or "")
					end
				end
			end
		end
		slots[index] = {
			occupied = 1,
			item_kind = kind,
			filename_hash = noita_rl_hash_string(filename),
			wand_capacity = capacity,
			spell_count = spell_count,
			spell0_id = spell0_id,
		}
	end
	return slots
end
