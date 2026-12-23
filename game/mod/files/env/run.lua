NoitaRun = {}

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

local function room_is_workshop(room)
    return room and room.name and string.sub(room.name, 1, 9) == "workshop_"
end

local function apply_loadout(room)
    local E = NoitaRl.E
    local gold = room and room_is_workshop(room) and 320 or 0
    noita_rl_apply_loadout(E.player, {player = {
        hp = 4, gold = gold,
        inventory = {
            {entity = "data/entities/items/wand_level_01.xml", spells = {"LIGHT_BULLET"}},
            {entity = "data/entities/items/wand_level_01.xml", spells = {"LIGHT_BULLET"}},
            {entity = "data/entities/items/potion_water.xml", spells = {}},
        },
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

function NoitaRun.start_room()
    local E, M = NoitaRl.E, NoitaRl.M
    local run = E.run
    local room = run.rooms[run.index]
    local ox, oy = run_origin(run)
    NoitaRl.clear_spawned()
    apply_loadout(room)
    enter_workshop(room)
    local x, y = EntityGetTransform(E.player)
    if not E.mines_spawn then
        E.mines_spawn = {x = x, y = y}
    end
    EntitySetTransform(E.player, E.mines_spawn.x, E.mines_spawn.y)
    local character = NoitaRl.component("CharacterDataComponent")
    if character then ComponentSetValue2(character, "mVelocity", 0, 0) end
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
    local x, y = EntityGetTransform(E.player)
    run.last_goal_distance = M.goal_distance(room, ox, oy, x, y)
    run.last_phi = M.mines_phi(x, y)
    NoitaRl.controls(false)
    NoitaRl.heal(60)
    GameSetCameraFree(false)
end

function NoitaRun.start_run(rooms, ids, course)
    local E, M = NoitaRl.E, NoitaRl.M
    E.editing = false
    E.run = {rooms = rooms, ids = ids, index = 1, attempts = 0, course = course,
             started = GameGetFrameNum(), note = ""}
    NoitaRun.start_room()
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
        NoitaRun.start_room()
    elseif run.index < #run.rooms then
        run.note = "Room " .. run.index .. " cleared: " .. detail .. ". Teleported to the next room."
        run.index, run.attempts = run.index + 1, 0
        NoitaRun.start_room()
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
    NoitaRun.start_room()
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
        NoitaRun.start_room()
    end
    if E.agent_reload then
        E.agent_reload = false
        NoitaRun.start_room()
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
        end
    elseif now - run.done.frame >= A.HOLD_FRAMES then
        if run.done.reason == A.REASON.success then
            run.index, run.attempts = run.index % #run.rooms + 1, 0
        end
        NoitaRun.start_room()
        room, run.done = run.rooms[run.index], nil
    end

    local s = A.sense({player = E.player, room = room, ox = ox, oy = oy, spawned = E.spawned, model = M,
        in_workshop = E.in_workshop, shop_legal = E.shop_legal,
        echo_aim_bin = E.echo_aim_bin or 0, echo_aim_r = E.echo_aim_r or 0})
    s.frame, s.episode, s.cmd_seq = now, E.episode, E.cmd_seq
    s.room_index, s.room_count, s.attempt, s.objective = run.index, #run.rooms, run.attempts, room.objective
    s.terminal, s.reason = run.done ~= nil, run.done and run.done.reason or 0
    s.steps = run.done and run.done.steps or (now - E.play_frame)
    s.max_steps = M.mines_max_steps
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
            elseif action.command > 0 then
                E.channel_command = {room = action.command}
            end
        end
    end
end