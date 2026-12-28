NoitaRun = {}

local ROOM_FILE = "noita_rl_room.txt"
local SNAP_FILE = "noita_rl_snap.txt"
local STARTING_ITEMS = {
    {entity = "data/entities/items/starting_wand.xml"},
    {entity = "data/entities/items/starting_bomb_wand.xml"},
    {entity = "data/entities/items/pickup/potion_water.xml"},
}
local WAND_KITS = {
    {spells = {"LIGHT_BULLET", "LIGHT_BULLET"}, mana = 100, charge = 30},
    {spells = {"BULLET"}, mana = 120, charge = 30},
    {spells = {"RUBBER_BALL", "RUBBER_BALL"}, mana = 80, charge = 30},
    {spells = {"LIGHT_BULLET"}, mana = 15, charge = 1},
    {spells = {"BOMB"}, mana = 100, charge = 20},
    {spells = {"DYNAMITE"}, mana = 150, charge = 30},
    {spells = {"DIGGER"}, mana = 50, charge = 10},
    {spells = {"POWERDIGGER"}, mana = 50, charge = 10},
}

local function room_items(room)
    local kits = room and string.match(room.name, "^minewand_.*_k(%d+)$")
    if not kits then return STARTING_ITEMS end
    local items = {}
    for digit in string.gmatch(kits, "%d") do
        local kit = WAND_KITS[tonumber(digit)]
        table.insert(items, {entity = "mods/noita_rl/files/editor/wand.xml", spells = kit.spells, mana = kit.mana,
            charge = kit.charge})
    end
    table.insert(items, STARTING_ITEMS[3])
    return items
end

local function run_origin(run)
    local E = NoitaRl.E
    if E.agent and #run.rooms == 1 then return 0, 0 end
    return NoitaRl.M.room_origin(run.index)
end

function NoitaRun.build_room(room, ox, oy)
    local M = NoitaRl.M
    if room.level and not room.level.legacy then
        NoitaRl.clear_entities_near(ox, oy, room.level.width / M.cell, room.level.height / M.cell)
        NoitaLevel.build(room.level, ox, oy, NoitaRl.stamp, "mods/noita_rl/files/editor/terrain/")
        return
    end
    local w, h = M.room_cells(room)
    NoitaRl.clear_entities_near(ox, oy, w, h)
    local px, py = w * M.cell, h * M.cell
    for y = -32, py + 32, 32 do
        for x = -32, px + 32, 32 do
            NoitaRl.stamp("clear", ox + x - 4, oy + y - 4)
        end
    end
    for index, material in ipairs(room.tiles) do
        if material ~= 1 then
            local x, y = M.position(room, index)
            NoitaRl.stamp(M.materials[material], ox + x - 4, oy + y - 4)
        end
    end
end

local function spawn_objects(room, ox, oy)
    local M, E = NoitaRl.M, NoitaRl.E
    if room.level and not room.level.legacy then
        for _, ent in ipairs(room.level.entities) do
            local entity = EntityLoad(ent.path, ox + ent.x, oy + ent.y)
            if entity and entity ~= 0 then
                local kind = ent.role == "enemy" and 1 or (ent.role == "gold" and 3 or 0)
                table.insert(E.spawned, {entity = entity, kind = kind, role = ent.role, gold = ent.gold})
            end
        end
        return
    end
    for index, kind in pairs(room.objects) do
        local x, y = M.position(room, index)
        local entity = EntityLoad(M.entities[kind].path, ox + x, oy + y)
        if entity and entity ~= 0 then
            table.insert(E.spawned, {entity = entity, kind = kind})
        end
    end
end

local function room_is_workshop(room)
    return room and room.name and string.sub(room.name, 1, 9) == "workshop_"
end

local function apply_loadout(room)
    local E = NoitaRl.E
    if room and room.level and not room.level.legacy then
        noita_rl_apply_loadout(E.player, {player = {
            hp = room.level.hp, gold = 0, inventory = room.level.wands,
        }})
        local wallet = NoitaRl.component("WalletComponent")
        if wallet then ComponentSetValue2(wallet, "money", 0) end
        return
    end
    local gold = room and room_is_workshop(room) and 320 or 0
    noita_rl_apply_loadout(E.player, {player = {
        hp = 4, gold = gold,
        inventory = room_items(room),
    }})
    local wallet = NoitaRl.component("WalletComponent")
    if wallet then ComponentSetValue2(wallet, "money", gold) end
