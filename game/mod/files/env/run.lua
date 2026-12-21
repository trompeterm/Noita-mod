NoitaRun = {}

local ROOM_FILE = "noita_rl_room.txt"
local SNAP_FILE = "noita_rl_snap.txt"

local function run_origin(run)
    local E = NoitaRl.E
    if E.agent and #run.rooms == 1 then return 0, 0 end
    return NoitaRl.M.room_origin(run.index)
end

function NoitaRun.build_room(room, ox, oy)
    local M = NoitaRl.M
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
    for index, kind in pairs(room.objects) do
        local x, y = M.position(room, index)
        local entity = EntityLoad(M.entities[kind].path, ox + x, oy + y)
        if entity and entity ~= 0 then
            table.insert(E.spawned, {entity = entity, kind = kind})
        end
    end
end

local function apply_loadout()
    local E = NoitaRl.E
    noita_rl_apply_loadout(E.player, {player = {
        hp = 4, gold = 0,
        inventory = {
            {entity = "data/entities/items/wand_level_01.xml", spells = {"LIGHT_BULLET"}},
            {entity = "data/entities/items/wand_level_01.xml", spells = {"BOMB"}},
            {entity = "data/entities/items/potion_water.xml", spells = {}},
        },
    }})
    local wallet = NoitaRl.component("WalletComponent")
    if wallet then ComponentSetValue2(wallet, "money", 0) end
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
    local room = M.decode(string.gsub(text, "%s+$", ""))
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
    local player, entities = nil, {}
    for line in string.gmatch(lines, "[^\r\n]+") do
        if string.sub(line, 1, 7) == "player:" then
            local x, y, hp = string.match(line, "^player:([%d%.%-]+),([%d%.%-]+),([%d%.%-]+)")
            if x then player = {x = tonumber(x), y = tonumber(y), hp = tonumber(hp)} end
        elseif string.sub(line, 1, 7) == "entity:" then
            local kind, x, y, hp = string.match(line, "^entity:(%d+):([%d%.%-]+),([%d%.%-]+),([%d%.%-]+)")
            if kind then
                table.insert(entities, {kind = tonumber(kind), x = tonumber(x), y = tonumber(y), hp = tonumber(hp)})
            end
        end
    end
    return player, entities
end

function NoitaRun.write_snapshot(ox, oy)
    local E, M = NoitaRl.E, NoitaRl.M
    local path = channel_path(SNAP_FILE)
    if not path then return end
    local px, py = EntityGetTransform(E.player)
    local damage = NoitaRl.component("DamageModelComponent")
    local hp = damage and ComponentGetValue2(damage, "hp") or 0
    local lines = {string.format("player:%.2f,%.2f,%.2f", px, py, hp)}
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

function NoitaRun.start_room(from_snapshot)
    local E, M = NoitaRl.E, NoitaRl.M
    local run = E.run
    local room = run.rooms[run.index]
    local ox, oy = run_origin(run)
    NoitaRl.clear_spawned()
    NoitaRun.build_room(room, ox, oy)
    apply_loadout()
    if from_snapshot then
        local snap = read_channel_text(SNAP_FILE)
        local player, entities = nil, {}
        if snap then player, entities = parse_snap(snap) end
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
    run.last_gold, run.kills, run.episode_return = 0, 0, 0
    local x, y = EntityGetTransform(E.player)
    run.last_goal_distance = M.goal_distance(room, ox, oy, x, y)
    NoitaRl.controls(false)
    NoitaRl.heal(60)
    GameSetCameraFree(false)
end

function NoitaRun.start_run(rooms, ids, course)
    local E, M = NoitaRl.E, NoitaRl.M
    E.editing = false
    E.run = {rooms = rooms, ids = ids, index = 1, attempts = 0, course = course,
             started = GameGetFrameNum(), note = ""}
    if course then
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

local REASON_LABELS = {[0] = "", "success", "died", "left the room", "timed out"}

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
    if command then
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

    local s = A.sense({player = E.player, room = room, ox = ox, oy = oy, spawned = E.spawned, model = M})
    s.frame, s.episode, s.cmd_seq = now, E.episode, E.cmd_seq
    s.room_index, s.room_count, s.attempt, s.objective = run.index, #run.rooms, run.attempts, room.objective
    s.terminal, s.reason = run.done ~= nil, run.done and run.done.reason or 0
    s.steps = run.done and run.done.steps or (now - E.play_frame)
    s.max_steps = M.max_steps(room)
    s.reward, s.episode_return, s.overlay = reward, run.episode_return, E.overlay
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
    if E.channel then
        local action = A.exchange(E.channel, bytes, now, run.done ~= nil and run.done.frame == now)
        if action then
            if action.command == 0 then
                E.agent_reload = true
                E.use_snapshot = read_channel_text(SNAP_FILE) ~= nil
            elseif action.command > 0 then
                E.channel_command = {room = action.command}
            end
        end
    end
end