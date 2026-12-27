function shot(projectile)
    if not EntityGetFirstComponentIncludingDisabled(projectile, "ProjectileComponent") then return end
    local player = GetUpdatedEntityID()
    local inventory = EntityGetFirstComponentIncludingDisabled(player, "Inventory2Component")
    local item = inventory and ComponentGetValue2(inventory, "mActiveItem")
    if not item or item == 0 then return end
    local ability = EntityGetFirstComponentIncludingDisabled(item, "AbilityComponent")
    if ability and ComponentGetValue2(ability, "use_gun_script") then
        GlobalsSetValue("noita_rl.wand_shot_frame", tostring(GameGetFrameNum()))
    end
end
