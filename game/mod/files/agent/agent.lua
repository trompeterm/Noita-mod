NoitaAgent = {}
local A = NoitaAgent
local bit = bit

dofile_once("data/scripts/status_effects/status_list.lua")
dofile_once("mods/noita_rl/files/agent/spells.lua")

A.VERSION = 17
A.AIM_RADII = {32, 96, 192}
A.QUICK_SLOTS = 4
A.WAND_SPELLS = 6
A.MAX_CASTS = 20
A.PATCH = 5
A.MAP = 32
A.MAP_CELL = 8
A.CELL = 2
A.COLS = 96
A.ORIGIN_X, A.ORIGIN_Y = 1, 1
A.RAYS = 16
A.RAY_RANGE = 512
A.TARGET_RANGE = 160
A.ENEMY_SLOTS = 8
A.PROP_SLOTS = 8
A.SIGHT_RANGE = 256
A.FLASK_CAP = 1000
A.GOLD_SLOTS = 4
A.SHOT_SLOTS = 6
A.ITEM_SLOTS = 6
A.NO_POWERS = {0, 0, 0, 0, 0, 0}
A.BIG_BLAST = 20
A.FLY_LEAD = 20
A.HOLD_FRAMES = 30
A.PICK_RADIUS = 24
A.PIXEL = "mods/noita_rl/files/agent/pixel.png"

A.REASON = {none = 0, success = 1, died = 2, left_room = 3, timeout = 4, won = 5}

local KEY_DIGITS = {[98] = 0, [89] = 1, [90] = 2, [91] = 3, [92] = 4, [93] = 5, [94] = 6, [95] = 7, [96] = 8, [97] = 9}
local KEY_ENTER, KEY_PERIOD, KEY_MULTIPLY = 88, 99, 85

A.BUTTONS = {
    {name = "left", key = 4},
    {name = "right", key = 7},
    {name = "up", key = 26},
    {name = "down", key = 22},
    {name = "jump", key = 44},
    {name = "fire", key = 13},
    {name = "kick", key = 14},
    {name = "interact", key = 8},
    {name = "aim_left", key = 80}, {name = "aim_right", key = 79},
    {name = "aim_up", key = 82}, {name = "aim_down", key = 81},
    {name = "spray", key = 0}, {name = "throw", key = 0},
    {name = "slot_1", key = 0}, {name = "slot_2", key = 0},
    {name = "slot_3", key = 0}, {name = "slot_4", key = 0},
    {name = "load", key = 0},
}

local function clamp(v, lo, hi)
    if v ~= v then return 0 end
    if v < lo then return lo elseif v > hi then return hi end
    return v
end

local function round(v) return math.floor(v + 0.5) end

local Writer = {}
Writer.__index = Writer

local function writer() return setmetatable({bytes = {}}, Writer) end

function Writer:u8(v)
    table.insert(self.bytes, clamp(round(v), 0, 255))
end

function Writer:u16(v)
    v = clamp(round(v), 0, 65535)
    self:u8(v % 256); self:u8(math.floor(v / 256))
end

function Writer:i16(v)
    v = clamp(round(v), -32768, 32767)
    if v < 0 then v = v + 65536 end
    self:u16(v)
end

function Writer:u32(v)
    v = clamp(round(v), 0, 4294967295)
    for _ = 1, 4 do self:u8(v % 256); v = math.floor(v / 256) end
end

function Writer:i32(v)
    v = clamp(round(v), -2147483648, 2147483647)
    if v < 0 then v = v + 4294967296 end
    self:u32(v)
end

function A.checksum(bytes, count)
    local value = 0
    for i = 1, count, 4 do
        local word = (bytes[i] or 0) + (bytes[i + 1] or 0) * 256 + (bytes[i + 2] or 0) * 65536
            + (bytes[i + 3] or 0) * 16777216
        value = bit.bxor(value, word)
    end
    if value < 0 then value = value + 4294967296 end
    return value
end

local function put_powers(w, powers)
    w:u16(powers[1] * 100); w:u8(powers[2]); w:u8(powers[3]); w:u16(powers[4]); w:u8(powers[5])
end

