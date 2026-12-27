local function survey_navigation(player, x, y)
    local frame = GameGetFrameNum()
    if frame % 16 ~= 0 then return end
    local file = io.open("campaign_survey.txt", "w")
    if not file then return end
    local size, radius = 12, 8
    local gx, gy = math.floor(x / size + 0.5), math.floor((y - 4) / size + 0.5)
    file:write(frame, " ", gx, " ", gy, "\n")
    for dy = -radius, radius do
        for dx = -radius, radius do
            local px, py = (gx + dx) * size, (gy + dy) * size
            local mask = 0
            if dx < radius
                and not RaytraceSurfaces(px, py - 4, px + size, py - 4)
                and not RaytraceSurfaces(px, py + 5, px + size, py + 5) then
                mask = mask + 1
            end
            if dy < radius
                and not RaytraceSurfaces(px - 4, py, px - 4, py + size)
                and not RaytraceSurfaces(px + 4, py, px + 4, py + size) then
                mask = mask + 2
            end
            file:write(mask)
        end
        file:write("\n")
    end
    if y > 500 then
        for _, entity in ipairs(EntityGetInRadius(x, y, 190) or {}) do
            local path = EntityGetFilename(entity) or ""
            if string.find(path, "teleport", 1, true) or string.find(path, "portal", 1, true) then
                local ex, ey = EntityGetTransform(entity)
                file:write(ex, " ", ey, " ", path, "\n")
            end
        end
    end
    file:close()
end

