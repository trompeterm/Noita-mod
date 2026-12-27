function damage_received(damage, message, responsible)
    if damage <= 0 or not responsible or responsible <= 0 or responsible == GetUpdatedEntityID() then return end
    GlobalsSetValue("noita_rl.recent_attacker", tostring(responsible))
    GlobalsSetValue("noita_rl.attacker_frame", tostring(GameGetFrameNum()))
end