function A.pack(s)
    local w = writer()
    w:u8(78); w:u8(82); w:u8(A.VERSION)
    w:u16(0)
    w:u32(s.frame); w:u32(s.episode); w:u8(s.cmd_seq % 256)
    w:u8(s.room_index); w:u8(s.room_count); w:u16(s.attempt); w:u8(s.objective)
    w:u8(s.terminal and 1 or 0); w:u8(s.reason)
    w:u32(s.steps); w:u32(s.max_steps)
    w:i32(s.reward * 1000); w:i32(s.episode_return * 1000)
    w:i32(s.x * 10); w:i32(s.y * 10); w:i16(s.vx * 10); w:i16(s.vy * 10)
    w:u16(s.hp * 100); w:u16(s.max_hp * 100); w:u32(s.gold)
    local flags = (s.on_ground and 1 or 0) + (s.has_goal and 2 or 0) + (s.in_goal and 4 or 0)
        + (s.overlay and 8 or 0)
    w:u8(flags)
    w:u32(s.buttons or 0); w:i16((s.aim_x or 0) * 1000); w:i16((s.aim_y or 0) * 1000)
    w:u16(s.mana); w:u16(s.mana_max)
    w:i16(s.goal_dx * 10); w:i16(s.goal_dy * 10); w:u16(s.goal_dist * 10)
    w:u8(s.enemies_alive); w:u8(s.gold_left)
    w:u8(s.held_slot or 0); w:u8(s.held_kind or 0); w:u16(s.stains or 0)
    for i = 1, A.PATCH * A.PATCH do w:u8((s.materials or {})[i] or 1) end
    for i = 1, A.ENEMY_SLOTS do
        local e = s.enemies[i]
        w:i16(e and e.dx * 10 or 0); w:i16(e and e.dy * 10 or 0); w:u16(e and e.hp * 100 or 0)
    end
    for i = 1, A.GOLD_SLOTS do
        local g = s.golds[i]
        w:i16(g and g.dx * 10 or 0); w:i16(g and g.dy * 10 or 0)
    end
    w:u8(A.RAYS)
    for i = 1, A.RAYS do w:u16(s.rays[i] * 10) end
    for i = 1, A.RAYS do w:u16(s.liquid_rays[i] * 10) end
    w:u8(s.air * 255); w:u8(s.flight * 255)
    w:u8(s.echo_aim_bin or 0)
    w:u8(s.echo_aim_r or 0)
    w:u8(s.in_workshop and 1 or 0)
    w:u16(s.depth or 0)
    w:u16(s.biome_id or 0)
    w:u8(s.shop_legal or 0)
    for i = 1, A.QUICK_SLOTS do w:u8((s.quick_kinds or {})[i] or 0) end
    for i = 1, A.WAND_SPELLS do w:u16((s.wand_spells or {})[i] or 0) end
    for i = 1, A.ENEMY_SLOTS do w:u8((s.enemy_kinds or {})[i] or 0) end
    w:u8(s.bag); w:u8(s.free_slots)
    w:u16(s.own_kills); w:u16(s.own_damage * 100)
    for i = 1, A.QUICK_SLOTS do put_powers(w, s.wands[i] or A.NO_POWERS) end
    w:u8(#s.shots)
    for i = 1, A.SHOT_SLOTS do
        local shot = s.shots[i] or {dx = 0, dy = 0, vx = 0, vy = 0, blast = 0, fuse = 0}
        w:i16(shot.dx * 10); w:i16(shot.dy * 10); w:i16(shot.vx); w:i16(shot.vy); w:u8(shot.blast)
        w:u8(shot.fuse); w:u8(shot.own and 1 or 0)
    end
    w:u8(#s.items)
    for i = 1, A.ITEM_SLOTS do
        local item = s.items[i] or {dx = 0, dy = 0, kind = 0, price = 0, powers = A.NO_POWERS}
        w:i16(item.dx * 10); w:i16(item.dy * 10); w:u8(item.kind); w:u16(item.price)
        put_powers(w, item.powers)
    end
    for i = 1, A.MAP * A.MAP do w:u8(s.map[i]) end
    for i = 1, A.QUICK_SLOTS do w:u8((s.wands[i] or A.NO_POWERS)[6]) end
    w:u16(s.flask_material or 0); w:u16(s.flask_fill or 0)
    for i = 1, A.QUICK_SLOTS do w:u8((s.wand_wait or {})[i] or 0) end
    w:u8(s.statuses or 0)
    local portal = s.portal
    w:i16(portal and portal.dx * 10 or 0); w:i16(portal and portal.dy * 10 or 0)
    w:u8(portal and 1 or 0)
    w:u8(#(s.props or {}))
    for i = 1, A.PROP_SLOTS do
        local prop = (s.props or {})[i] or {dx = 0, dy = 0, kind = 0}
        w:i16(prop.dx * 10); w:i16(prop.dy * 10); w:u8(prop.kind)
    end
    local length = #w.bytes
    w.bytes[4], w.bytes[5] = length % 256, math.floor(length / 256)
    w:u32(A.checksum(w.bytes, length))
    while #w.bytes % 3 ~= 0 do w:u8(0) end
    return w.bytes
end

local function first(entity, kind)
    return EntityGetFirstComponentIncludingDisabled(entity, kind)
end

local function entity_hp(entity)
    local damage = first(entity, "DamageModelComponent")
    if damage then return ComponentGetValue2(damage, "hp") or 0, ComponentGetValue2(damage, "max_hp") or 0 end
    return 0, 0
end

function A.ray_direction(i)
    local angle = (i - 1) * 2 * math.pi / A.RAYS
    return math.cos(angle), math.sin(angle)
end

local function cast(fn, x, y, dx, dy)
    local ex, ey = x + dx * A.RAY_RANGE, y + dy * A.RAY_RANGE
    local hit, hx, hy = fn(x, y, ex, ey)
    if not hit then return A.RAY_RANGE end
    return math.min(A.RAY_RANGE, math.sqrt((hx - x) ^ 2 + (hy - y) ^ 2))
end

local function named_child(player, name)
    for _, child in ipairs(EntityGetAllChildren(player) or {}) do
        if EntityGetName(child) == name then return child end
    end
    return nil
end

local function quick_inventory(player) return named_child(player, "inventory_quick") end

local function item_kind(entity)
    if not entity or entity == 0 then return 0 end
    if EntityHasTag(entity, "potion") then return 2 end
    if first(entity, "AbilityComponent") then return 1 end
    return 3
end

local function item_slot(entity)
    local item = first(entity, "ItemComponent")
    return item and (ComponentGetValue2(item, "inventory_slot")) or 0
end

local function quick_items(quick)
    local items = EntityGetAllChildren(quick) or {}
    table.sort(items, function(a, b)
        local ka, kb = item_kind(a), item_kind(b)
        if ka ~= kb then return ka < kb end
        local sa, sb = item_slot(a), item_slot(b)
        if sa == sb then return a < b end
        return sa < sb
    end)
    return items
end

function A.held_state(player)
    local inventory = first(player, "Inventory2Component")
    local quick = quick_inventory(player)
    if not inventory or not quick then return 0, 0 end
    local active = ComponentGetValue2(inventory, "mActiveItem") or 0
    local items = quick_items(quick)
    local slot = 0
    for i, ent in ipairs(items) do
        if ent == active then slot = i; break end
    end
    return slot, item_kind(active)
end

function A.select_slot(player, slot)
    local inventory = first(player, "Inventory2Component")
    local quick = quick_inventory(player)
    if not inventory or not quick or not slot then return end
    local items = quick_items(quick)
    local ent = items[slot]
    if ent and ent ~= ComponentGetValue2(inventory, "mActiveItem") then
        ComponentSetValue2(inventory, "mSavedActiveItemIndex", slot - 1)
        ComponentSetValue2(inventory, "mInitialized", false)
        ComponentSetValue2(inventory, "mForceRefresh", true)
    end
end

local STAINS = {WET = 1, OILED = 2, RADIOACTIVE = 4}
local ON_FIRE = 8
local FACT_STAINS = {POISON = 1, SLIMY = 2}
local FACT_EFFECTS = {
    {1, "POISON"},
    {4, "POLYMORPH"}, {4, "POLYMORPH_RANDOM"}, {4, "POLYMORPH_UNSTABLE"},
    {8, "ELECTROCUTION"},
    {16, "FROZEN"},
    {32, "PROTECTION_ALL"}, {32, "PROTECTION_FIRE"}, {32, "PROTECTION_RADIOACTIVITY"},
    {32, "PROTECTION_EXPLOSION"}, {32, "PROTECTION_MELEE"}, {32, "PROTECTION_ELECTRICITY"},
    {32, "PROTECTION_POLYMORPH"}, {32, "PROTECTION_FREEZE"}, {32, "PROTECTION_PROJECTILE"},
}

function A.stain_flags(player)
    local flags = 0
    local damage = first(player, "DamageModelComponent")
    if damage and ComponentGetValue2(damage, "is_on_fire") then flags = ON_FIRE end
    local status = first(player, "StatusEffectDataComponent")
    if not status then return flags end
    local amounts = ComponentGetValue2(status, "stain_effects")
    for i, effect in ipairs(status_effects) do
        local bit = STAINS[effect.id]
        if bit and (amounts[i + 1] or 0) > 0 then flags = flags + bit end
    end
    return flags
end

function A.fact_status(player)
    local flags = 0
    local status = first(player, "StatusEffectDataComponent")
    if status then
        local amounts = ComponentGetValue2(status, "stain_effects")
        for i, effect in ipairs(status_effects) do
            local bitflag = FACT_STAINS[effect.id]
            if bitflag and (amounts[i + 1] or 0) > 0 then flags = flags + bitflag end
        end
    end
    for _, pair in ipairs(FACT_EFFECTS) do
        if GameGetGameEffectCount(player, pair[2]) > 0 then
            flags = bit.bor(flags, pair[1])
        end
    end
    return flags
end

function A.flask_state(player)
    local quick = quick_inventory(player)
    if not quick then return 0, 0 end
    for _, item in ipairs(quick_items(quick)) do
        if item_kind(item) == 2 then
            local fill = 0
            local inv = first(item, "MaterialInventoryComponent")
            local counts = inv and ComponentGetValue2(inv, "count_per_material_type")
            if type(counts) == "table" then
                for _, n in pairs(counts) do fill = fill + (n or 0) end
            end
            return GetMaterialInventoryMainMaterial(item) or 0, math.min(fill, A.FLASK_CAP)
        end
    end
    return 0, 0
end

function A.wand_waits(player)
    local waits, frame = {}, GameGetFrameNum()
    local quick = quick_inventory(player)
    local items = quick and quick_items(quick) or {}
    for i = 1, A.QUICK_SLOTS do
        local item = items[i]
        local ability = item and item_kind(item) == 1 and first(item, "AbilityComponent")
        local ready = 0
        if ability then
            ready = math.max(
                ComponentGetValue2(ability, "mNextFrameUsable") or 0,
                ComponentGetValue2(ability, "mReloadNextFrameUsable") or 0
            )
        end
        waits[i] = math.max(0, math.min(255, ready - frame))
    end
    return waits
end

local function seen(cx, cy, ex, ey)
    return not RaytraceSurfaces(cx, cy, ex, ey)
end

local function portal_file(file)
    return string.find(file, "teleport_liquid_powered", 1, true)
        or string.find(file, "teleport_boss_arena", 1, true)
end

function A.live_portal(player)
    local wx, wy = EntityGetTransform(player)
    local cx, cy, best = wx, wy - 4, nil
    for _, ent in ipairs(EntityGetInRadius(wx, wy, A.SIGHT_RANGE) or {}) do
        local file = EntityGetFilename(ent) or ""
        if portal_file(file) then
            local ex, ey = EntityGetTransform(ent)
            if seen(cx, cy, ex, ey) then
                local dx, dy = ex - wx, ey - wy
                local dist = math.sqrt(dx * dx + dy * dy)
                if not best or dist < best.dist then best = {dx = dx, dy = dy, dist = dist} end
            end
        end
    end
    return best
end

local function prop_kind(file)
    local explosive = string.find(file, "barrel", 1, true) or string.find(file, "explosive", 1, true)
        or string.find(file, "propane", 1, true)
    local burning = string.find(file, "lantern", 1, true) or string.find(file, "barrel", 1, true)
    return (explosive and 1 or 0) + (burning and 2 or 0)
end

function A.live_props(player)
    local wx, wy = EntityGetTransform(player)
    local cx, cy, props = wx, wy - 4, {}
    for _, ent in ipairs(EntityGetInRadius(wx, wy, A.SIGHT_RANGE) or {}) do
        local kind = prop_kind(EntityGetFilename(ent) or "")
        if kind ~= 0 then
            local ex, ey = EntityGetTransform(ent)
            if seen(cx, cy, ex, ey) then
                local dx, dy = ex - wx, ey - wy
                table.insert(props, {dx = dx, dy = dy, kind = kind, dist = math.sqrt(dx * dx + dy * dy)})
            end
        end
    end
    table.sort(props, function(a, b) return a.dist < b.dist end)
    local out = {}
    for i = 1, math.min(A.PROP_SLOTS, #props) do out[i] = props[i] end
    return out
end

function A.air(player)
    local damage = first(player, "DamageModelComponent")
    if not damage then return 1 end
    return ComponentGetValue2(damage, "air_in_lungs") / ComponentGetValue2(damage, "air_in_lungs_max")
end

function A.material_patch(wx, wy)
    local out, half, span = {}, math.floor(A.PATCH / 2), 16
    for dy = -half, half do
        for dx = -half, half do
            local x, y = wx + dx * span, wy + dy * span
            local solid = RaytraceSurfaces(x, y - 4, x, y + 4)
            if solid then
                out[#out + 1] = 2
            else
                local liquid = RaytraceSurfacesAndLiquiform(x, y - 4, x, y + 4)
                out[#out + 1] = liquid and 5 or 1
            end
        end
    end
    return out
end

function A.terrain_map(player, wx, wy)
    dofile_once("mods/noita_rl/files/agent/materials.lua")
    NoitaMaterials.learn_harm(player)
    return NoitaMaterials.map(wx, wy, A.MAP, A.MAP_CELL)
end

local function spell_vocab(action_id)
    local h = 0
    for i = 1, #action_id do h = (h * 31 + string.byte(action_id, i)) % 512 end
    return h + 1
end

function A.wand_spells(player)
    local inventory = first(player, "Inventory2Component")
    local wand = inventory and ComponentGetValue2(inventory, "mActiveItem")
    local out = {}
    if not wand or wand == 0 then return out end
    for _, card in ipairs(EntityGetAllChildren(wand) or {}) do
        local spell = #out < A.WAND_SPELLS and first(card, "ItemActionComponent")
        if spell then out[#out + 1] = spell_vocab(ComponentGetValue2(spell, "action_id") or "") end
    end
    return out
end

function A.quick_kinds(player)
    local quick = quick_inventory(player)
    local out = {}
    if not quick then return out end
    local items = quick_items(quick)
    for i = 1, A.QUICK_SLOTS do
        out[i] = item_kind(items[i])
    end
    return out
end

local function card_powers(card, mana)
    local action, item = first(card, "ItemActionComponent"), first(card, "ItemComponent")
    local spell = action and NOITA_RL_SPELLS[ComponentGetValue2(action, "action_id") or ""]
    local uses = item and ComponentGetValue2(item, "uses_remaining") or -1
    if not spell or uses == 0 then return A.NO_POWERS end
    local casts = spell[5] > 0 and math.floor(mana / spell[5]) or A.MAX_CASTS
    if uses > 0 then casts = math.min(casts, uses) end
    return {spell[1], spell[2], spell[3], spell[4], math.min(casts, A.MAX_CASTS), spell[6]}
end

local function wand_powers(wand)
    local ability = first(wand, "AbilityComponent")
    local mana = ability and ComponentGetValue2(ability, "mana") or 0
    local best = {0, 0, 0, 0, 0, 0}
    for _, card in ipairs(EntityGetAllChildren(wand) or {}) do
        for i, power in ipairs(card_powers(card, mana)) do best[i] = math.max(best[i], power) end
    end
    return best
end

function A.bag(player)
    local bag = named_child(player, "inventory_full")
    return bag and EntityGetAllChildren(bag) or {}
end

function A.wand_count(player)
    local count = 0
    for _, kind in ipairs(A.quick_kinds(player)) do count = count + (kind == 1 and 1 or 0) end
    return count
end

local function in_shop(player)
    local x, y = EntityGetTransform(player)
    for _, shop in ipairs(EntityGetWithTag("workshop") or {}) do
        local box, sx, sy = first(shop, "HitboxComponent"), EntityGetTransform(shop)
        if box and x >= sx + ComponentGetValue2(box, "aabb_min_x") and x <= sx + ComponentGetValue2(box, "aabb_max_x")
            and y >= sy + ComponentGetValue2(box, "aabb_min_y") and y <= sy + ComponentGetValue2(box, "aabb_max_y") then
            return true
        end
    end
    return false
end

local function held_wand(player)
    local inventory = first(player, "Inventory2Component")
    local held = inventory and ComponentGetValue2(inventory, "mActiveItem") or 0
    return item_kind(held) == 1 and held or nil, inventory
end

function A.free_slots(player)
    local wand = held_wand(player)
    if not wand or not in_shop(player) then return 0 end
    local free = ComponentObjectGetValue2(first(wand, "AbilityComponent"), "gun_config", "deck_capacity")
    for _, card in ipairs(EntityGetAllChildren(wand) or {}) do
        if first(card, "ItemActionComponent") then free = free - 1 end
    end
    return math.max(0, free)
end

function A.load_spell(player)
    local card = A.bag(player)[1]
    if not card or A.free_slots(player) == 0 then return end
    local wand, inventory = held_wand(player)
    local slot = 0
    for _, other in ipairs(EntityGetAllChildren(wand) or {}) do
        local item = first(other, "ItemComponent")
        if item then slot = math.max(slot, (ComponentGetValue2(item, "inventory_slot")) + 1) end
    end
    EntityRemoveFromParent(card)
    EntityAddChild(wand, card)
    ComponentSetValue2(first(card, "ItemComponent"), "inventory_slot", slot, 0)
    ComponentSetValue2(inventory, "mForceRefresh", true)
    ComponentSetValue2(inventory, "mActualActiveItem", 0)
end

function A.wands(player)
    local quick = quick_inventory(player)
    local out = {}
    if not quick then return out end
    for i, item in ipairs(quick_items(quick)) do
        if item_kind(item) == 1 then out[i] = wand_powers(item) end
    end
    return out
end

local ENEMY_MELEE, ENEMY_RANGED, ENEMY_IN_SIGHT = 1, 2, 4

local function enemy_kind(entity)
    local animal = first(entity, "AnimalAIComponent")
    return animal and ComponentGetValue2(animal, "attack_ranged_enabled") and ENEMY_RANGED or ENEMY_MELEE
end

function A.live_targets(player, radius)
    local wx, wy = EntityGetTransform(player)
    local enemies, golds = {}, {}
    for _, ent in ipairs(EntityGetInRadiusWithTag(wx, wy, radius, "enemy") or {}) do
        if ent ~= player and EntityGetIsAlive(ent) and EntityGetRootEntity(ent) ~= player then
            local ex, ey = EntityGetTransform(ent)
            local entry = {entity = ent, dx = ex - wx, dy = ey - wy, kind = enemy_kind(ent)}
            entry.dist = math.sqrt(entry.dx ^ 2 + entry.dy ^ 2)
            entry.hp = entity_hp(ent)
            table.insert(enemies, entry)
        end
    end
    for _, ent in ipairs(EntityGetInRadiusWithTag(wx, wy, radius, "gold_nugget") or {}) do
        local ex, ey = EntityGetTransform(ent)
        local entry = {dx = ex - wx, dy = ey - wy, kind = 3}
        entry.dist = math.sqrt(entry.dx ^ 2 + entry.dy ^ 2)
        table.insert(golds, entry)
    end
    return enemies, golds
end

local function active_wand_mana(player)
    local inventory = first(player, "Inventory2Component")
    local wand = inventory and ComponentGetValue2(inventory, "mActiveItem")
    if not wand or wand == 0 then return 0, 0 end
    local ability = first(wand, "AbilityComponent")
    if not ability then return 0, 0 end
    return ComponentGetValue2(ability, "mana") or 0, ComponentGetValue2(ability, "mana_max") or 0
end

local function nearest(list, count)
    table.sort(list, function(a, b) return a.dist < b.dist end)
    local out = {}
    for i = 1, math.min(count, #list) do out[i] = list[i] end
    return out
end

function A.live_shots(player)
    local wx, wy = EntityGetTransform(player)
    local shots = {}
    for _, ent in ipairs(EntityGetInRadiusWithTag(wx, wy, A.TARGET_RANGE, "projectile") or {}) do
        local projectile, velocity = first(ent, "ProjectileComponent"), first(ent, "VelocityComponent")
        local blast = projectile and ComponentObjectGetValue2(projectile, "config_explosion", "explosion_radius") or 0
        local own = projectile and ComponentGetValue2(projectile, "mWhoShot") == player
        if projectile and velocity and (not own or blast >= A.BIG_BLAST) then
            local x, y = EntityGetTransform(ent)
            local vx, vy = ComponentGetValue2(velocity, "mVelocity")
            local dx, dy = x - wx, y - wy
            local fuse = ComponentGetValue2(projectile, "lifetime")
            table.insert(shots, {dx = dx, dy = dy, vx = vx, vy = vy, blast = blast, own = own,
                fuse = fuse < 0 and 255 or math.min(fuse, 255), dist = math.sqrt(dx ^ 2 + dy ^ 2)})
        end
    end
    return nearest(shots, A.SHOT_SLOTS)
end

local ITEM_KINDS = {wand = 0, potion = 1, perk = 2, card_action = 3, item_pickup = 5}

function A.ground_items(player)
    local wx, wy = EntityGetTransform(player)
    local items, seen = {}, {}
    local _, mana_max = active_wand_mana(player)
    for _, tag in ipairs({"wand", "potion", "perk", "card_action", "item_pickup"}) do
        for _, ent in ipairs(EntityGetInRadiusWithTag(wx, wy, A.TARGET_RANGE, tag) or {}) do
            local item = first(ent, "ItemComponent")
            if item and not seen[ent] and EntityGetRootEntity(ent) == ent and not EntityHasTag(ent, "gold_nugget") then
                seen[ent] = true
                local x, y = EntityGetTransform(ent)
                local dx, dy = x - wx, y - wy
                local cost = first(ent, "ItemCostComponent")
                local heals = tag == "item_pickup" and string.find(EntityGetFilename(ent), "/heart", 1, true)
                table.insert(items, {
                    dx = dx, dy = dy, dist = math.sqrt(dx ^ 2 + dy ^ 2),
                    kind = heals and 4 or ITEM_KINDS[tag],
                    price = cost and ComponentGetValue2(cost, "cost") or 0,
                    powers = tag == "wand" and wand_powers(ent) or card_powers(ent, mana_max),
                })
            end
        end
    end
    return nearest(items, A.ITEM_SLOTS)
end

function A.sense(ctx)
    local M, player, room = ctx.model, ctx.player, ctx.room
    local wx, wy = EntityGetTransform(player)

    local cx, cy = wx, wy - 4
    local rx, ry = M.reported_position(room, wx - ctx.ox, wy - ctx.oy)
    local s = {x = rx, y = ry, vx = 0, vy = 0, on_ground = false, flight = 0}
    local character = first(player, "CharacterDataComponent")
    if character then
        s.vx, s.vy = ComponentGetValue2(character, "mVelocity")
        s.vx, s.vy = s.vx or 0, s.vy or 0
        s.on_ground = ComponentGetValue2(character, "is_on_ground") and true or false
        s.flight = ComponentGetValue2(character, "mFlyingTimeLeft") / ComponentGetValue2(character, "fly_time_max")
    end
    s.hp, s.max_hp = entity_hp(player)
    local wallet = first(player, "WalletComponent")
    s.gold = wallet and ComponentGetValue2(wallet, "money") or 0
    s.mana, s.mana_max = active_wand_mana(player)

    s.has_goal = room.goal ~= nil
    s.in_goal = s.has_goal and M.in_goal_world(room, ctx.ox, ctx.oy, wx, wy) or false
    s.goal_dx, s.goal_dy, s.goal_dist = 0, 0, 0
    if s.has_goal then
        local r = M.goal_rect(room)
        local gx = ctx.ox + (r[1] + r[3]) / 2
        local gy = ctx.oy + (r[2] + r[4]) / 2
        s.goal_dx, s.goal_dy = gx - wx, gy - wy
        s.goal_dist = math.sqrt(s.goal_dx ^ 2 + s.goal_dy ^ 2)
    end

    local enemies, golds = A.live_targets(player, A.TARGET_RANGE)
    s.enemies_alive, s.gold_left = #enemies, #golds
    s.enemies, s.golds = nearest(enemies, A.ENEMY_SLOTS), nearest(golds, A.GOLD_SLOTS)
    s.shots, s.items = A.live_shots(player), A.ground_items(player)
    s.enemy_kinds = {}
    for i = 1, math.min(A.ENEMY_SLOTS, #s.enemies) do
        local ex, ey = EntityGetFirstHitboxCenter(s.enemies[i].entity)
        local hidden = not ex or RaytraceSurfaces(cx, cy, ex, ey)
        s.enemy_kinds[i] = s.enemies[i].kind + (hidden and 0 or ENEMY_IN_SIGHT)
    end

    s.rays, s.liquid_rays = {}, {}
    for i = 1, A.RAYS do
        local dx, dy = A.ray_direction(i)
        s.rays[i] = cast(RaytraceSurfaces, cx, cy, dx, dy)
        s.liquid_rays[i] = cast(RaytraceSurfacesAndLiquiform, cx, cy, dx, dy)
    end
    s.held_slot, s.held_kind = A.held_state(player)
    s.stains = A.stain_flags(player)
    s.flask_material, s.flask_fill = A.flask_state(player)
    s.wand_wait = A.wand_waits(player)
    s.statuses = A.fact_status(player)
    s.portal = A.live_portal(player)
    s.props = A.live_props(player)
    s.air = A.air(player)
    s.materials = A.material_patch(wx, wy)
    s.map = A.terrain_map(player, wx, wy)
    s.quick_kinds = A.quick_kinds(player)
    s.wand_spells = A.wand_spells(player)
    s.wands = A.wands(player)
    s.bag, s.free_slots = #A.bag(player), A.free_slots(player)
    local world = ModSettingGet("noita_rl.world") or "skills"
    if world == "mines" or world == "benchmark" then
        s.depth = wy < 0 and 0 or (1 + math.max(0, math.floor(wy / 512)))
    else
        s.depth = math.max(0, math.floor(wy / 512))
    end
    s.biome_id = M.biome_id(BiomeMapGetName(wx, wy))
    s.in_workshop = ctx.in_workshop == true
    s.shop_legal = ctx.shop_legal or 0
    s.echo_aim_bin = ctx.echo_aim_bin or 0
    s.echo_aim_r = ctx.echo_aim_r or 0
    return s
end

function A.read_buttons(from_mask)
    local held, mask = {}, 0
    for i, button in ipairs(A.BUTTONS) do
        local down
        if from_mask then down = math.floor(from_mask / 2 ^ (i - 1)) % 2 == 1
        else down = InputIsKeyDown(button.key) end
        if down then
            held[button.name] = true
            mask = mask + 2 ^ (i - 1)
        end
    end
    return held, mask
end

function A.aim(held, state)
    local x = (held.aim_right and 1 or 0) - (held.aim_left and 1 or 0)
    local y = (held.aim_down and 1 or 0) - (held.aim_up and 1 or 0)
    if x == 0 and y == 0 then
        if held.right then state.facing = 1 elseif held.left then state.facing = -1 end
        x = state.facing or 1
    end
    local length = math.sqrt(x * x + y * y)
    return x / length, y / length
end

local PRESS_FRAME = {
    fire = "mButtonFrameFire", jump = "mButtonFrameJump", kick = "mButtonFrameKick",
    throw = "mButtonFrameThrow", spray = "mButtonFrameRightClick", interact = "mButtonFrameInteract",
}

function A.polar_aim(aim_bin, aim_r)
    local theta = (aim_bin % 24) * math.pi / 12
    local r = A.AIM_RADII[(aim_r % 3) + 1] or A.AIM_RADII[2]
    return math.cos(theta), math.sin(theta), r
end

local function pay(player, wand)
    local cost, wallet = first(wand, "ItemCostComponent"), first(player, "WalletComponent")
    if not cost then return true end
    local left = ComponentGetValue2(wallet, "money") - ComponentGetValue2(cost, "cost")
    if left < 0 then return false end
    ComponentSetValue2(wallet, "money", left)
    for _, part in ipairs(EntityGetAllComponents(wand)) do
        if ComponentHasTag(part, "shop_cost") then EntityRemoveComponent(wand, part) end
    end
    return true
end

local function drop_wand(player, wand)
    local x, y = EntityGetTransform(player)
    EntityRemoveFromParent(wand)
    EntitySetComponentsWithTagEnabled(wand, "enabled_in_hand", false)
    EntitySetComponentsWithTagEnabled(wand, "enabled_in_inventory", false)
    EntitySetComponentsWithTagEnabled(wand, "enabled_in_world", true)
    EntitySetTransform(wand, x, y)
end

function A.take_wand(player)
    local x, y = EntityGetTransform(player)
    for _, wand in ipairs(EntityGetInRadiusWithTag(x, y, A.PICK_RADIUS, "wand") or {}) do
        if EntityGetRootEntity(wand) == wand then
            local full, held = A.wand_count(player) >= A.QUICK_SLOTS, held_wand(player)
            if (held or not full) and pay(player, wand) then
                if full then drop_wand(player, held) end
                GamePickUpInventoryItem(player, wand)
                for slot, item in ipairs(full and quick_items(quick_inventory(player)) or {}) do
                    if item == wand then A.select_slot(player, slot) end
                end
            end
            return true
        end
    end
    return false
end

function A.apply_controls(player, controls, state, from_mask, aim_bin, aim_r)
    local held, mask = A.read_buttons(from_mask)
    aim_bin, aim_r = aim_bin or 0, aim_r or 0
    if held.slot_1 then A.select_slot(player, 1)
    elseif held.slot_2 then A.select_slot(player, 2)
    elseif held.slot_3 then A.select_slot(player, 3)
    elseif held.slot_4 then A.select_slot(player, 4) end
    local panel = EntityGetFirstComponentIncludingDisabled(player, "InventoryGuiComponent")
    if panel then ComponentSetValue2(panel, "mActive", false) end
    local press = GameGetFrameNum() + 1
    state.down = state.down or {}
    local function set(field, name, down)
        ComponentSetValue2(controls, field, down)
        local frame_field = PRESS_FRAME[name]
        if frame_field and down and not state.down[name] then ComponentSetValue2(controls, frame_field, press) end
        state.down[name] = down
    end
    set("mButtonDownLeft", "left", held.left == true)
    set("mButtonDownRight", "right", held.right == true)
    set("mButtonDownUp", "up", held.up == true)
    set("mButtonDownDown", "down", held.down == true)

    local rise = held.jump == true or held.up == true
    set("mButtonDownJump", "jump", rise)
    set("mButtonDownFly", "fly", rise)
    set("mButtonDownFire", "fire", held.fire == true)
    ComponentSetValue2(controls, "mButtonDownLeftClick", held.fire == true)
    if held.fire then
        ComponentSetValue2(controls, "mButtonFrameLeftClick", press)
        ComponentSetValue2(controls, "mButtonFrameFire", press)
        ComponentSetValue2(controls, "mButtonLastFrameFire", press - 2)
        ComponentSetValue2(controls, "mButtonDownDelayLineFire", 1)
    end
    set("mButtonDownKick", "kick", held.kick == true)
    if not held.interact then state.took = nil elseif state.took == nil then state.took = A.take_wand(player) end
    set("mButtonDownInteract", "interact", held.interact == true and not state.took)
    if held.load and not state.down.load then A.load_spell(player) end
    state.down.load = held.load
    set("mButtonDownRightClick", "spray", held.spray == true)
    set("mButtonDownThrow", "throw", held.throw == true)
    local ax, ay, radius = A.polar_aim(aim_bin, aim_r)
    if from_mask == nil then
        ax, ay = A.aim(held, state)
        radius = A.AIM_RADII[2]
    end
    local x, y = EntityGetTransform(player)

    ComponentSetValue2(controls, "mFlyingTargetY", rise and y - A.FLY_LEAD or y)
    ComponentSetValue2(controls, "mAimingVector", ax * radius, ay * radius)
    ComponentSetValue2(controls, "mAimingVectorNormalized", ax, ay)
    ComponentSetValue2(controls, "mAimingVectorNonZeroLatest", ax * radius, ay * radius)
    ComponentSetValue2(controls, "mMousePosition", x + ax * radius, y - 4 + ay * radius)
    return mask, ax, ay, aim_bin, aim_r
end

function A.release_controls(controls, state)
    for _, field in ipairs({"mButtonDownLeft", "mButtonDownRight", "mButtonDownUp", "mButtonDownDown",
        "mButtonDownJump", "mButtonDownFly", "mButtonDownFire", "mButtonDownKick", "mButtonDownInteract",
        "mButtonDownRightClick", "mButtonDownThrow", "mButtonDownLeftClick"}) do
        ComponentSetValue2(controls, field, false)
    end
    state.down = {}
end

function A.new_input() return {digits = ""} end

function A.read_commands(input)
    if InputIsKeyJustDown(KEY_MULTIPLY) then input.toggle_overlay = true end
    for key, digit in pairs(KEY_DIGITS) do
        if InputIsKeyJustDown(key) and #input.digits < 3 then input.digits = input.digits .. digit end
    end
    if InputIsKeyJustDown(KEY_PERIOD) then input.digits = ""; return {restart = true} end
    if InputIsKeyJustDown(KEY_ENTER) then
        local room = tonumber(input.digits)
        input.digits = ""
        return {room = room}
    end
    return nil
end

A.OBS_FILE, A.ACT_FILE = "noita_rl_obs.bin", "noita_rl_act.txt"

local function ms_sleeper()
    local ok, ffi = pcall(require, "ffi")
    if not ok then return nil end
    pcall(ffi.cdef, "void Sleep(unsigned long ms);")
    local loaded, kernel32 = pcall(ffi.load, "kernel32")
    if not loaded then return nil end
    return function(ms) kernel32.Sleep(ms) end
end

function A.open_channel(dir, sleep)
    if type(dir) ~= "string" or dir == "" or type(io) ~= "table" or not io.open then return nil end
    if string.sub(dir, -1) ~= "/" and string.sub(dir, -1) ~= "\\" then dir = dir .. "/" end
    sleep = sleep or ms_sleeper()
    if not sleep then return nil end
    return {dir = dir, obs = dir .. A.OBS_FILE, act = dir .. A.ACT_FILE, sleep = sleep, seq = 0, mask = 0,
            next_frame = nil, timeout_ms = 30 * 60 * 1000, lost = false}
end

local function read_action(ch)
    local file = io.open(ch.act, "rb")
    if not file then return nil end
    local line = file:read("*l")
    file:close()
    line = line and string.gsub(line, "\r", "") or ""
    local seq, mask, command, rep, aim_bin, aim_r, shop =
        string.match(line, "^(%d+) (%d+) (%-?%d+) (%d+) (%d+) (%d+) (%-?%d+)$")
    seq = tonumber(seq)
    if not seq or seq <= ch.seq then return nil end
    return {seq = seq, mask = tonumber(mask), command = tonumber(command), rep = math.max(1, tonumber(rep)),
        aim_bin = tonumber(aim_bin) or 0, aim_r = tonumber(aim_r) or 0, shop = tonumber(shop) or -1}
end

local function write_observation(ch, bytes)
    local seq, header = ch.seq, {78, 82, 67, 72}
    for _ = 1, 4 do table.insert(header, seq % 256); seq = math.floor(seq / 256) end
    local file = io.open(ch.obs, "wb")
    if not file then return end
    file:write(string.char(unpack(header)))

    for i = 1, #bytes, 128 do file:write(string.char(unpack(bytes, i, math.min(i + 127, #bytes)))) end
    file:close()
end

function A.due(ch, frame, ended_now)
    return ch.lost or ch.next_frame == nil or frame >= ch.next_frame or ended_now
end

function A.exchange(ch, bytes, frame)
    write_observation(ch, bytes)
    local action, waited = read_action(ch), 0
    while not action and not ch.lost do
        if waited >= ch.timeout_ms then ch.lost = true; break end
        ch.sleep(1)
        waited = waited + 1
        action = read_action(ch)
    end
    if not action then return nil end
    ch.lost = false
    ch.seq, ch.mask, ch.next_frame = action.seq, action.mask, frame + action.rep
    ch.aim_bin, ch.aim_r, ch.shop = action.aim_bin, action.aim_r, action.shop
    return action
end

function A.draw_strip(gui, bytes)
    local id = 3000
    for cell = 0, #bytes / 3 - 1 do
        local col, row = cell % A.COLS, math.floor(cell / A.COLS)
        local r, g, b = bytes[cell * 3 + 1], bytes[cell * 3 + 2], bytes[cell * 3 + 3]
        GuiZSetForNextWidget(gui, -1000)
        GuiColorSetForNextWidget(gui, r / 255, g / 255, b / 255, 1)
        GuiImage(gui, id + cell, A.ORIGIN_X + col * A.CELL, A.ORIGIN_Y + row * A.CELL, A.PIXEL, 1, A.CELL, A.CELL)
    end
    return A.ORIGIN_Y + math.ceil(#bytes / 3 / A.COLS) * A.CELL
end

local function to_gui(gui, wx, wy)
    local sw, sh = GuiGetScreenDimensions(gui)
    local cx, cy = GameGetCameraPos()
    local vw = tonumber(MagicNumbersGetValue("VIRTUAL_RESOLUTION_X")) or 427
    local vh = tonumber(MagicNumbersGetValue("VIRTUAL_RESOLUTION_Y")) or 242
    return (wx - cx) * sw / vw + sw / 2, (wy - cy) * sh / vh + sh / 2
end

local function dot(gui, id, wx, wy, r, g, b, size)
    local x, y = to_gui(gui, wx, wy)
    GuiColorSetForNextWidget(gui, r, g, b, 0.9)
    GuiImage(gui, id, x - size / 2, y - size / 2, A.PIXEL, 1, size, size)
end

function A.draw_overlay(gui, s, wx, wy, top, labels)
    local id = 5000
    local cx, cy = wx, wy - 4
    for i = 1, A.RAYS do
        local dx, dy = A.ray_direction(i)
        local d = s.rays[i]
        if d < A.RAY_RANGE then dot(gui, id + i, cx + dx * d, cy + dy * d, 1, 1, 0.2, 2) end
        local l = s.liquid_rays[i]
        if l < d - 1 then dot(gui, id + 20 + i, cx + dx * l, cy + dy * l, 0.2, 0.6, 1, 2) end
    end
    if s.has_goal then dot(gui, id + 40, wx + s.goal_dx, wy + s.goal_dy, 0.3, 1, 0.3, 4) end
    for i, e in ipairs(s.enemies) do dot(gui, id + 50 + i, wx + e.dx, wy + e.dy, 1, 0.25, 0.25, 4) end
    for i, g in ipairs(s.golds) do dot(gui, id + 60 + i, wx + g.dx, wy + g.dy, 1, 0.85, 0.2, 3) end

    local lines = {
        string.format("RL AGENT  room %d/%d %s  attempt %d  episode %d  %s",
            s.room_index, s.room_count, labels.room, s.attempt, s.episode, labels.objective),
        string.format("time %.1f / %.1f s   reward %+.3f   return %+.3f%s",
            s.steps / 60, s.max_steps / 60, s.reward, s.episode_return,
            s.terminal and ("   DONE: " .. labels.reason) or ""),
        string.format("pos %.0f,%.0f  vel %.0f,%.0f  %s  hp %.2f/%.2f  gold %d  mana %.0f/%.0f",
            s.x, s.y, s.vx, s.vy, s.on_ground and "ground" or "air", s.hp, s.max_hp, s.gold, s.mana, s.mana_max),
        string.format("goal %s  enemies %d  gold left %d   keys %s   [numpad: N Enter = room, . = restart, * = overlay]",
            s.has_goal and string.format("%.0f px (%+.0f,%+.0f)%s", s.goal_dist, s.goal_dx, s.goal_dy,
                s.in_goal and " IN" or "") or "none", s.enemies_alive, s.gold_left, labels.buttons or ""),
    }
    for i, line in ipairs(lines) do GuiText(gui, 4, top + 2 + (i - 1) * 10, line) end
end
