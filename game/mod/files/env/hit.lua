function damage_received(_, _, responsible)
    if EntityHasTag(responsible, "player_unit") then
        GlobalsSetValue("noita_rl_hit_" .. GetUpdatedEntityID(), "1")
    end
end