end

local function enter_workshop(room)
    local E = NoitaRl.E
    if room_is_workshop(room) then
        E.in_workshop = true
        E.workshop = NoitaWorkshop.new()
        E.shop_legal = NoitaWorkshop.legal(E.workshop, E.player)
    else
        E.in_workshop = false
        E.workshop = nil
        E.shop_legal = 0
    end
end

local function channel_path(filename)
    local E = NoitaRl.E
    if not E.channel then return nil end
    local path = string.gsub(E.channel.obs, "noita_rl_obs%.bin$", filename)
    if path == E.channel.obs then return nil end
    return path
end

local function read_channel_text(filename)
    local path = channel_path(filename)
    if not path then return nil end
    local file = io.open(path, "rb")
    if not file then return nil end
    local text = file:read("*a")
    file:close()
    if not text or text == "" then return nil end
    return text
end

function NoitaRun.load_agent_room()
    local M, E = NoitaRl.M, NoitaRl.E
    local text = read_channel_text(ROOM_FILE)
    if not text then return nil, "missing room sidecar" end
    text = string.gsub(text, "%s+$", "")
    if string.sub(text, 1, 5) == "NRL1;" then
        local level, why = NoitaLevel.load(text)
        if not level then return nil, why or "bad NRL1 sidecar" end
        local problem = NoitaLevel.problem(level)
        if problem then return nil, problem end
        return NoitaLevel.as_room(level), nil
    end
    local room = M.decode(text)
    if not room then return nil, "bad room sidecar" end
    local problem = M.problem(room)
    if problem then return nil, problem end
    return room, nil
end

function NoitaRun.replace_run_room(room)
    local E = NoitaRl.E
    E.run = E.run or {}
    E.run.rooms = {room}
    E.run.ids = {room.name}
    E.run.index = 1
    E.run.attempts = 0
    E.run.course = false
end

local function parse_snap(lines)
    local player, entities, loadout = nil, {}, nil
    for line in string.gmatch(lines, "[^\r\n]+") do
        if string.sub(line, 1, 7) == "player:" then
            local x, y, hp = string.match(line, "^player:([%d%.%-]+),([%d%.%-]+),([%d%.%-]+)")
            if x then player = {x = tonumber(x), y = tonumber(y), hp = tonumber(hp)} end
        elseif string.sub(line, 1, 8) == "loadout:" then
            loadout = line
        elseif string.sub(line, 1, 7) == "entity:" then
            local kind, x, y, hp = string.match(line, "^entity:(%d+):([%d%.%-]+),([%d%.%-]+),([%d%.%-]+)")
            if kind then
                table.insert(entities, {kind = tonumber(kind), x = tonumber(x), y = tonumber(y), hp = tonumber(hp)})
            end
        end
    end
    return player, entities, loadout
end

function NoitaRun.write_snapshot(ox, oy)
    local E, M = NoitaRl.E, NoitaRl.M
    local path = channel_path(SNAP_FILE)
    if not path then return end
    local px, py = EntityGetTransform(E.player)
    local damage = NoitaRl.component("DamageModelComponent")
    local hp = damage and ComponentGetValue2(damage, "hp") or 0
    local wallet = NoitaRl.component("WalletComponent")
    local gold = wallet and ComponentGetValue2(wallet, "money") or 0
    local lines = {
        string.format("player:%.2f,%.2f,%.2f", px, py, hp),
        string.format("loadout:hp=%.2f,gold=%d", hp, gold),
    }
    for _, spawned in ipairs(E.spawned) do
        if EntityGetIsAlive(spawned.entity) then
            local ex, ey = EntityGetTransform(spawned.entity)
            local ehp = 0
            local comp = EntityGetFirstComponentIncludingDisabled(spawned.entity, "DamageModelComponent")
            if comp then ehp = ComponentGetValue2(comp, "hp") or 0 end
            table.insert(lines, string.format("entity:%d:%.2f,%.2f,%.2f", spawned.kind, ex, ey, ehp))
        end
    end
    local file = io.open(path, "wb")
    if file then file:write(table.concat(lines, "\n")); file:close() end
end

