-- Room augmentation: seeded, pure transformations of editor blueprints.
--
-- The same code runs in-game (randomized play tests, agent episodes) and from Python
-- through lupa (previews, held-out evaluation seeds), so a seed names exactly one
-- variant everywhere. To keep that true across Lua 5.1 and LuaJIT, randomness comes
-- only from M.rng (no math.random) and objects are always visited in index order.
--
-- An augmented room must keep every property the original had: still pass
-- M.problem(), still land the player safely, still reach the goal and the objects
-- it could reach before, and keep enemies at least as far from the spawn
-- (up to the clearance). Variants that break one are resampled.
if not EditorModel then dofile_once("mods/noita_rl/files/editor/model.lua") end
local M = EditorModel

local AIR, WATER, LAVA = 1, 5, 6

-- Every value is the amount at strength 1; strength scales them all (0 = no change).
M.augment_defaults = {
    strength = 1,
    mirror = 0.5,             -- chance to flip the room left/right
    spawn_jitter = 3,         -- max cells the player spawn moves
    goal_jitter = 3,          -- max cells the goal zone moves
    object_jitter = 2,        -- max cells each enemy / pickup moves
    material_swap = 0.5,      -- chance to remap the swappable solids
    swappable = {2, 3, 7},    -- rock, wood, snow (not steel walls, liquids or gold)
    enemy_swap = 0.5,         -- chance for each enemy to become another enemy type
    platforms = 3,            -- max extra platforms added
    platform_length = {2, 6}, -- cells
    platform_material = 2,    -- rock
    clearance = 2,            -- cells kept free around the spawn and the goal
    attempts = 25,            -- resamples before falling back to the original room
}

-- Park-Miller minimal standard generator. Products stay below 2^53, so it is exact
-- with Lua's double-precision numbers in every runtime.
local MOD = 2147483647

-- Seeds of consecutive episodes are evenly spaced, and a raw LCG's first outputs are a
-- linear function of the seed, which would make decisions periodic. Scramble the seed
-- first with rounds of modular squaring (non-linear) and a half swap. Products are
-- split into 16-bit parts so every intermediate stays below 2^53; no bit library is
-- needed, so this matches between Lua 5.1 and LuaJIT.
local function mulmod(a, b)
    local hi, lo = math.floor(b / 65536), b % 65536
    return (((a * hi) % MOD) * 65536 + a * lo) % MOD
end

local function mix(s)
    for _ = 1, 4 do
        s = (mulmod(s, s) + 1013904223) % MOD
        s = ((s % 65536) * 32768 + math.floor(s / 65536)) % MOD
        s = mulmod(s, 48271)
    end
    return s
end

function M.rng(seed)
    local state = mix(math.floor(math.abs(seed or 0)) % MOD)
    if state == 0 then state = 1 end
    local r = {}
    function r.float()
        state = (state * 16807) % MOD
        return (state - 1) / (MOD - 1) -- [0, 1)
    end
    function r.int(lo, hi)
        if hi <= lo then return lo end
        return lo + math.floor(r.float() * (hi - lo + 1))
    end
    function r.chance(p) return p > 0 and r.float() < p end
    return r
end

-- Seed for the index-th variant of a room (or of an agent run).
function M.variant_seed(base, index)
    return ((math.floor(base) % MOD) * 48271 + math.floor(index) * 69621 + 1) % MOD
end

-- Seeds reserved for evaluation. Never train on them, so the success rate on held-out
-- variants measures generalization rather than memorization.
function M.is_holdout_seed(seed) return seed % 10 == 0 end

local function idx(x, y) return y * M.width + x + 1 end

local function passable(material) return material == AIR or material == WATER end

local function chebyshev(a, b)
    local ax, ay = M.cell_xy(a)
    local bx, by = M.cell_xy(b)
    return math.max(math.abs(ax - bx), math.abs(ay - by))
end

local function scaled(value, strength) return math.floor(value * strength + 0.5) end

