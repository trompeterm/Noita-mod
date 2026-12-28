
NoitaLevel = {}
local L = NoitaLevel

L.OBJECTIVES = {"reach_goal", "kill_all", "collect_gold", "survive"}
L.STRIP = "mods/noita_rl/files/level/strip_"
L.STRIP_KEY = "ffc0ffee"
L.STRIP_CELLS = {64, 32, 16, 8, 4, 2, 1}
L.CLEAR = "mods/noita_rl/files/editor/terrain/clear.png"
L.CLEAR_W, L.CLEAR_H, L.MARGIN = 320, 224, 32
L.FLASK = "data/entities/items/pickup/potion_empty.xml"
L.DEFAULT_LOADOUT = {{entity = "data/entities/items/wand_level_01.xml", spells = {"LIGHT_BULLET"}}}
L.MAX_CELLS = 512 * 512

local function objective_index(id)
    for i, name in ipairs(L.OBJECTIVES) do
        if name == id then return i end
    end
end

local function split(text, sep)
    local out = {}
    for piece in string.gmatch(text, "[^" .. sep .. "]+") do table.insert(out, piece) end
    return out
end

function L.from_room(room, model)
    local M = model or EditorModel
    local cols, rows = room.width or M.width, room.height or M.height
    local level = {legacy = true, room = room, name = room.name, cols = cols, rows = rows,
        cell = M.cell, palette = M.materials, tiles = room.tiles, objective = room.objective,
        require = {}, frames = M.max_steps(room), hp = 4, wands = L.DEFAULT_LOADOUT, entities = {}}
    level.width, level.height = level.cols * level.cell, level.rows * level.cell
    level.spawn_x, level.spawn_y = M.position(room, room.spawn)
    if room.goal then
        local r = M.goal_rect(room)
        level.goal = {x0 = r[1], y0 = r[2], x1 = r[3], y1 = r[4]}
    end

    for index, kind in pairs(room.objects) do
        local info = M.entities[kind]
        local x, y = M.position(room, index)
        table.insert(level.entities, {path = info.path, x = x, y = y,
            role = info.enemy and "enemy" or (info.gold and "gold" or "prop"), gold = info.gold})
    end
    return level
end

