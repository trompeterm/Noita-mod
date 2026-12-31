NoitaMaterials = {}
local M = NoitaMaterials
local ffi = require("ffi")

local GAME_GLOBAL = 0x122374c
local GET_CELL = 0x89c2d0
local CELL_DATA_SIZE = 0x290
local LIQUID, GAS, SOLID, FIRE = 1, 2, 3, 4
local MAX_DURABILITY = 14
local TOUGH_HP = 20000
local VIEW_HALF_HEIGHT = 121

M.UNSEEN, M.AIR, M.FIRE, M.GAS, M.WATER, M.LIQUID, M.OIL, M.HARM, M.BURNING_LIQUID = 0, 1, 2, 3, 4, 5, 6, 7, 8
M.SOLID = 9

local RANK = {[M.AIR] = 0, [M.GAS] = 1, [M.WATER] = 2, [M.LIQUID] = 3, [M.OIL] = 4, [M.HARM] = 6}
local HARMFUL = {just_death = true, pus = true, material_darkness = true, material_confusion = true,
    magic_gas_polymorph = true, magic_gas_teleport = true, magic_liquid_teleportation = true,
    magic_liquid_unstable_teleportation = true}
local SAMPLES = {{2, 2}, {6, 2}, {2, 6}, {6, 6}}

local u32, i32, u8 = ffi.typeof("uint32_t*"), ffi.typeof("int32_t*"), ffi.typeof("uint8_t*")
local get_cell = ffi.cast("uint32_t* __thiscall (*)(void*, int, int)", GET_CELL)
local kinds, paths = {}, nil

local function ptr(address) return ffi.cast(u32, address)[0] end
local function int(address) return ffi.cast(i32, address)[0] end
local function flag(address) return ffi.cast(u8, address)[0] ~= 0 end

local function material_data(id)
    local factory = ptr(ptr(GAME_GLOBAL) + 0x18)
    return ptr(factory + 0x18) + id * CELL_DATA_SIZE
end

local function classify(id)
    local data = material_data(id)
    if int(data + 0x30) ~= id then error("noita_rl: material table layout does not match") end
    local cell_type, name = int(data + 0x38), CellFactory_GetName(id)
    local function tag(t) return CellFactory_HasTag(id, "[" .. t .. "]") end
    local harmful = HARMFUL[name] or flag(data + 0x24c) or flag(data + 0x24d) or flag(data + 0x24e)
        or tag("magic_polymorph") or tag("molten") or tag("molten_metal") or tag("fire_strong")
    local burnable = flag(data + 0x8e)
    if flag(data + 0x289) then return M.AIR end
    if cell_type == FIRE then return int(data + 0x9c) > 0 and M.FIRE or M.AIR end
    if cell_type == GAS then return (harmful or burnable) and M.GAS or M.AIR end
    if cell_type == SOLID or flag(data + 0x160) or flag(data + 0x162) then
        local durability = math.max(0, math.min(int(data + 0x104), MAX_DURABILITY))
        local tough = int(data + 0x158) >= TOUGH_HP and 3 or 0
        return M.SOLID + tough + (burnable and 1 or 0) + durability * 16
    end
    if cell_type ~= LIQUID then return M.AIR end
    if harmful then return M.HARM end
    if burnable then return M.OIL end
    if tag("water") and flag(data + 0x24f) then return M.WATER end
    return M.LIQUID
end

local function kind_of(id)
    local kind = kinds[id]
    if not kind then
        kind = classify(id)
        kinds[id] = kind
    end
    return kind
end

local function rank(kind)
    return RANK[kind] or 5
end

local function burning(kind)
    if kind == M.AIR or kind == M.GAS then return M.FIRE end
    if kind < M.SOLID then return M.BURNING_LIQUID end
    local durability, base = math.floor(kind / 16), kind % 16
    return (base >= M.SOLID + 3 and M.SOLID + 5 or M.SOLID + 2) + durability * 16
end

local function sample(chunks, x0, y0)
    local best, on_fire, blocker = M.AIR, false, 0
    for i = 1, #SAMPLES do
        local cell = get_cell(chunks, x0 + SAMPLES[i][1], y0 + SAMPLES[i][2])[0]
        if cell ~= 0 then
            local kind = kind_of(int(ptr(cell + 0x14) + 0x30))
            if kind == M.FIRE then
                on_fire = true
            elseif kind ~= M.AIR then
                if flag(cell + 0x10) then on_fire = true end
                if kind >= M.SOLID then blocker = blocker + 1 end
                if rank(kind) > rank(best) then best = kind end
            end
        end
    end
    return on_fire and burning(best) or best, blocker >= 2
end

local function sight_paths(size, cell)
    local out, eye_x, eye_y = {}, size / 2, size / 2 - 0.5
    for row = 0, size - 1 do
        for col = 0, size - 1 do
            local dx, dy = col + 0.5 - eye_x, row + 0.5 - eye_y
            local path = {}
            if math.abs((row + 0.5 - size / 2) * cell) <= VIEW_HALF_HEIGHT then
                local steps = math.ceil(math.max(math.abs(dx), math.abs(dy)))
                for s = 1, steps - 1 do
                    local c = math.floor(eye_x + dx * s / steps)
                    local r = math.floor(eye_y + dy * s / steps)
                    if r ~= row or c ~= col then path[#path + 1] = r * size + c + 1 end
                end
                out[row * size + col + 1] = path
            end
        end
    end
    return out
end

function M.learn_harm(player)
    if M.learned then return end
    local damage = EntityGetFirstComponentIncludingDisabled(player, "DamageModelComponent")
    if not damage then return end
    local names = ComponentGetValue2(damage, "materials_that_damage")
    local amounts = ComponentGetValue2(damage, "materials_how_much_damage")
    local list = {}
    for amount in string.gmatch(amounts, "[^,]+") do list[#list + 1] = tonumber(amount) end
    local i = 0
    for name in string.gmatch(names, "[^,]+") do
        i = i + 1
        if list[i] > 0 then HARMFUL[name] = true end
    end
    M.learned = true
end

function M.map(wx, wy, size, cell)
    paths = paths or sight_paths(size, cell)
    local world = ptr(ptr(ptr(GAME_GLOBAL) + 0xc) + 0x44)
    local chunks = ffi.cast("void*", world + 0x500)
    local left, top = math.floor(wx) - size / 2 * cell, math.floor(wy) - size / 2 * cell
    local out, blocks = {}, {}
    for row = 0, size - 1 do
        for col = 0, size - 1 do
            local i = row * size + col + 1
            if paths[i] then
                out[i], blocks[i] = sample(chunks, left + col * cell, top + row * cell)
            else
                out[i] = M.UNSEEN
            end
        end
    end
    for i = 1, size * size do
        local path = paths[i]
        if path then
            for s = 1, #path do
                if blocks[path[s]] then
                    out[i] = M.UNSEEN
                    break
                end
            end
        end
    end
    return out
end