local function sorted_objects(room)
    local keys = {}
    for index in pairs(room.objects) do keys[#keys + 1] = index end
    table.sort(keys)
    return keys
end

function M.copy(room)
    local out = {tiles = {}, objects = {}, spawn = room.spawn, objective = room.objective,
        time = room.time, name = room.name}
    for i = 1, M.width * M.height do out.tiles[i] = room.tiles[i] end
    for index, kind in pairs(room.objects) do out.objects[index] = kind end
    if room.goal then
        out.goal = {x0 = room.goal.x0, y0 = room.goal.y0, x1 = room.goal.x1, y1 = room.goal.y1}
    end
    return out
end

function M.mirror(room)
    local last = M.width - 1
    local out = M.copy(room)
    out.tiles, out.objects = {}, {}
    for i = 1, M.width * M.height do
        local x, y = M.cell_xy(i)
        out.tiles[idx(last - x, y)] = room.tiles[i]
    end
    for index, kind in pairs(room.objects) do
        local x, y = M.cell_xy(index)
        out.objects[idx(last - x, y)] = kind
    end
    local sx, sy = M.cell_xy(room.spawn)
    out.spawn = idx(last - sx, sy)
    if room.goal then
        local g = room.goal
        out.goal = {x0 = last - g.x1, y0 = g.y0, x1 = last - g.x0, y1 = g.y1}
    end
    return out
end

-- Cells the player's 1x2 body can occupy, flood-filled from the spawn. Noita's
-- levitation lets the player fly, so this is connectivity through passable cells
-- (air or water, never lava), not a jump-arc simulation. Returns the set of cells
-- the body covers.
function M.reachable(room)
    local W, H = M.width, M.height
    local covered = {}
    local function fits(i)
        local _, y = M.cell_xy(i)
        return y >= 1 and passable(room.tiles[i]) and passable(room.tiles[i - W])
    end
    if not fits(room.spawn) then return covered end
    local seen, queue, head = {[room.spawn] = true}, {room.spawn}, 1
    while head <= #queue do
        local i = queue[head]
        head = head + 1
        covered[i], covered[i - W] = true, true
        local x, y = M.cell_xy(i)
        local steps = {{x - 1, y}, {x + 1, y}, {x, y - 1}, {x, y + 1}}
        for _, step in ipairs(steps) do
            local nx, ny = step[1], step[2]
            if nx >= 0 and nx < W and ny >= 1 and ny < H then
                local n = idx(nx, ny)
                if not seen[n] and fits(n) then
                    seen[n] = true
                    queue[#queue + 1] = n
                end
            end
        end
    end
    return covered
end

-- Falling straight down from the spawn must not end in lava.
local function safe_landing(room)
    local i = room.spawn
    while true do
        local below = i + M.width
        if below > M.width * M.height then return true end
        local material = room.tiles[below]
        if material == LAVA then return false end
        if not passable(material) then return true end
        i = below
    end
end

local function properties(room)
    local covered = M.reachable(room)
    local p = {problem = M.problem(room), landing = safe_landing(room), goal = false,
        reach = {}, clearance = math.huge}
    local g = room.goal
    if g then
        for y = g.y0, g.y1 do
            for x = g.x0, g.x1 do
                if covered[idx(x, y)] then p.goal = true end
            end
        end
    end
    for index, kind in pairs(room.objects) do
        local enemy = M.entities[kind].enemy
        local key = enemy and "enemy" or kind
        if covered[index] then p.reach[key] = (p.reach[key] or 0) + 1 end
        if enemy then p.clearance = math.min(p.clearance, chebyshev(index, room.spawn)) end
    end
    return p
end

local function preserves(base, variant, clearance)
    if variant.problem then return false end
    if base.landing and not variant.landing then return false end
    if base.goal and not variant.goal then return false end
    for key, count in pairs(base.reach) do
        if (variant.reach[key] or 0) < count then return false end
    end
    return variant.clearance >= math.min(base.clearance, clearance + 1)
end

local function near_spawn(room, i, distance)
    return chebyshev(i, room.spawn) <= distance or chebyshev(i, room.spawn - M.width) <= distance
end

local function near_goal(room, i, margin)
    local g = room.goal
    if not g then return false end
    local x, y = M.cell_xy(i)
    return x >= g.x0 - margin and x <= g.x1 + margin and y >= g.y0 - margin and y <= g.y1 + margin
end

local function inside(x, y) return x >= 1 and x <= M.width - 2 and y >= 1 and y <= M.height - 3 end

local function swap_materials(room, rng, chance, swappable)
    if #swappable < 2 or not rng.chance(chance) then return false end
    local map = {}
    for _, material in ipairs(swappable) do map[material] = swappable[rng.int(1, #swappable)] end
    local changed = false
    for i = 1, M.width * M.height do
        local material = map[room.tiles[i]] or room.tiles[i]
        changed = changed or material ~= room.tiles[i]
        room.tiles[i] = material
    end
    return changed
end

local function swap_enemies(room, rng, chance)
    local kinds = {}
    for kind, entity in ipairs(M.entities) do
        if entity.enemy then kinds[#kinds + 1] = kind end
    end
    for _, index in ipairs(sorted_objects(room)) do
        if M.entities[room.objects[index]].enemy and rng.chance(chance) then
            room.objects[index] = kinds[rng.int(1, #kinds)]
        end
    end
end

local function jitter_goal(room, rng, j)
    local g = room.goal
    if not g or j <= 0 then return end
    local lo_x, hi_x = math.max(-j, 1 - g.x0), math.min(j, M.width - 2 - g.x1)
    local lo_y, hi_y = math.max(-j, 1 - g.y0), math.min(j, M.height - 3 - g.y1)
    local dx = hi_x >= lo_x and rng.int(lo_x, hi_x) or 0
    local dy = hi_y >= lo_y and rng.int(lo_y, hi_y) or 0
    room.goal = {x0 = g.x0 + dx, y0 = g.y0 + dy, x1 = g.x1 + dx, y1 = g.y1 + dy}
end

local function jitter_spawn(room, rng, j)
    if j <= 0 then return end
    local sx, sy = M.cell_xy(room.spawn)
    for _ = 1, 8 do
        local x, y = sx + rng.int(-j, j), sy + rng.int(-j, j)
        if inside(x, y) and y >= 2 then
            local i = idx(x, y)
            if room.tiles[i] == AIR and room.tiles[i - M.width] == AIR and not room.objects[i]
                and not M.in_goal(room, i) then
                room.spawn = i
                return
            end
        end
    end
end

local function jitter_objects(room, rng, j, clearance)
    if j <= 0 then return end
    for _, index in ipairs(sorted_objects(room)) do
        local kind = room.objects[index]
        local ox, oy = M.cell_xy(index)
        for _ = 1, 6 do
            local x, y = ox + rng.int(-j, j), oy + rng.int(-j, j)
            local i = idx(x, y)
            if inside(x, y) and room.tiles[i] == AIR and not room.objects[i] and i ~= room.spawn
                and not (M.entities[kind].enemy and near_spawn(room, i, clearance)) then
                room.objects[index] = nil
                room.objects[i] = kind
                break
            end
        end
    end
end

local function add_platforms(room, rng, count, length, material, clearance)
    local added = 0
    for _ = 1, count do
        local len = rng.int(length[1], length[2])
        local y = rng.int(3, M.height - 4)
        local x0 = rng.int(1, math.max(1, M.width - 1 - len))
        local cells, ok = {}, true
        for x = x0, math.min(x0 + len - 1, M.width - 2) do
            local i = idx(x, y)
            if room.tiles[i] ~= AIR or room.objects[i] or room.objects[i - M.width]
                or near_spawn(room, i, clearance) or near_goal(room, i, 1) then
                ok = false
                break
            end
            cells[#cells + 1] = i
        end
        if ok and #cells > 0 then
            for _, i in ipairs(cells) do room.tiles[i] = material end
            added = added + 1
        end
    end
    return added
end

-- Returns a new room (the input is never modified) and an info table describing the
-- variant. info.fallback is true when no valid variant was found and the room is an
-- unchanged copy.
function M.augment(room, seed, params)
    local p = {}
    for key, value in pairs(M.augment_defaults) do p[key] = value end
    for key, value in pairs(params or {}) do p[key] = value end
    local s = math.max(0, math.min(1, p.strength))
    local info = {seed = seed, strength = s, attempts = 0, mirrored = false,
        materials_swapped = false, platforms = 0, fallback = false}
    if s == 0 then return M.copy(room), info end

    local base = properties(room)
    if base.problem then
        info.fallback, info.reason = true, base.problem
        return M.copy(room), info
    end
    local rng = M.rng(seed)
    for attempt = 1, p.attempts do
        local v = M.copy(room)
        local mirrored = rng.chance(p.mirror * s)
        if mirrored then v = M.mirror(v) end
        local swapped = swap_materials(v, rng, p.material_swap * s, p.swappable)
        swap_enemies(v, rng, p.enemy_swap * s)
        jitter_goal(v, rng, scaled(p.goal_jitter, s))
        jitter_spawn(v, rng, scaled(p.spawn_jitter, s))
        jitter_objects(v, rng, scaled(p.object_jitter, s), p.clearance)
        local platforms = add_platforms(v, rng, rng.int(0, scaled(p.platforms, s)), p.platform_length,
            p.platform_material, p.clearance)
        if preserves(base, properties(v), p.clearance) then
            info.attempts, info.mirrored, info.materials_swapped, info.platforms = attempt, mirrored, swapped, platforms
            return v, info
        end
    end
    info.attempts, info.fallback, info.reason = p.attempts, true, "no valid variant found"
    return M.copy(room), info
end

function M.describe_variant(info)
    if info.fallback then return "original room (" .. (info.reason or "unchanged") .. ")" end
    if info.strength == 0 then return "original room (variation off)" end
    local parts = {}
    if info.mirrored then parts[#parts + 1] = "mirrored" end
    if info.materials_swapped then parts[#parts + 1] = "materials swapped" end
    if info.platforms > 0 then parts[#parts + 1] = info.platforms .. " platform(s)" end
    parts[#parts + 1] = "jittered"
    return "variant " .. info.seed .. ": " .. table.concat(parts, ", ")
end

-- Rebuild a blueprint from a scenario document, the inverse of M.to_scenario.
-- Only grid rooms (256 x 160, 8-pixel aligned, editor materials and entities) convert;
-- otherwise returns nil and a reason.
function M.from_scenario(scenario)
    local W, H, C = M.width, M.height, M.cell
    local r = scenario.room
    if not r or r.width ~= W * C or r.height ~= H * C then
        return nil, "room must be " .. W * C .. " x " .. H * C .. " pixels"
    end
    local materials, kinds = {}, {}
    for i, name in ipairs(M.materials) do materials[name] = i end
    for i, entity in ipairs(M.entities) do kinds[entity.path] = i end

    local room = {tiles = {}, objects = {}, objective = 1, time = 1, name = "my_room"}
    for i = 1, W * H do room.tiles[i] = 2 end -- the compiler fills unset pixels with rock
    for _, tile in ipairs(r.tiles or {}) do
        local material = materials[tile.material]
        if not material then return nil, "unsupported material " .. tostring(tile.material) end
        local rect = tile.rect
        for k = 1, 4 do
            if rect[k] % C ~= 0 then return nil, "tile rect is not aligned to the 8-pixel grid" end
        end
        for y = math.max(0, rect[2] / C), math.min(H, rect[4] / C) - 1 do
            for x = math.max(0, rect[1] / C), math.min(W, rect[3] / C) - 1 do
                room.tiles[idx(x, y)] = material
            end
        end
    end

    local function cell_of(x, y)
        local cx, cy = math.floor(x / C), math.floor(y / C)
        if cx < 0 or cx >= W or cy < 0 or cy >= H then return nil end
        return idx(cx, cy)
    end
    room.spawn = cell_of(r.spawns.player.x, r.spawns.player.y)
    if not room.spawn then return nil, "player spawn is outside the room" end
    for _, entity in ipairs(r.spawns.entities or {}) do
        local kind = kinds[entity.entity]
        if not kind then return nil, "unsupported entity " .. tostring(entity.entity) end
        local index = cell_of(entity.x, entity.y)
        if not index then return nil, "entity is outside the room" end
        room.objects[index] = kind
    end

    local condition = (scenario.termination.success_conditions or {})[1] or {}
    local objective_ids = {reach_region = 1, kill_tag = 2, collect_gold = 3, survive_steps = 4}
    room.objective = objective_ids[condition.type] or 1
    if room.objective == 1 then
        local rect = condition.rect
        if not rect then return nil, "reach_region needs a rect" end
        room.goal = {x0 = math.floor(rect[1] / C), y0 = math.floor(rect[2] / C),
            x1 = math.ceil(rect[3] / C) - 1, y1 = math.ceil(rect[4] / C) - 1}
    end
    local best, seconds = 1, scenario.termination.max_steps / 60
    for i, limit in ipairs(M.time_limits) do
        if math.abs(limit - seconds) < math.abs(M.time_limits[best] - seconds) then best = i end
    end
    room.time = best
    local id = scenario.id
    if type(id) == "string" and #id <= 32 and string.match(id, "^[a-z][a-z0-9_]*$") then room.name = id end
    return room
end
