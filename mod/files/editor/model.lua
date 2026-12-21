-- Pure blueprint operations; no game API or executable save-file contents.
EditorModel = {}
local M = EditorModel
M.width, M.height, M.cell = 32, 20, 8
M.materials = {"air", "rock_static", "wood_static", "steel_static", "water", "lava", "snow_static", "gold_static"}
M.labels = {"Air / erase", "Rock", "Wood", "Steel", "Water", "Lava", "Snow", "Gold"}
M.entities = {
    {label = "Slime shooter", path = "data/entities/animals/slimeshooter_weak.xml", marker = "S", color = {1, 0.45, 0.45}, enemy = true},
    {label = "Zombie", path = "data/entities/animals/zombie.xml", marker = "Z", color = {1, 0.45, 0.45}, enemy = true},
    {label = "Gold pickup", path = "data/entities/items/pickup/goldnugget_50.xml", marker = "g", color = {1, 0.85, 0.2}, gold = 50},
}
-- What the agent must do to end an episode successfully.
M.objectives = {
    {id = "reach_goal", label = "Reach goal zone"},
    {id = "kill_all", label = "Kill all enemies"},
    {id = "collect_gold", label = "Collect all gold"},
    {id = "survive", label = "Survive until time runs out"},
}
M.time_limits = {10, 20, 30, 60, 120} -- seconds; 60 frames each

function M.new()
    local room = {tiles = {}, objects = {}, spawn = 3 + 16 * M.width + 1,
        goal = {x0 = 27, y0 = 14, x1 = 30, y1 = 17}, objective = 1, time = 3, name = "my_room"}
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
    local tiles, objects = {}, {}
    for i = 1, M.width * M.height do
        tiles[i] = tostring(room.tiles[i])
        objects[i] = tostring(room.objects[i] or 0)
    end
    return "NRE2:" .. room.spawn .. ":" .. table.concat(tiles) .. ":" .. table.concat(objects) ..
        ":" .. goal_text(room.goal) .. ":" .. room.objective .. ":" .. room.time .. ":" .. room.name
end

local function decode_grid(spawn, tiles, objects)
    spawn = tonumber(spawn)
    if not spawn or spawn < 1 or spawn > M.width * M.height or
        #tiles ~= M.width * M.height or #objects ~= #tiles then return nil end
    local room = {spawn = spawn, tiles = {}, objects = {}}
    for i = 1, #tiles do
        room.tiles[i] = tonumber(string.sub(tiles, i, i))
        local object = tonumber(string.sub(objects, i, i))
        if object ~= 0 then room.objects[i] = object end
    end
    return room
end

function M.decode(text)
    if type(text) ~= "string" then return nil end
    -- Version 1 saves (before goals and objectives) still load with defaults.
    local spawn, tiles, objects = string.match(text, "^NRE1:(%d+):([1-8]+):([0-3]+)$")
    if spawn then
        local room = decode_grid(spawn, tiles, objects)
        if not room then return nil end
        local defaults = M.new()
        room.goal, room.objective, room.time, room.name = defaults.goal, 1, defaults.time, defaults.name
        return room
    end
    local goal, objective, time, name
    spawn, tiles, objects, goal, objective, time, name = string.match(text,
        "^NRE2:(%d+):([1-8]+):([0-3]+):([%d,%-]+):(%d):(%d):([a-z][a-z0-9_]*)$")
    local room = decode_grid(spawn, tiles, objects)
    objective, time = tonumber(objective), tonumber(time)
    if not room or not M.objectives[objective or 0] or not M.time_limits[time or 0] or #name > 32 then
        return nil
    end
    if goal ~= "-" then
        local x0, y0, x1, y1 = string.match(goal, "^(%d+),(%d+),(%d+),(%d+)$")
        x0, y0, x1, y1 = tonumber(x0), tonumber(y0), tonumber(x1), tonumber(y1)
        if not x0 or x1 < x0 or y1 < y0 or x1 >= M.width or y1 >= M.height then return nil end
        room.goal = {x0 = x0, y0 = y0, x1 = x1, y1 = y1}
    end
    room.objective, room.time, room.name = objective, time, name
    return room
end

function M.paint(room, index, tool, value)
    if index < 1 or index > M.width * M.height then return end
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

function M.cell_xy(index)
    return (index - 1) % M.width, math.floor((index - 1) / M.width)
end

-- Goal zone is the rectangle spanned by two cells (drag start and current cell).
function M.set_goal(room, anchor, index)
    local ax, ay = M.cell_xy(anchor)
    local bx, by = M.cell_xy(index)
    room.goal = {x0 = math.min(ax, bx), y0 = math.min(ay, by), x1 = math.max(ax, bx), y1 = math.max(ay, by)}
end

function M.in_goal(room, index)
    local g = room.goal
    if not g then return false end
    local x, y = M.cell_xy(index)
    return x >= g.x0 and x <= g.x1 and y >= g.y0 and y <= g.y1
end

-- Goal rectangle in room pixels as {x0, y0, x1, y1}, inclusive of whole cells.
function M.goal_rect(room)
    local g = room.goal
    return {g.x0 * M.cell, g.y0 * M.cell, (g.x1 + 1) * M.cell, (g.y1 + 1) * M.cell}
end

function M.position(index)
    return ((index - 1) % M.width) * M.cell + M.cell / 2,
        math.floor((index - 1) / M.width) * M.cell + M.cell / 2
end

-- Courses: saved rooms played in order, each built in the same place (see room_origin).
M.max_course = 12
-- Saved courses live in numbered slots (noita_rl.course_slot_<n>); settings.lua lists them.
M.course_slots = 9

