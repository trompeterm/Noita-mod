function damage_received(damage, message, responsible)
    if damage <= 0 or responsible ~= GetUpdatedEntityID() or not string.find(message, "explosion", 1, true) then return end
    GlobalsSetValue("noita_rl_own_blast", tostring(tonumber(GlobalsGetValue("noita_rl_own_blast", "0")) + damage))
end
