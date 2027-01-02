EditorModel = {}
local M = EditorModel
M.width, M.height, M.cell = 32, 20, 8
M.materials = {"air", "rock_static", "wood_static", "steel_static", "water", "lava", "snow_static", "gold_static"}
M.labels = {"Air / erase", "Rock", "Wood", "Steel", "Water", "Lava", "Snow", "Gold"}
M.entities = {
    {label = "Slime shooter", path = "data/entities/animals/slimeshooter_weak.xml", marker = "S", color = {1, 0.45, 0.45}, enemy = true},
    {label = "Zombie", path = "data/entities/animals/zombie_weak.xml", marker = "Z", color = {1, 0.45, 0.45}, enemy = true},
    {label = "Gold pickup", path = "data/entities/items/pickup/goldnugget_50.xml", marker = "g", color = {1, 0.85, 0.2}, gold = 50},
}

M.objectives = {
    {id = "reach_goal", label = "Reach goal zone"},
    {id = "kill_all", label = "Kill all enemies"},
    {id = "collect_gold", label = "Collect all gold"},
    {id = "survive", label = "Survive until time runs out"},
}
M.time_limits = {10, 20, 30, 60, 120, 180, 300}

function M.room_cells(room)
    local w = room.width or M.width
    local h = room.height or M.height
    return w, h, w * h
end

function M.new()
    local room = {
        width = M.width, height = M.height,
        tiles = {}, objects = {}, spawn = 3 + 16 * M.width + 1,
        goal = {x0 = 27, y0 = 14, x1 = 30, y1 = 17}, objective = 1, time = 3, name = "my_room",
    }
    for y = 0, M.height - 1 do
        for x = 0, M.width - 1 do
            room.tiles[y * M.width + x + 1] =
                (x == 0 or y == 0 or x == M.width - 1 or y >= M.height - 2) and 4 or 1
        end
    end
    return room
end

local function goal_text(goal)
    if not goal then return "-" end
    return goal.x0 .. "," .. goal.y0 .. "," .. goal.x1 .. "," .. goal.y1
end

function M.encode(room)
    local w, h, n = M.room_cells(room)
    local tiles, objects = {}, {}
    for i = 1, n do
        tiles[i] = tostring(room.tiles[i])
        objects[i] = tostring(room.objects[i] or 0)
    end
    local body = table.concat(tiles) .. ":" .. table.concat(objects) ..
        ":" .. goal_text(room.goal) .. ":" .. room.objective .. ":" .. room.time .. ":" .. room.name
    if w == M.width and h == M.height then
        return "NRE2:" .. room.spawn .. ":" .. body
    end
    return "NRE3:" .. w .. ":" .. h .. ":" .. room.spawn .. ":" .. body
end

local function decode_grid(spawn, tiles, objects, w, h)
    spawn = tonumber(spawn)
    local n = w * h
    if not spawn or spawn < 1 or spawn > n or #tiles ~= n or #objects ~= n then return nil end
    local room = {width = w, height = h, spawn = spawn, tiles = {}, objects = {}}
    for i = 1, n do
        room.tiles[i] = tonumber(string.sub(tiles, i, i))
        local object = tonumber(string.sub(objects, i, i))
        if object ~= 0 then room.objects[i] = object end
    end
    return room
end

local function finish_decode(room, goal, objective, time, name)
    objective, time = tonumber(objective), tonumber(time)
    if not room or not M.objectives[objective or 0] or not M.time_limits[time or 0] or #name > 32 then
        return nil
    end
    local w, h = M.room_cells(room)
    if goal ~= "-" then
        local x0, y0, x1, y1 = string.match(goal, "^(%d+),(%d+),(%d+),(%d+)$")
        x0, y0, x1, y1 = tonumber(x0), tonumber(y0), tonumber(x1), tonumber(y1)
        if not x0 or x1 < x0 or y1 < y0 or x1 >= w or y1 >= h then return nil end
        room.goal = {x0 = x0, y0 = y0, x1 = x1, y1 = y1}
    end
    room.objective, room.time, room.name = objective, time, name
    return room
end