local function decode_tiles(text, count, palette_size)
    local tiles = {}
    for _, token in ipairs(split(text, ",")) do
        local n, index = string.match(token, "^(%d+):(%d+)$")
        if not n then n, index = "1", string.match(token, "^(%d+)$") end
        n, index = tonumber(n), tonumber(index)
        if not n or not index or index < 1 or index > palette_size or #tiles + n > count then return nil end
        for _ = 1, n do tiles[#tiles + 1] = index end
    end
    if #tiles ~= count then return nil end
    return tiles
end

function L.decode(text)
    if type(text) ~= "string" or string.sub(text, 1, 5) ~= "NRL1;" then return nil, "not an NRL1 level" end
    local level = {legacy = false, require = {}, entities = {}, hp = 4, wands = {}, name = "level"}
    local tiles_text
    for _, record in ipairs(split(string.sub(text, 6), ";")) do
        local fields = split(record, " ")
        local key = fields[1]
        if key == "name" then
            level.name = fields[2]
        elseif key == "size" then
            level.cols, level.rows, level.cell = tonumber(fields[2]), tonumber(fields[3]), tonumber(fields[4])
        elseif key == "mat" then
            level.palette = {}
            for i = 2, #fields do table.insert(level.palette, fields[i]) end
        elseif key == "tiles" then
            tiles_text = fields[2] or ""
        elseif key == "spawn" then
            level.spawn_x, level.spawn_y = tonumber(fields[2]), tonumber(fields[3])
        elseif key == "goal" then
            local x0, y0, x1, y1 = tonumber(fields[2]), tonumber(fields[3]), tonumber(fields[4]), tonumber(fields[5])
            if not (x0 and y0 and x1 and y1) or x1 < x0 or y1 < y0 then return nil, "bad goal" end
            level.goal = {x0 = x0, y0 = y0, x1 = x1, y1 = y1}
        elseif key == "obj" then
            level.objective = objective_index(fields[2])
        elseif key == "req" then
            for i = 2, #fields do
                local id = objective_index(fields[i])
                if not id or fields[i] == "survive" then return nil, "bad requirement " .. tostring(fields[i]) end
                table.insert(level.require, fields[i])
            end
        elseif key == "frames" then
            level.frames = tonumber(fields[2])
        elseif key == "hp" then
            level.hp = tonumber(fields[2])
        elseif key == "wand" then

            local spells = (fields[3] and fields[3] ~= "-") and split(fields[3], ",") or {}
            local stats
            if fields[4] then
                stats = {}
                for _, pair in ipairs(split(fields[4], ",")) do
                    local key, value = string.match(pair, "^([%w_]+)=(-?[%d%.]+)$")
                    if not key then return nil, "bad wand stats" end
                    stats[key] = tonumber(value)
                end
            end
            table.insert(level.wands, {entity = fields[2], spells = spells, stats = stats})
        elseif key == "potion" then
            if not fields[2] then return nil, "bad potion" end
            table.insert(level.wands, {entity = L.FLASK, material = fields[2]})
        elseif key == "ent" then
            local x, y = tonumber(fields[3]), tonumber(fields[4])
            if not (fields[2] and x and y and fields[5]) then return nil, "bad entity" end
            table.insert(level.entities, {role = fields[2], x = x, y = y, path = fields[5],
                gold = tonumber(fields[6])})
        end
    end
    if not (level.cols and level.rows and level.cell) or level.cols < 1 or level.rows < 1 or level.cell < 1
        or level.cols * level.rows > L.MAX_CELLS then
        return nil, "bad size"
    end
    if not level.palette or #level.palette == 0 then return nil, "no materials" end
    level.tiles = decode_tiles(tiles_text or "", level.cols * level.rows, #level.palette)
    if not level.tiles then return nil, "bad tiles" end
    if not level.objective then return nil, "bad objective" end
    if not (level.spawn_x and level.spawn_y) then return nil, "no spawn" end
    if not level.frames or level.frames < 1 or not level.hp or level.hp <= 0 then return nil, "bad time or hp" end
    if #level.wands == 0 then level.wands = L.DEFAULT_LOADOUT end
    level.width, level.height = level.cols * level.cell, level.rows * level.cell
    return level
end

function L.load(text, model)
    local M = model or EditorModel
    if type(text) ~= "string" then return nil, "missing" end
    if string.sub(text, 1, 5) == "NRL1;" then return L.decode(text) end
    local room = M.decode(text)
    if not room then return nil, "not a valid blueprint" end
    return L.from_room(room, M)
end

function L.material_at(level, x, y)
    local col, row = math.floor(x / level.cell), math.floor(y / level.cell)
    if col < 0 or row < 0 or col >= level.cols or row >= level.rows then return nil end
    return level.palette[level.tiles[row * level.cols + col + 1]]
end

function L.goal_rect(level)
    local g = level.goal
    return {g.x0, g.y0, g.x1, g.y1}
end

function L.in_goal_world(level, ox, oy, x, y)
    local g = level.goal
    if not g then return false end
    return x >= ox + g.x0 and x <= ox + g.x1 and y >= oy + g.y0 and y <= oy + g.y1
end

function L.goal_distance(level, ox, oy, x, y)
    local g = level.goal
    if not g then return nil end
    local dx = math.max(ox + g.x0 - x, 0, x - ox - g.x1)
    local dy = math.max(oy + g.y0 - y, 0, y - oy - g.y1)
    return math.sqrt(dx * dx + dy * dy)
end

function L.outside(level, ox, oy, x, y)
    local m = L.MARGIN
    return x < ox - m or x > ox + level.width + m or y < oy - m or y > oy + level.height + m
end

function L.max_steps(level) return level.frames end

function L.counts(level)
    local enemies, gold = 0, 0
    for _, e in ipairs(level.entities) do
        if e.role == "enemy" then enemies = enemies + 1 end
        if e.role == "gold" then gold = gold + (e.gold or 0) end
    end
    return enemies, gold
end

function L.objective_id(level) return L.OBJECTIVES[level.objective] end

function L.as_room(level)
    if level.legacy then
        local room = level.room
        room.level = level
        return room
    end
    local w, h = level.cols, level.rows
    local tiles, objects = {}, {}
    for i, index in ipairs(level.tiles) do
        local name = level.palette[index]
        local material = 1
        for m, editor in ipairs(EditorModel.materials) do
            if editor == name then material = m; break end
        end
        if material == 1 and name ~= "air" then material = 2 end
        tiles[i] = material
    end
    local col = math.floor(level.spawn_x / level.cell)
    local row = math.floor((level.spawn_y - 1) / level.cell)
    col = math.max(0, math.min(w - 1, col))
    row = math.max(0, math.min(h - 1, row))
    local room = {
        width = w, height = h, tiles = tiles, objects = objects,
        spawn = row * w + col + 1, objective = level.objective, time = 3,
        name = level.name, level = level,
    }
    if level.goal then
        local g = level.goal
        room.goal = {
            x0 = math.floor(g.x0 / level.cell), y0 = math.floor(g.y0 / level.cell),
            x1 = math.max(0, math.ceil(g.x1 / level.cell) - 1),
            y1 = math.max(0, math.ceil(g.y1 / level.cell) - 1),
        }
    end
    local frames = level.frames
    for i, seconds in ipairs(EditorModel.time_limits) do
        if seconds * 60 >= frames then room.time = i; break end
        room.time = i
    end
    return room
end

function L.needs(level)
    local needs = {L.objective_id(level)}
    for _, id in ipairs(level.require) do
        if id ~= needs[1] then table.insert(needs, id) end
    end
    return needs
end

function L.rewards(level, model)
    local all = (model or EditorModel).rewards
    local rewards = {}
    for key, value in pairs(all[L.objective_id(level)]) do rewards[key] = value end
    for _, id in ipairs(level.require) do
        rewards.enemy_kill = math.max(rewards.enemy_kill, all[id].enemy_kill)
        rewards.pickup_gold = math.max(rewards.pickup_gold, all[id].pickup_gold)
    end
    return rewards
end

function L.problem(level, model)
    if level.legacy then return (model or EditorModel).problem(level.room) end
    local spawn = L.material_at(level, level.spawn_x, level.spawn_y - 1)
    local above = L.material_at(level, level.spawn_x, level.spawn_y - 1 - level.cell)
    if spawn ~= "air" or above ~= "air" then return "Player spawn needs air in its cell and the cell above." end
    local enemies, gold = L.counts(level)
    for _, id in ipairs(L.needs(level)) do
        if id == "reach_goal" then
            if not level.goal then return "Reach goal needs a goal zone." end
            if L.in_goal_world(level, 0, 0, level.spawn_x, level.spawn_y) then return "Player spawn is inside the goal zone." end
        elseif id == "kill_all" and enemies == 0 then
            return "Kill all enemies needs at least one enemy."
        elseif id == "collect_gold" and gold == 0 then
            return "Collect all gold needs at least one gold pickup."
        end
    end
    return nil
end

local warned = {}
local function usable_material(name)
    if name == "air" or not CellFactory_GetType then return name end
    local ok, id = pcall(CellFactory_GetType, name)
    if ok and id and id >= 0 then return name end
    if not warned[name] then
        warned[name] = true
        print("noita_rl: unknown material " .. tostring(name) .. ", using rock_static")
    end
    return "rock_static"
end

function L.clear(level, ox, oy, stamp)
    local m = L.MARGIN
    for y = oy - m, oy + level.height + m - 1, L.CLEAR_H do
        for x = ox - m, ox + level.width + m - 1, L.CLEAR_W do
            stamp(L.CLEAR, x, y, nil)
        end
    end
end

function L.build(level, ox, oy, stamp, terrain_root)
    L.clear(level, ox, oy, stamp)
    local cell, cols = level.cell, level.cols
    if level.legacy then

        for index, material in ipairs(level.tiles) do
            if material ~= 1 then
                local col, row = (index - 1) % cols, math.floor((index - 1) / cols)
                stamp(terrain_root .. level.palette[material] .. ".png", ox + col * cell, oy + row * cell, nil)
            end
        end
        return
    end
    for row = 0, level.rows - 1 do
        local col = 0
        while col < cols do
            local material = level.palette[level.tiles[row * cols + col + 1]]
            local run = 1
            while col + run < cols and level.palette[level.tiles[row * cols + col + run + 1]] == material do
                run = run + 1
            end
            if material ~= "air" then
                local colors = {[L.STRIP_KEY] = usable_material(material)}
                local x, left = col, run
                for _, n in ipairs(L.STRIP_CELLS) do
                    while left >= n do
                        stamp(L.STRIP .. cell .. "_" .. n .. ".png", ox + x * cell, oy + row * cell, colors)
                        x, left = x + n, left - n
                    end
                end
            end
            col = col + run
        end
    end
end
