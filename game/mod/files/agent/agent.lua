NoitaAgent = {}
local A = NoitaAgent
local bit = bit

A.VERSION = 4
A.PATCH = 5
A.CELL = 2
A.COLS = 96
A.ORIGIN_X, A.ORIGIN_Y = 1, 1
A.RAYS = 16
A.RAY_RANGE = 160
A.ENEMY_SLOTS = 8
A.GOLD_SLOTS = 4
A.FLY_LEAD = 20
A.HOLD_FRAMES = 30
A.PIXEL = "mods/noita_rl/files/agent/pixel.png"

A.REASON = {none = 0, success = 1, died = 2, left_room = 3, timeout = 4}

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

function A.pack(s)
    local w = writer()
    w:u8(78); w:u8(82); w:u8(A.VERSION)
    w:u16(0)
    w:u32(s.frame); w:u32(s.episode); w:u8(s.cmd_seq % 256)
    w:u8(s.room_index); w:u8(s.room_count); w:u16(s.attempt); w:u8(s.objective)
    w:u8(s.terminal and 1 or 0); w:u8(s.reason)
    w:u32(s.steps); w:u32(s.max_steps)
    w:i32(s.reward * 1000); w:i32(s.episode_return * 1000)
    w:i16(s.x * 10); w:i16(s.y * 10); w:i16(s.vx * 10); w:i16(s.vy * 10)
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

local function quick_inventory(player)
    local children = EntityGetAllChildren(player)
    if not children then return nil end
    for _, child in ipairs(children) do
        if EntityGetName(child) == "inventory_quick" then return child end
    end
    return nil
end

local function item_kind(entity)
    if not entity or entity == 0 then return 0 end
    if EntityHasTag(entity, "potion") then return 2 end
    if first(entity, "AbilityComponent") then return 1 end
    return 3
end

function A.held_state(player)
    local inventory = first(player, "Inventory2Component")
    local quick = quick_inventory(player)
    if not inventory or not quick then return 0, 0 end
    local active = ComponentGetValue2(inventory, "mActiveItem") or 0
    local items = EntityGetAllChildren(quick) or {}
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
    local items = EntityGetAllChildren(quick) or {}
    local ent = items[slot]
    if ent and ent ~= 0 then
        ComponentSetValue2(inventory, "mActiveItem", ent)
        ComponentSetValue2(inventory, "mActualActiveItem", ent)
    end
end

function A.stain_flags(player)
    local stains = EntityGetComponent(player, "CharacterStainEffectsComponent")
    if not stains then return 0 end
    local flags = 0
    local function on(name, bit) if ComponentGetValue2(stains[1], name) then flags = flags + bit end end
    on("m_stains_water", 1)
    on("m_stains_oil", 2)
    on("m_stains_acid", 4)
    on("m_stains_fire", 8)
    return flags
end