function M.decode(text)
    if type(text) ~= "string" then return nil end

    local spawn, tiles, objects = string.match(text, "^NRE1:(%d+):([1-8]+):([0-3]+)$")
    if spawn then
        local room = decode_grid(spawn, tiles, objects, M.width, M.height)
        if not room then return nil end
        local defaults = M.new()
        room.goal, room.objective, room.time, room.name = defaults.goal, 1, defaults.time, defaults.name
        return room
    end

    local w, h, goal, objective, time, name
    w, h, spawn, tiles, objects, goal, objective, time, name = string.match(text,
        "^NRE3:(%d+):(%d+):(%d+):([1-8]+):([0-3]+):([%d,%-]+):(%d):(%d):([a-z][a-z0-9_]*)$")
    if w then
        w, h = tonumber(w), tonumber(h)
        if not w or not h or w < 8 or h < 8 or w > 256 or h > 256 then return nil end
        return finish_decode(decode_grid(spawn, tiles, objects, w, h), goal, objective, time, name)
    end

    spawn, tiles, objects, goal, objective, time, name = string.match(text,
        "^NRE2:(%d+):([1-8]+):([0-3]+):([%d,%-]+):(%d):(%d):([a-z][a-z0-9_]*)$")
    return finish_decode(decode_grid(spawn, tiles, objects, M.width, M.height), goal, objective, time, name)
end

function M.paint(room, index, tool, value)
    local _, _, n = M.room_cells(room)
    if index < 1 or index > n then return end
    local w = room.width or M.width
    if tool == "spawn" then
        room.spawn = index
        room.tiles[index] = 1
        room.objects[index] = nil
    elseif tool == "entity" then
        if index == room.spawn then return end
        room.objects[index] = value
        room.tiles[index] = 1
    elseif tool == "remove" then
        room.objects[index] = nil
    else
        if index == room.spawn and value ~= 1 then return end
        room.tiles[index] = value
        room.objects[index] = nil
    end
end

function M.cell_xy(room, index)
    local w = room.width or M.width
    return (index - 1) % w, math.floor((index - 1) / w)
end

function M.set_goal(room, anchor, index)
    local ax, ay = M.cell_xy(room, anchor)
    local bx, by = M.cell_xy(room, index)
    room.goal = {x0 = math.min(ax, bx), y0 = math.min(ay, by), x1 = math.max(ax, bx), y1 = math.max(ay, by)}
end

function M.in_goal(room, index)
    local g = room.goal
    if not g then return false end
    local x, y = M.cell_xy(room, index)
    return x >= g.x0 and x <= g.x1 and y >= g.y0 and y <= g.y1
end

function M.goal_rect(room)
    local g = room.goal
    return {g.x0 * M.cell, g.y0 * M.cell, (g.x1 + 1) * M.cell, (g.y1 + 1) * M.cell}
end

function M.position(room, index)
    local w = room.width or M.width
    return ((index - 1) % w) * M.cell + M.cell / 2,
        math.floor((index - 1) / w) * M.cell + M.cell / 2
end

M.room_spacing = 512
M.max_course = 12
M.course_slots = 9

function M.room_origin(position)
    return 0, 0
end

function M.parse_course(text)
    local ids = {}
    if type(text) ~= "string" then return ids end
    for id in string.gmatch(text, "[^,]+") do
        if string.match(id, "^[a-z][a-z0-9_]*$") and #ids < M.max_course then table.insert(ids, id) end
    end
    return ids
end

function M.course_text(ids)
    return table.concat(ids, ",")
end

function M.in_goal_world(room, ox, oy, x, y)
    if not room.goal then return false end
    local r = M.goal_rect(room)
    return x >= ox + r[1] and x <= ox + r[3] and y >= oy + r[2] and y <= oy + r[4]
end

function M.goal_distance(room, ox, oy, x, y)
    if not room.goal then return nil end
    local r = M.goal_rect(room)
    local dx = math.max(ox + r[1] - x, 0, x - ox - r[3])
    local dy = math.max(oy + r[2] - y, 0, y - oy - r[4])
    return math.sqrt(dx * dx + dy * dy)
end

M.goal_progress_scale = 0.01
M.mines_depth_scale = 1.0
M.health_value = 2.0
M.mines_max_steps = 8 * 60 * 60
M.mines_rewards = {
    per_step = 0.0, pickup_gold = 0.02, enemy_kill = 0.0, damage_taken = -0.2, goal_reached = 5.0,
    enemy_damage = 0.5, own_kill = 0.5,
}

M.perk_reward = 1.0