local function practice_shape(run)
    local seed = ModSettingGet("noita_rl.world_seed")
    if ModSettingGet("noita_rl.heal") then
        run.last_hp = seed % 3 + 1
        ComponentSetValue2(NoitaRl.component("DamageModelComponent"), "hp", run.last_hp)
    end
    if ModSettingGet("noita_rl.shop") then
        run.last_gold = math.floor(seed / 3) % 4 * 100
        ComponentSetValue2(NoitaRl.component("WalletComponent"), "money", run.last_gold)
    end
end

local function throw_practice_bomb(run)
    local E, bomb = NoitaRl.E, NoitaRl.M.practice_bomb
    local steps = GameGetFrameNum() - E.play_frame
    local x, y = EntityGetTransform(E.player)
    if run.done or steps % bomb.every ~= bomb.first or y > bomb.deepest then return end
    local angle = math.rad(ProceduralRandomi(x + steps, y, 0, 359))
    local dx, dy = math.cos(angle), math.sin(angle)
    local thrown = EntityLoad(bomb.entity, x + 8 * dx, y - 4 + 8 * dy)
    GameShootProjectile(E.player, x + 8 * dx, y - 4 + 8 * dy, x + 100 * dx, y - 4 + 100 * dy, thrown)
    ComponentSetValue2(EntityGetFirstComponentIncludingDisabled(thrown, "VelocityComponent"), "mVelocity",
        bomb.speed * dx, bomb.speed * dy)
end

