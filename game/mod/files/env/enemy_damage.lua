function damage_received(damage, message, responsible, fatal, projectile)
    if damage <= 0 or not projectile or projectile <= 0 then return end
    if responsible ~= tonumber(GlobalsGetValue("noita_rl.damage_player", "-1")) then return end
    local total = tonumber(GlobalsGetValue("noita_rl.projectile_damage", "0"))
    GlobalsSetValue("noita_rl.projectile_damage", tostring(total + damage))
    local window = tonumber(GlobalsGetValue("noita_rl.counterattack_window", "0"))
    if window <= 0 or GetUpdatedEntityID() ~= tonumber(GlobalsGetValue("noita_rl.recent_attacker", "-1")) then return end
    local age = GameGetFrameNum() - tonumber(GlobalsGetValue("noita_rl.attacker_frame", "-1"))
    if age < 0 or age > window then return end
    local counter = tonumber(GlobalsGetValue("noita_rl.counterattack_damage", "0"))
    GlobalsSetValue("noita_rl.counterattack_damage", tostring(counter + damage))
end
