-- On the player in world mode (a LuaComponent added by world.lua, W.spawn): remember what hurt
-- the player last, so a death can be explained. World mode keeps the player from really dying
-- (wait_for_kill_flag_on_death), so Noita's own "killed_by" stat is never set.
-- The text is "<damage message> by <entity file name>", e.g. "$damage_fire by fire_blob".
function damage_received(damage, message, entity_thats_responsible, is_fatal, projectile_thats_responsible)
    if damage <= 0 then return end -- healing
    local source = ""
    if entity_thats_responsible and entity_thats_responsible ~= 0 then
        source = EntityGetFilename(entity_thats_responsible) or ""
        source = source:match("([^/]+)%.xml$") or source
    end
    local text = tostring(message or "") .. (source ~= "" and (" by " .. source) or "")
    GlobalsSetValue("noita_rl.last_damage", (text:gsub("[\r\n=]", " ")))
end