function NoitaRun.start_room(from_snapshot)
    local E, M = NoitaRl.E, NoitaRl.M
    local run = E.run
    local room = run.rooms[run.index]
    local ox, oy = run_origin(run)
    local open = NoitaRl.world_open()
    if not open then NoitaRl.keep_daylight() end
    NoitaRl.clear_spawned()
    if not open then
        NoitaRun.build_room(room, ox, oy)
    end
    local snap = from_snapshot and read_channel_text(SNAP_FILE) or nil
    local snap_player, snap_entities, snap_loadout = nil, {}, nil
    if snap then snap_player, snap_entities, snap_loadout = parse_snap(snap) end
    if snap_loadout then
        local hp, gold = string.match(snap_loadout, "hp=([%d%.%-]+),gold=(%d+)")
        noita_rl_apply_loadout(E.player, {player = {
            hp = hp and tonumber(hp) or 4,
            gold = gold and tonumber(gold) or 0,
            inventory = room_items(room),
        }})
    else
        apply_loadout(room)
    end
    enter_workshop(room)
    if open then
        local x, y = EntityGetTransform(E.player)
        if not E.mines_spawn then
            if ModSettingGet("noita_rl.holy") then
                local pick = ModSettingGet("noita_rl.heal") and 0 or ModSettingGet("noita_rl.world_seed")
                x, y = unpack(M.holy_starts[pick % #M.holy_starts + 1])
            end
            E.mines_spawn = {x = x, y = y}
        end
        EntitySetTransform(E.player, E.mines_spawn.x, E.mines_spawn.y)
        local character = NoitaRl.component("CharacterDataComponent")
        if character then ComponentSetValue2(character, "mVelocity", 0, 0) end
    elseif from_snapshot then
        local player, entities = snap_player, snap_entities
        if player then
            EntitySetTransform(E.player, player.x, player.y)
            local damage = NoitaRl.component("DamageModelComponent")
            if damage then ComponentSetValue2(damage, "hp", math.max(0.05, player.hp)) end
            for _, ent in ipairs(entities) do
                local entity = EntityLoad(M.entities[ent.kind].path, ent.x, ent.y)
                if entity and entity ~= 0 then
                    local comp = EntityGetFirstComponentIncludingDisabled(entity, "DamageModelComponent")
                    if comp and ent.hp then ComponentSetValue2(comp, "hp", math.max(0.05, ent.hp)) end
                    table.insert(E.spawned, {entity = entity, kind = ent.kind})
                end
            end
        else
            NoitaRl.teleport(room, ox, oy)
            spawn_objects(room, ox, oy)
        end
    else
        NoitaRl.teleport(room, ox, oy)
        spawn_objects(room, ox, oy)
    end
    run.attempts = run.attempts + 1
    run.done = nil
    E.episode = E.episode + 1
    E.play_frame = GameGetFrameNum()
    run.last_hp = 4
    do
        local wallet = NoitaRl.component("WalletComponent")
        run.last_gold = wallet and ComponentGetValue2(wallet, "money") or 0
    end
    run.kills, run.episode_return, run.workshop_reward = 0, 0, 0
    run.own_kills, run.own_damage = 0, 0
    local x, y = EntityGetTransform(E.player)
    run.last_goal_distance = M.goal_distance(room, ox, oy, x, y)
    run.best_phi, run.enemies = M.depth_phi(room, x - ox, y - oy), {}
    NoitaRl.controls(false)
    NoitaRl.heal(60)
    if open and ModSettingGet("noita_rl.holy") then practice_shape(run) end
    run.perks = NoitaRules.perks(E.player)
    run.own_blast_cost = ModSettingGet("noita_rl.own_blast") or 0
    if run.own_blast_cost > 0 then NoitaRules.watch_own_blast(E.player) end
    GameSetCameraFree(E.agent == true)
end

function NoitaRun.start_run(rooms, ids, course)
    local E, M = NoitaRl.E, NoitaRl.M
    E.editing = false
    E.run = {rooms = rooms, ids = ids, index = 1, attempts = 0, course = course,
             started = GameGetFrameNum(), note = ""}
    if course and not NoitaRl.world_open() then
        for position, room in ipairs(rooms) do
            local ox, oy = M.room_origin(position)
            NoitaRun.build_room(room, ox, oy)
        end
    end
    NoitaRun.start_room(false)
    NoitaRl.persist()
end

function NoitaRun.course_rooms(ids)
    local M = NoitaRl.M
    if #ids == 0 then return nil, "The course is empty: pick a saved room and click Add." end
    local rooms = {}
    for _, id in ipairs(ids) do
        local room = M.decode(ModSettingGet(NoitaRl.ROOM_PREFIX .. id))
        if not room then return nil, "Course room " .. id .. " is missing. Load it and click Save for courses." end
        local problem = M.problem(room)
        if problem then return nil, "Course room " .. id .. ": " .. problem end
        table.insert(rooms, room)
    end
    return rooms
end

function NoitaRun.update_run(gui)
    local E, M = NoitaRl.E, NoitaRl.M
    local run = E.run
    local room = run.rooms[run.index]
    local ox, oy = run_origin(run)
    local success, detail = NoitaRules.room_result(room, ox, oy)
    if success == nil then
        local label = run.course and string.format("Course room %d/%d: %s   Attempt %d   ", run.index, #run.rooms,
            run.ids[run.index], run.attempts) or ""
        NoitaRl.text(gui, 6, 20, label .. "Objective: " .. M.objectives[room.objective].label ..
            "   Time left: " .. detail .. " s")
        if run.note ~= "" then NoitaRl.text(gui, 6, 32, run.note) end
        return
    end
    if not run.course then
        NoitaRl.enter_editor((success and "SUCCESS: " or "FAILED: ") .. detail ..
            (success and ". Edit, Play test again, or Save for courses." or ". Your blueprint is intact."))
    elseif not success then
        run.note = "Room " .. run.index .. " failed (" .. detail .. "): restarting it."
        NoitaRun.start_room(false)
    elseif run.index < #run.rooms then
        run.note = "Room " .. run.index .. " cleared: " .. detail .. ". Teleported to the next room."
        run.index, run.attempts = run.index + 1, 0
        NoitaRun.start_room(false)
    else
        local total = string.format("%.1f s", (GameGetFrameNum() - run.started) / 60)
        local done = "COURSE COMPLETE: " .. #run.rooms .. " rooms in " .. total .. "."
        if E.human then NoitaRun.restart_course(done .. " Starting again from room 1.")
        else NoitaRl.enter_editor(done) end
    end
end

function NoitaRun.restart_course(note)
    local run = NoitaRl.E.run
    run.index, run.attempts, run.started, run.note = 1, 0, GameGetFrameNum(), note
    NoitaRun.start_room(false)
end

local REASON_LABELS = {[0] = "", "success", "died", "left the room", "timed out", "won"}

local function held_names(mask)
    local names = {}
    for i, button in ipairs(NoitaAgent.BUTTONS) do
        if math.floor(mask / 2 ^ (i - 1)) % 2 == 1 then table.insert(names, button.name) end
    end
    return #names > 0 and table.concat(names, "+") or "none"
end

function NoitaRun.update_agent(gui)
    local E, M = NoitaRl.E, NoitaRl.M
    local A, run = NoitaAgent, E.run
    local command = A.read_commands(E.input)
    if E.channel_command then command, E.channel_command = E.channel_command, nil end
    if E.input.toggle_overlay then E.input.toggle_overlay = nil; E.overlay = not E.overlay end
    if command and (command.room or command.restart) then
        E.cmd_seq = E.cmd_seq + 1
        if command.room and command.room >= 1 and command.room <= #run.rooms then
            run.index = command.room
            run.attempts = 0
        end
        NoitaRun.start_room(false)
    end
    if E.agent_reload then
        E.agent_reload = false
        local room, err = NoitaRun.load_agent_room()
        if room then
            NoitaRun.replace_run_room(room)
            NoitaRun.start_room(E.use_snapshot == true)
            E.use_snapshot = false
        else
            run.note = err or "reload failed"
        end
    end
    local room = run.rooms[run.index]
    local ox, oy = run_origin(run)
    local now = GameGetFrameNum()
    local reward = 0
    if not run.done then
        local success, _, reason = NoitaRules.room_result(room, ox, oy)
        reward = NoitaRules.agent_reward(run, room, success == true)
        run.episode_return = run.episode_return + reward
        if success ~= nil then
            run.done = {reason = reason, frame = now, steps = now - E.play_frame}
            if reason == 2 then NoitaRun.write_snapshot(ox, oy) end
        end
    elseif now - run.done.frame >= A.HOLD_FRAMES then
        if run.done.reason == A.REASON.success then
            run.index, run.attempts = run.index % #run.rooms + 1, 0
        end
        NoitaRun.start_room(false)
        room, run.done = run.rooms[run.index], nil
    end

    if ModSettingGet("noita_rl.bomb") then throw_practice_bomb(run) end

    local due = E.channel and A.due(E.channel, now, run.done ~= nil and run.done.frame == now)
    if E.channel and not due and not E.overlay then return end

    local s = A.sense({player = E.player, room = room, ox = ox, oy = oy, spawned = E.spawned, model = M,
        in_workshop = E.in_workshop, shop_legal = E.shop_legal,
        echo_aim_bin = E.echo_aim_bin or 0, echo_aim_r = E.echo_aim_r or 0})
    s.frame, s.episode, s.cmd_seq = now, E.episode, E.cmd_seq
    s.room_index, s.room_count, s.attempt, s.objective = run.index, #run.rooms, run.attempts, room.objective
    s.terminal, s.reason = run.done ~= nil, run.done and run.done.reason or 0
    s.steps = run.done and run.done.steps or (now - E.play_frame)
    s.max_steps = NoitaRl.world_mines() and M.mines_max_steps
        or (room.level and NoitaLevel.max_steps(room.level) or M.max_steps(room))
    s.reward, s.episode_return, s.overlay = reward, run.episode_return, E.overlay
    s.own_kills, s.own_damage = run.own_kills, run.own_damage
    s.buttons, s.aim_x, s.aim_y = E.buttons or 0, E.aim_x or 0, E.aim_y or 0
    local bytes = A.pack(s)
    local top = 0
    if not E.channel then top = A.draw_strip(gui, bytes) end
    if E.overlay then
        local wx, wy = EntityGetTransform(E.player)
        A.draw_overlay(gui, s, wx, wy, top, {room = run.ids[run.index],
            objective = M.objectives[room.objective].label, reason = REASON_LABELS[s.reason],
            buttons = held_names(s.buttons)})
    end
    if due then
        local action = A.exchange(E.channel, bytes, now)
        if action then
            if E.in_workshop and E.workshop and action.shop and action.shop >= 0 then
                local op = action.shop
                local ok = NoitaWorkshop.apply(E.workshop, E.player, op)
                if ok then run.workshop_reward = (run.workshop_reward or 0) + NoitaWorkshop.reward(E.workshop, op) end
                E.shop_legal = NoitaWorkshop.legal(E.workshop, E.player)
                if op == 0 and not run.done then
                    run.done = {reason = 1, frame = now, steps = now - E.play_frame}
                end
            end
            if action.command == 0 then
                E.agent_reload = true
                E.use_snapshot = read_channel_text(SNAP_FILE) ~= nil
            elseif action.command > 0 then
                E.channel_command = {room = action.command}
            end
        end
    end
end