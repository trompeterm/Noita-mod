local LINGERING = {["$damage_fire"] = true, ["$damage_radioactive"] = true, ["$damage_poison"] = true}
local MARK_FRAMES = 600

function damage_received(_, message, responsible)
    local entity, now = GetUpdatedEntityID(), GameGetFrameNum()
    local mark = "noita_rl_mark_" .. entity
    local own = EntityHasTag(responsible, "player_unit")
    if own then
        GlobalsSetValue(mark, tostring(now))
    elseif LINGERING[message] then
        own = now - tonumber(GlobalsGetValue(mark, "-" .. MARK_FRAMES)) < MARK_FRAMES
    end
    if own then GlobalsSetValue("noita_rl_hit_" .. entity, "1") end
end