function A.material_patch(room, ox, oy, wx, wy, M)
    local cx = math.floor((wx - ox) / M.cell)
    local cy = math.floor((wy - oy) / M.cell)
    local out, half = {}, math.floor(A.PATCH / 2)
    for dy = -half, half do
        for dx = -half, half do
            local x, y = cx + dx, cy + dy
            local rw, rh = room.width or M.width, room.height or M.height
            if x >= 0 and y >= 0 and x < rw and y < rh then
                out[#out + 1] = room.tiles[y * rw + x + 1] or 1
            else
                out[#out + 1] = 4
            end
        end
    end
    return out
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

function A.sense(ctx)
    local M, player, room = ctx.model, ctx.player, ctx.room
    local wx, wy = EntityGetTransform(player)

    local cx, cy = wx, wy - 4
    local s = {x = wx - ctx.ox, y = wy - ctx.oy, vx = 0, vy = 0, on_ground = false}
    local character = first(player, "CharacterDataComponent")
    if character then
        s.vx, s.vy = ComponentGetValue2(character, "mVelocity")
        s.vx, s.vy = s.vx or 0, s.vy or 0
        s.on_ground = ComponentGetValue2(character, "is_on_ground") and true or false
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

    local enemies, golds = {}, {}
    for _, spawned in ipairs(ctx.spawned) do
        if EntityGetIsAlive(spawned.entity) then
            local ex, ey = EntityGetTransform(spawned.entity)
            local entry = {dx = ex - wx, dy = ey - wy}
            entry.dist = math.sqrt(entry.dx ^ 2 + entry.dy ^ 2)
            local info = M.entities[spawned.kind]
            if info.enemy then
                entry.hp = entity_hp(spawned.entity)
                table.insert(enemies, entry)
            elseif info.gold then
                table.insert(golds, entry)
            end
        end
    end
    s.enemies_alive, s.gold_left = #enemies, #golds
    s.enemies, s.golds = nearest(enemies, A.ENEMY_SLOTS), nearest(golds, A.GOLD_SLOTS)

    s.rays, s.liquid_rays = {}, {}
    for i = 1, A.RAYS do
        local dx, dy = A.ray_direction(i)
        s.rays[i] = cast(RaytraceSurfaces, cx, cy, dx, dy)
        s.liquid_rays[i] = cast(RaytraceSurfacesAndLiquiform, cx, cy, dx, dy)
    end
    s.held_slot, s.held_kind = A.held_state(player)
    s.stains = A.stain_flags(player)
    s.materials = A.material_patch(room, ctx.ox, ctx.oy, wx, wy, M)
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
    throw = "mButtonFrameThrow", spray = "mButtonFrameRightClick",
}

function A.apply_controls(player, controls, state, from_mask)
    local held, mask = A.read_buttons(from_mask)
    if held.slot_1 then A.select_slot(player, 1)
    elseif held.slot_2 then A.select_slot(player, 2)
    elseif held.slot_3 then A.select_slot(player, 3)
    elseif held.slot_4 then A.select_slot(player, 4) end
    local frame = GameGetFrameNum()
    state.down = state.down or {}
    local function set(field, name, down)
        ComponentSetValue2(controls, field, down)
        local frame_field = PRESS_FRAME[name]
        if frame_field and down and not state.down[name] then ComponentSetValue2(controls, frame_field, frame) end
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
    set("mButtonDownKick", "kick", held.kick == true)
    set("mButtonDownInteract", "interact", held.interact == true)
    set("mButtonDownRightClick", "spray", held.spray == true)
    set("mButtonDownThrow", "throw", held.throw == true)
    local ax, ay = A.aim(held, state)
    local x, y = EntityGetTransform(player)

    ComponentSetValue2(controls, "mFlyingTargetY", rise and y - A.FLY_LEAD or y)
    ComponentSetValue2(controls, "mAimingVector", ax * 100, ay * 100)
    ComponentSetValue2(controls, "mAimingVectorNormalized", ax, ay)
    ComponentSetValue2(controls, "mAimingVectorNonZeroLatest", ax * 100, ay * 100)
    ComponentSetValue2(controls, "mMousePosition", x + ax * 100, y - 4 + ay * 100)
    return mask, ax, ay
end

function A.release_controls(controls, state)
    for _, field in ipairs({"mButtonDownLeft", "mButtonDownRight", "mButtonDownUp", "mButtonDownDown",
        "mButtonDownJump", "mButtonDownFly", "mButtonDownFire", "mButtonDownKick", "mButtonDownInteract",
        "mButtonDownRightClick", "mButtonDownThrow"}) do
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
    if InputIsKeyJustDown(KEY_PERIOD) then input.digits = ""; return {} end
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
    return {obs = dir .. A.OBS_FILE, act = dir .. A.ACT_FILE, sleep = sleep, seq = 0, mask = 0,
            next_frame = nil, timeout_ms = 30 * 60 * 1000, lost = false}
end

local function read_action(ch)
    local file = io.open(ch.act, "rb")
    if not file then return nil end
    local line = file:read("*l")
    file:close()
    local seq, mask, command, rep = string.match(line or "", "^(%d+) (%d+) (%-?%d+) (%d+)")
    seq = tonumber(seq)
    if not seq or seq <= ch.seq then return nil end
    return {seq = seq, mask = tonumber(mask), command = tonumber(command), rep = math.max(1, tonumber(rep))}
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

function A.exchange(ch, bytes, frame, ended_now)
    local due = ch.lost or ch.next_frame == nil or frame >= ch.next_frame or ended_now
    if not due then return nil end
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