-- Every room is built at the world origin, which is always loaded. Rooms placed further
-- out land in chunks Noita hasn't streamed in yet and stay half-built for the first
-- 20-60 frames: an agent that moves at once walks through a missing wall. start_room
-- rebuilds the room (terrain, liquids, entities) on every attempt, so sharing a place is safe.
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

-- Is the player (world x, y) inside the goal of a room placed at origin (ox, oy)?
function M.in_goal_world(room, ox, oy, x, y)
    if not room.goal then return false end
    local r = M.goal_rect(room)
    return x >= ox + r[1] and x <= ox + r[3] and y >= oy + r[2] and y <= oy + r[4]
end

-- The middle of the goal zone in the world, where the agent's arrow points (nil without one).
function M.goal_center(room, ox, oy)
    if not room.goal then return nil end
    local r = M.goal_rect(room)
    return {x = ox + (r[1] + r[3]) / 2, y = oy + (r[2] + r[4]) / 2}
end

-- Distance to the nearest point of the goal rectangle; zero anywhere inside it.
function M.goal_distance(room, ox, oy, x, y)
    if not room.goal then return nil end
    local r = M.goal_rect(room)
    local dx = math.max(ox + r[1] - x, 0, x - ox - r[3])
    local dy = math.max(oy + r[2] - y, 0, y - oy - r[4])
    return math.sqrt(dx * dx + dy * dy)
end

-- How far every open cell is from the goal zone when walking or flying around obstacles:
-- index -> pixels, nil where there is no way through. Solid cells and lava block the way,
-- water doesn't. Steps go to the 8 neighbours but never cut a blocked corner.
function M.goal_paths(room)
    local paths, queue = {}, {}
    if not room.goal then return paths end
    local function open(x, y)
        local material = x >= 0 and y >= 0 and x < M.width and y < M.height
            and M.materials[room.tiles[y * M.width + x + 1]]
        return material == "air" or material == "water"
    end
    for index = 1, M.width * M.height do
        if M.in_goal(room, index) and open(M.cell_xy(index)) then
            paths[index] = 0
            table.insert(queue, index)
        end
    end
    local head = 1
    while queue[head] do -- relax until nothing gets shorter
        local index = queue[head]
        head = head + 1
        local x, y = M.cell_xy(index)
        for dy = -1, 1 do
            for dx = -1, 1 do
                if (dx ~= 0 or dy ~= 0) and open(x + dx, y + dy) and open(x + dx, y) and open(x, y + dy) then
                    local neighbour = index + dy * M.width + dx
                    local distance = paths[index] + M.cell * math.sqrt(dx * dx + dy * dy)
                    if not paths[neighbour] or distance < paths[neighbour] - 0.001 then
                        paths[neighbour] = distance
                        table.insert(queue, neighbour)
                    end
                end
            end
        end
    end
    return paths
end

-- Distance to the goal zone along those paths from world (x, y): via the best cell around
-- the player, zero in the goal. nil where no path is near (inside a wall or deep in lava).
function M.path_distance(room, paths, ox, oy, x, y)
    if M.in_goal_world(room, ox, oy, x, y) then return 0 end
    local cx, cy = math.floor((x - ox) / M.cell), math.floor((y - oy) / M.cell)
    local best
    for ny = cy - 1, cy + 1 do
        for nx = cx - 1, cx + 1 do
            local index = ny * M.width + nx + 1
            if nx >= 0 and nx < M.width and paths[index] then
                local px, py = M.position(index)
                local distance = paths[index] + math.sqrt((ox + px - x) ^ 2 + (oy + py - y) ^ 2)
                best = math.min(best or distance, distance)
            end
        end
    end
    return best
end

-- Agent-only progress shaping, in reward per pixel, for reach-goal rooms.
M.goal_progress_scale = 0.01

function M.outside(ox, oy, x, y)
    return x < ox - 32 or x > ox + M.width * M.cell + 32 or y < oy - 32 or y > oy + M.height * M.cell + 32
end

-- Room names double as scenario ids, file names and course entries.
M.name_chars = "abcdefghijklmnopqrstuvwxyz0123456789_"
M.max_name = 24

function M.valid_name(name)
    return type(name) == "string" and #name <= M.max_name and string.match(name, "^[a-z][a-z0-9_]*$") ~= nil
end

-- Scenario ids chosen in-game: lesson_01 .. lesson_99, wrapping around.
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

-- Returns nil when the room is a playable, scoreable task; otherwise a message.
function M.problem(room)
    local spawn = room.spawn
    if room.tiles[spawn] ~= 1 or spawn <= M.width or room.tiles[spawn - M.width] ~= 1 then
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
    reach_goal = {per_step = -0.001, pickup_gold = 0.0, enemy_kill = 0.0, damage_taken = -2.0, died = -3.0,
        goal_reached = 5.0},
    kill_all = {per_step = -0.001, pickup_gold = 0.01, enemy_kill = 1.0, goal_reached = 3.0,
        damage_dealt = 1.0, damage_taken = -2.0, aim = 0.001, aim_cap = 0.25,
        died = -3.0, timeout = -1.0, left_room = -3.0},
    collect_gold = {per_step = -0.001, pickup_gold = 0.02, enemy_kill = 0.0, damage_taken = -0.2, goal_reached = 3.0},
    survive = {per_step = 0.001, pickup_gold = 0.0, enemy_kill = 0.0, damage_taken = -0.5, goal_reached = 1.0},
}