M.mines_door = {885, -25}
M.holy_starts = {{-677, 1340}, {-450, 1350}}
M.practice_bomb = {entity = "data/entities/projectiles/bomb.xml", speed = 70, first = 60, every = 600, deepest = 1000}
M.room_door = {628, 96}

function M.is_mine_room(room)
    return string.sub(room.name, 1, 4) == "mine"
end

function M.reported_position(room, x, y)
    if NoitaRl.world_mines() or not M.is_mine_room(room) then return x, y end
    return x - M.room_door[1] + M.mines_door[1], y - M.room_door[2] + M.mines_door[2]
end

function M.depth_phi(room, x, y)
    local door, outside = M.mines_door, nil
    if NoitaRl.world_mines() then
        outside = M.biome_id(BiomeMapGetName(x, y)) == 0
    else
        door = M.room_door
        outside = string.sub(room.name, 1, 7) == "minetop" and y < door[2]
    end
    local dx, dy = x - door[1], y - door[2]
    if outside then dy = -math.sqrt(dx * dx + dy * dy) end
    return M.mines_depth_scale * dy / 512
end
M.biome_keys = {
    "boss_victoryroom", "boss_arena", "coalmine_alt", "holymountain", "excavationsite",
    "snowcastle", "snowcave", "rainforest", "wandcave", "crypt", "vault", "coalmine",
}

function M.biome_id(name)
    if type(name) ~= "string" then return 0 end
    local lower = string.lower(name)
    for i, key in ipairs(M.biome_keys) do
        if string.find(lower, key, 1, true) then return i end
    end
    return 0
end

function M.in_the_work(name)
    if type(name) ~= "string" then return false end
    return string.find(string.lower(name), "boss_victoryroom", 1, true) ~= nil
end

function M.outside(room, ox, oy, x, y)
    local w, h = M.room_cells(room)
    local pw, ph = w * M.cell, h * M.cell
    local margin = 64
    return x < ox - margin or x > ox + pw + margin or y < oy - margin or y > oy + ph + margin
end

M.name_chars = "abcdefghijklmnopqrstuvwxyz0123456789_"
M.max_name = 24

function M.valid_name(name)
    return type(name) == "string" and #name <= M.max_name and string.match(name, "^[a-z][a-z0-9_]*$") ~= nil
end

function M.step_name(name, delta)
    local n = tonumber(string.match(name, "^lesson_(%d%d)$"))
    if not n then return "lesson_01" end
    return string.format("lesson_%02d", (n - 1 + delta) % 99 + 1)
end

function M.max_steps(room)
    return M.time_limits[room.time] * 60
end

function M.counts(room)
    local enemies, gold = 0, 0
    for _, kind in pairs(room.objects) do
        if M.entities[kind].enemy then enemies = enemies + 1 end
        gold = gold + (M.entities[kind].gold or 0)
    end
    return enemies, gold
end

function M.problem(room)
    local w = room.width or M.width
    local spawn = room.spawn
    if room.tiles[spawn] ~= 1 or spawn <= w or room.tiles[spawn - w] ~= 1 then
        return "Player spawn needs air in its cell and the cell above."
    end
    local enemies, gold = M.counts(room)
    local objective = M.objectives[room.objective].id
    if objective == "reach_goal" then
        if not room.goal then return "Reach goal needs a goal zone (use the Goal zone tool)." end
        if M.in_goal(room, spawn) then return "Player spawn is inside the goal zone." end
    elseif objective == "kill_all" and enemies == 0 then
        return "Kill all enemies needs at least one enemy."
    elseif objective == "collect_gold" and gold == 0 then
        return "Collect all gold needs at least one gold pickup."
    end
    return nil
end

M.rewards = {
    reach_goal = {per_step = 0.0, pickup_gold = 0.0, enemy_kill = 0.0, damage_taken = -0.2, goal_reached = 5.0},
    kill_all = {per_step = 0.0, pickup_gold = 0.0, enemy_kill = 1.0, damage_taken = -0.2, goal_reached = 3.0},
    collect_gold = {per_step = 0.0, pickup_gold = 0.02, enemy_kill = 0.0, damage_taken = -0.2, goal_reached = 3.0},
    survive = {per_step = 0.001, pickup_gold = 0.0, enemy_kill = 0.0, damage_taken = -0.5, goal_reached = 1.0},
}