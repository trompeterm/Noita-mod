dofile_once("mods/noita_rl/files/editor/model.lua")
dofile_once("mods/noita_rl/files/editor/loadout.lua")
dofile_once("mods/noita_rl/files/agent/agent.lua")
dofile_once("mods/noita_rl/files/agent/world.lua")
dofile_once("mods/noita_rl/files/level/level.lua")
NoitaRl = {}
dofile_once("mods/noita_rl/files/env/rules.lua")
dofile_once("mods/noita_rl/files/env/workshop.lua")
dofile_once("mods/noita_rl/files/env/run.lua")
local M = EditorModel
local ROOT = "mods/noita_rl/files/editor/"

local ROOM_PREFIX = "noita_rl.room_"
local COURSE_KEY = "noita_rl.course"

local COURSE_SLOT_PREFIX = "noita_rl.course_slot_"
local PLAY_COURSE_KEY = "noita_rl.play_course"
local BLUEPRINT_SLOT_PREFIX = "noita_rl.editor_slot_"
local SYNC_REQUEST_KEY = "noita_rl.editor_sync_request"
local function chosen_slot()
    local slot = tonumber(ModSettingGet(PLAY_COURSE_KEY))
    if slot and slot >= 1 and slot <= M.course_slots then return math.floor(slot) end
    return 1
end
local E = {
    room = M.decode(ModSettingGet("noita_rl.editor_draft")) or M.new(),
    editing = true, tool = "material", value = 2, slot = 1,
    undo = {}, redo = {}, stroke = false, anchor = nil, player = nil, spawned = {},
    library = {}, pick = 1, course = M.parse_course(ModSettingGet(COURSE_KEY)),
    course_slot = chosen_slot(),
    human = false,
    agent = false,
    episode = 0, cmd_seq = 0, overlay = ModSettingGet("noita_rl.agent_overlay") ~= false,
    run = nil,
    message = "Paint your room, place P (player), set the objective, then Play test.",
}

local traced, trace_log = {}, {"init"}
local function trace(stage)
    if traced[stage] then return end
    traced[stage] = true
    table.insert(trace_log, stage)
    ModSettingSet("noita_rl.debug_stage", stage)
    ModSettingSet("noita_rl.debug_trace", table.concat(trace_log, " > "))
end

local function text(gui, x, y, s)
    GuiColorSetForNextWidget(gui, 1, 1, 1, 1)
    GuiText(gui, x, y, s)
end

local function persist()
    ModSettingSet("noita_rl.editor_draft", M.encode(E.room))
end

local function checkpoint()
    table.insert(E.undo, M.encode(E.room))
    if #E.undo > 50 then table.remove(E.undo, 1) end
    E.redo = {}
end

local function history(from, to)
    if #from == 0 then return end
    table.insert(to, M.encode(E.room))
    E.room = M.decode(table.remove(from))
    persist()
end

local function refresh_library()
    local ids = {}
    for i = 0, ModSettingGetCount() - 1 do
        local name = ModSettingGetAtIndex(i)
        if name and string.sub(name, 1, #ROOM_PREFIX) == ROOM_PREFIX then
            table.insert(ids, string.sub(name, #ROOM_PREFIX + 1))
        end
    end
    table.sort(ids)
    E.library = ids
    if E.pick > #ids then E.pick = 1 end
end

local function component(kind)
    return EntityGetFirstComponentIncludingDisabled(E.player, kind)
end

NoitaRl.E = E
NoitaRl.M = M
NoitaRl.ROOM_PREFIX = ROOM_PREFIX
NoitaRl.component = component

function NoitaRl.world_mines()
    return (ModSettingGet("noita_rl.world") or "skills") == "mines"
end

function NoitaRl.world_benchmark()
    return (ModSettingGet("noita_rl.world") or "skills") == "benchmark"
end

function NoitaRl.world_open()
    return NoitaRl.world_mines() or NoitaRl.world_benchmark()
end

local function keep_daylight()
    if not (GameGetWorldStateEntity and EntityGetFirstComponent) then return end
    local world = GameGetWorldStateEntity()
    local state = world and world ~= 0 and EntityGetFirstComponent(world, "WorldStateComponent")
    if not state then return end
    for key, value in pairs({time = 0, time_dt = 0, fog = 0, fog_target = 0, rain = 0, rain_target = 0}) do
        ComponentSetValue2(state, key, value)
    end
end

NoitaRl.keep_daylight = keep_daylight

local function teleport(room, ox, oy)
    local x, y
    if room.level and not room.level.legacy then
        x, y = room.level.spawn_x, room.level.spawn_y
    else
        x, y = M.position(room, room.spawn)
    end
    EntitySetTransform(E.player, ox + x, oy + y)
    local character = component("CharacterDataComponent")
    if character then
        ComponentSetValue2(character, "mVelocity", 0, 0)
        ComponentSetValue2(character, "mFlyingTimeLeft", ComponentGetValue2(character, "fly_time_max"))
    end
end

local function controls(enabled)

    local control = component("ControlsComponent")
    if control then ComponentSetValue2(control, "enabled", enabled) end
end

local function heal(frames)
    local damage = component("DamageModelComponent")
    if damage then
        ComponentSetValue2(damage, "max_hp", 4)
        ComponentSetValue2(damage, "hp", 4)
        ComponentSetValue2(damage, "invincibility_frames", frames)
    end
end

local function clear_entities_near(ox, oy, w, h)
    w, h = w or M.width, h or M.height
    local cx, cy = ox + w * M.cell / 2, oy + h * M.cell / 2
    local radius = math.max(w, h) * M.cell
    for _, tag in ipairs({"enemy", "projectile", "item_pickup"}) do
        for _, entity in ipairs(EntityGetInRadiusWithTag(cx, cy, radius, tag) or {}) do
            if EntityGetRootEntity(entity) ~= E.player then EntityKill(entity) end
        end
    end
end

local function clear_spawned()
    for _, spawned in ipairs(E.spawned) do
        if EntityGetIsAlive(spawned.entity) then EntityKill(spawned.entity) end
    end
    E.spawned = {}
end

local function stamp(filename, x, y, colors)
    local path = filename
    if not string.find(filename, "/", 1, true) then
        path = ROOT .. "terrain/" .. filename .. ".png"
    end
    LoadPixelScene(path, "", x, y, "", true, true, colors or {}, 50, true)
end

NoitaRl.stamp = stamp
NoitaRl.clear_entities_near = clear_entities_near
NoitaRl.clear_spawned = clear_spawned
NoitaRl.teleport = teleport
NoitaRl.heal = heal
NoitaRl.controls = controls
NoitaRl.persist = persist
NoitaRl.text = text

local function enter_editor(message)
    E.editing = true
    E.run = nil
    E.stroke = false
    controls(false)
    clear_spawned()
    clear_entities_near(0, 0)
    NoitaRun.build_room(E.room, 0, 0)
    heal(120)
    teleport(E.room, 0, 0)
    GameSetCameraFree(true)
    GameSetCameraPos(128, 80)
    E.message = message or "Editing blueprint. Play test rebuilds the room."
    refresh_library()
    persist()
end

NoitaRl.enter_editor = enter_editor

function NoitaRl.map_camera(x, y)
    GameSetCameraFree(true)
    local gui = component("InventoryGuiComponent")
    if gui then EntitySetComponentIsEnabled(E.player, gui, false) end
    local file = io.open("noita_rl_camera.txt")
    if not file then return x, y end
    local map_x, map_y = file:read("*n", "*n")
    file:close()
    return map_x or x, map_y or y
end

local function play()
    local problem = M.problem(E.room)
    if problem then E.message = problem; return end
    NoitaRun.start_run({E.room}, {E.room.name}, false)
end

local function play_course()
    local rooms, problem = NoitaRun.course_rooms(E.course)
    if not rooms then E.message = problem; return end
    persist()
    NoitaRun.start_run(rooms, E.course, true)
end

local function start_human()
    local slot = chosen_slot()
    local ids = M.parse_course(ModSettingGet(COURSE_SLOT_PREFIX .. slot))
    local rooms, problem = NoitaRun.course_rooms(ids)
    if not rooms then
        enter_editor("Can't start course " .. slot .. ": " .. problem ..
            " Set Mode to Room editor, build the course and click Save course in slot " .. slot .. ".")
        return
    end
    NoitaRun.start_run(rooms, ids, true)
end

local function save_course_slot()
    if #E.course == 0 then E.message = "The course is empty: nothing to save."; return end
    local key = COURSE_SLOT_PREFIX .. E.course_slot
    local replaced = ModSettingGet(key) and " (replaced the previous one)" or ""
    ModSettingSet(key, M.course_text(E.course))
    E.message = "Saved the course in course slot " .. E.course_slot .. replaced ..
        ". Pick it under Mod settings > Course to play."
end

local function load_course_slot()
    local ids = M.parse_course(ModSettingGet(COURSE_SLOT_PREFIX .. E.course_slot))
    if #ids == 0 then E.message = "Course slot " .. E.course_slot .. " is empty."; return end
    E.course = ids
    ModSettingSet(COURSE_KEY, M.course_text(ids))
    E.message = "Loaded course slot " .. E.course_slot .. " (" .. #ids .. " rooms)."
end

local function save_for_courses()
    local problem = M.problem(E.room)
    if problem then E.message = "Not saved: " .. problem; return end
    local replaced = ModSettingGet(ROOM_PREFIX .. E.room.name) and " (replaced the earlier version)" or ""
    ModSettingSet(ROOM_PREFIX .. E.room.name, M.encode(E.room))
    refresh_library()
    E.message = "Saved " .. E.room.name .. " for courses" .. replaced .. ". Add it to a course below."
end

local function save_course()
    ModSettingSet(COURSE_KEY, M.course_text(E.course))
end

local function remove_room_from_course(ids, room_id)
    local remaining = {}
    for _, id in ipairs(ids) do
        if id ~= room_id then table.insert(remaining, id) end
    end
    return remaining
end

local function delete_room_from_courses(room_id)
    E.course = remove_room_from_course(E.course, room_id)
    save_course()
    for slot = 1, M.course_slots do
        local key = COURSE_SLOT_PREFIX .. slot
        local ids = M.parse_course(ModSettingGet(key))
        local remaining = remove_room_from_course(ids, room_id)
        if #remaining == 0 and #ids > 0 then
            ModSettingRemove(key)
        elseif #remaining < #ids then
            ModSettingSet(key, M.course_text(remaining))
        end
    end
    refresh_library()
end

local SETUP = {
    {"setup_damage", function()
        local damage = component("DamageModelComponent")
        if damage then

            ComponentSetValue2(damage, "wait_for_kill_flag_on_death", true)
            ComponentSetValue2(damage, "max_hp", 4)
        end
    end},
    {"setup_room", function()
        if not NoitaRl.world_open() then NoitaRun.build_room(E.room, 0, 0) end
    end},
    {"setup_controls", function() controls(false) end},
    {"setup_position", function()
        if not NoitaRl.world_open() then teleport(E.room, 0, 0) end
    end},
    {"setup_camera", function()
        GameSetCameraFree(true)
        if not NoitaRl.world_open() then GameSetCameraPos(128, 80) end
    end},
    {"setup_library", function() E.course = M.parse_course(ModSettingGet(COURSE_KEY)); refresh_library() end},
    {"setup_editor", function()
        local mode = ModSettingGet("noita_rl.mode")
        E.agent = mode == "agent"
        E.human = mode == "human" or E.agent
        if E.agent then
            E.input, E.control_state = NoitaAgent.new_input(), {}
            E.channel = NoitaAgent.open_channel(ModSettingGet("noita_rl.channel"))
        end
        if E.human then start_human() else enter_editor() end
    end},
}

function noita_editor_spawn(player)
    if NoitaRl.world_benchmark() then
        trace("world_spawn")
        E.world = E.world or NoitaWorld.new(NoitaAgent.open_channel(ModSettingGet("noita_rl.channel")))
        NoitaWorld.spawn(E.world, player)
        return
    end
    if E.player == player then return end
    trace("spawn")
    E.player = player
    E.setup = 1
end

function noita_editor_pre_update()
    if E.world then NoitaWorld.pre_update(E.world); return end
    if not E.player or not EntityGetIsAlive(E.player) then return end
    if E.setup then
        local step = SETUP[E.setup]
        trace(step[1] .. "_begin")
        step[2]()
        trace(step[1] .. "_done")
        E.setup = E.setup < #SETUP and E.setup + 1 or nil
        return
    end
    trace("pre_update")
    if E.editing then
        controls(false)
        teleport(E.room, 0, 0)
        heal(120)
    elseif E.agent then
        controls(false)
        local control = component("ControlsComponent")
        if not control then return end
        local px, py = EntityGetTransform(E.player)
        if ModSettingGet("noita_rl.map_view") then px, py = NoitaRl.map_camera(px, py) end
        GameSetCameraPos(px, py)
        if E.run and not E.run.done and GameGetFrameNum() > E.play_frame + 1 then
            local ch = E.channel
            local ab, ar = ch and ch.aim_bin or 0, ch and ch.aim_r or 0
            E.buttons, E.aim_x, E.aim_y, E.echo_aim_bin, E.echo_aim_r =
                NoitaAgent.apply_controls(E.player, control, E.control_state, ch and ch.mask, ab, ar)
        else
            NoitaAgent.release_controls(control, E.control_state)
            E.buttons, E.aim_x, E.aim_y = 0, 0, 0
        end
    elseif E.run and E.run.done then
        controls(false)
    elseif not InputIsMouseButtonDown(1) and GameGetFrameNum() > E.play_frame + 1 then
        controls(true)
    end
end

local function tool_button(gui, id, y, tool, label)
    if GuiButton(gui, id, 6, y, (E.tool == tool and "> " or "") .. label) then E.tool = tool end
end

local function delete_button(gui, id, x, y, key, label, description)
    local value = ModSettingGet(key)
    if not value then return false end
    local now = GameGetFrameNum()
    local pending = E.pending_delete
    local confirming = pending and pending.key == key and pending.value == value and now < pending.expires
    if not GuiButton(gui, id, x, y, confirming and "Confirm delete" or label) then return false end
    if confirming then
        E.pending_delete = nil
        return ModSettingRemove(key)
    end
    E.pending_delete = {key = key, value = value, expires = now + 300}
    E.message = description
    return false
end

local function draw_course(gui, y)
    local picked = E.library[E.pick]
    text(gui, 6, y, "COURSE  (" .. #E.course .. "/" .. M.max_course .. "):  " ..
        (#E.course > 0 and table.concat(E.course, "  >  ") or "empty"))
    text(gui, 6, y + 12, "Saved room: " .. (picked or "none yet - use Save for courses"))
    if GuiButton(gui, 60, 150, y + 12, "<") and #E.library > 0 then
        E.pick = (E.pick - 2) % #E.library + 1
        E.pending_delete = nil
    end
    if GuiButton(gui, 61, 162, y + 12, ">") and #E.library > 0 then
        E.pick = E.pick % #E.library + 1
        E.pending_delete = nil
    end
    if GuiButton(gui, 62, 180, y + 12, "Add to course") and picked then
        if #E.course >= M.max_course then E.message = "A course holds at most " .. M.max_course .. " rooms."
        else table.insert(E.course, picked); save_course(); E.message = "Added " .. picked .. " to the course." end
    end
    if GuiButton(gui, 63, 252, y + 12, "Remove last") and #E.course > 0 then
        E.message = "Removed " .. table.remove(E.course) .. " from the course."; save_course()
    end
    if GuiButton(gui, 65, 318, y + 12, "Clear") and #E.course > 0 then
        E.course = {}; save_course(); E.message = "Cleared the course. Load restores a saved one."
    end
    if GuiButton(gui, 64, 350, y + 12, "Play course") then play_course() end

    if GuiButton(gui, 66, 6, y + 24, "Course slot " .. E.course_slot) then
        E.course_slot = E.course_slot % M.course_slots + 1
        E.pending_delete = nil
    end
    if GuiButton(gui, 67, 80, y + 24, "Save course") then save_course_slot() end
    if GuiButton(gui, 68, 140, y + 24, "Load course") then load_course_slot() end
    local saved = M.parse_course(ModSettingGet(COURSE_SLOT_PREFIX .. E.course_slot))
    text(gui, 200, y + 24, #saved > 0 and ("Slot holds: " .. table.concat(saved, " > ")) or "Slot is empty")

    picked = E.library[E.pick]
    if picked and delete_button(gui, 69, 6, y + 36, ROOM_PREFIX .. picked, "Delete saved room",
        "Delete " .. picked .. " from the library and all courses? Click Confirm delete.") then
        delete_room_from_courses(picked)
        E.message = "Deleted " .. picked .. " from the library and all courses."
    end
    if #saved > 0 and delete_button(gui, 70, 108, y + 36, COURSE_SLOT_PREFIX .. E.course_slot,
        "Delete course slot", "Delete course slot " .. E.course_slot .. "? Click Confirm delete.") then
        E.message = "Deleted course slot " .. E.course_slot .. "."
    end
    if delete_button(gui, 71, 215, y + 36, BLUEPRINT_SLOT_PREFIX .. E.slot,
        "Delete blueprint slot", "Delete blueprint slot " .. E.slot .. "? Click Confirm delete.") then
        E.message = "Deleted blueprint slot " .. E.slot .. "."
    end
    if GuiButton(gui, 72, 326, y + 36, "Sync rooms to repo") then
        persist()
        local request = tonumber(ModSettingGet(SYNC_REQUEST_KEY)) or 0
        ModSettingSet(SYNC_REQUEST_KEY, tostring(request + 1))
        E.message = "Sync requested. Run noita-rl mod-settings sync --on-request in the repo."
    end
end

local function draw_human_error(gui)
    text(gui, 6, 4, "NOITA ROOM EDITOR  |  " .. (E.agent and "RL agent" or "Human") .. " mode")
    text(gui, 6, 18, E.message)
end

local function draw_name(gui, x, y)
    if E.name_text == nil or (M.valid_name(E.name_text) and E.name_text ~= E.room.name) then
        E.name_text = E.room.name
    end
    text(gui, x, y, "Room name:")
    local typed = GuiTextInput(gui, 54, x + 52, y, E.name_text, 96, M.max_name, M.name_chars)
    if typed ~= E.name_text then
        E.name_text = typed
        if M.valid_name(typed) then
            E.room.name = typed; persist()
            E.message = "Room name: " .. typed .. ". Save for courses saves it under this name."
        else
            E.message = "A room name starts with a letter (a-z), then letters, digits or _."
        end
    end
    if GuiButton(gui, 52, x + 152, y, "<") then E.room.name = M.step_name(E.room.name, -1); E.name_text = nil; persist() end
    if GuiButton(gui, 53, x + 164, y, ">") then E.room.name = M.step_name(E.room.name, 1); E.name_text = nil; persist() end
end

local function draw_editor(gui)
    trace("draw_start")
    text(gui, 6, 4, "NOITA ROOM EDITOR  |  256 x 160 pixels / 8px tiles")
    if GuiButton(gui, 1, 6, 18, "Play test") then play(); return end
    if GuiButton(gui, 2, 64, 18, "Undo") then history(E.undo, E.redo) end
    if GuiButton(gui, 3, 100, 18, "Redo") then history(E.redo, E.undo) end
    if GuiButton(gui, 4, 136, 18, "New room") then
        checkpoint(); E.room = M.new(); persist(); E.message = "New room. Undo restores the previous design."
    end
    if GuiButton(gui, 5, 200, 18, "Slot " .. E.slot) then
        E.slot = E.slot % 3 + 1
        E.pending_delete = nil
    end
    if GuiButton(gui, 6, 245, 18, "Save") then
        ModSettingSet(BLUEPRINT_SLOT_PREFIX .. E.slot, M.encode(E.room))
        E.message = "Saved blueprint in slot " .. E.slot
    end
    if GuiButton(gui, 7, 282, 18, "Load") then
        local room = M.decode(ModSettingGet(BLUEPRINT_SLOT_PREFIX .. E.slot))
        if room then
            checkpoint(); E.room = room; persist(); E.message = "Loaded slot " .. E.slot .. ". Undo restores previous design."
        else E.message = "Slot " .. E.slot .. " is empty or invalid." end
    end
    if GuiButton(gui, 8, 318, 18, "Save for courses") then save_for_courses() end
    trace("draw_toolbar_done")
    text(gui, 6, 34, "Left drag: paint   Right drag: erase   P: player   S/Z: enemies   g: gold   G: goal zone")
    for i, label in ipairs(M.labels) do
        local selected = E.tool == "material" and E.value == i
        if GuiButton(gui, 20 + i, 6, 52 + (i - 1) * 11, (selected and "> " or "") .. label) then
            E.tool, E.value = "material", i
        end
    end
    tool_button(gui, 40, 143, "spawn", "Player spawn")
    for i, object in ipairs(M.entities) do
        local selected = E.tool == "entity" and E.value == i
        if GuiButton(gui, 40 + i, 6, 143 + i * 11, (selected and "> " or "") .. object.label) then
            E.tool, E.value = "entity", i
        end
    end
    tool_button(gui, 45, 187, "remove", "Remove spawn")
    tool_button(gui, 46, 198, "goal", "Goal zone")

    local left, right = InputIsMouseButtonDown(1), InputIsMouseButtonDown(2)

    local stroke_ended = false
    if not left and not right and E.stroke then
        E.stroke = false; E.anchor = nil; stroke_ended = true; persist()
    end
    for index, material in ipairs(E.room.tiles) do
        local x = 100 + ((index - 1) % M.width) * 8
        local y = 52 + math.floor((index - 1) / M.width) * 8
        local clicked, right_clicked = GuiImageButton(gui, 1000 + index, x, y, "", ROOT .. "ui/" .. M.materials[material] .. ".png")
        local _, _, hovered = GuiGetPreviousWidgetInfo(gui)
        if not stroke_ended and (clicked or right_clicked) or (hovered and (left or right)) then
            if not E.stroke then checkpoint(); E.stroke = true; E.anchor = index end
            if E.tool == "goal" then
                if right or right_clicked then E.room.goal = nil
                else M.set_goal(E.room, E.anchor, index) end
            elseif right or right_clicked then M.paint(E.room, index, "material", 1)
            else M.paint(E.room, index, E.tool, E.value) end
        end
        local object = E.room.objects[index] and M.entities[E.room.objects[index]]
        local marker = index == E.room.spawn and "P" or (object and object.marker)
        if marker then
            local color = index ~= E.room.spawn and object.color or {1, 1, 1}
            GuiOptionsAddForNextWidget(gui, GUI_OPTION.NonInteractive)
            GuiColorSetForNextWidget(gui, color[1], color[2], color[3], 1)
            GuiText(gui, x, y - 1, marker)
        elseif M.in_goal(E.room, index) then
            GuiOptionsAddForNextWidget(gui, GUI_OPTION.NonInteractive)
            GuiColorSetForNextWidget(gui, 0.3, 1, 0.3, 1)
            GuiText(gui, x + 1, y - 1, "G")
        end
    end

    trace("draw_grid_done")

    local objective = M.objectives[E.room.objective]
    if GuiButton(gui, 50, 6, 218, "Objective: " .. objective.label) then
        checkpoint(); E.room.objective = E.room.objective % #M.objectives + 1; persist()
    end
    if GuiButton(gui, 51, 190, 218, "Time limit: " .. M.time_limits[E.room.time] .. " s") then
        checkpoint(); E.room.time = E.room.time % #M.time_limits + 1; persist()
    end
    draw_name(gui, 270, 218)
    draw_course(gui, 232)
    text(gui, 6, 284, E.message)
    trace("draw_done")
end

function noita_editor_update()
    if E.world then
        if not E.gui then E.gui = GuiCreate() end
        GuiStartFrame(E.gui)
        NoitaWorld.update(E.world, E.gui)
        return
    end
    if not E.player or not EntityGetIsAlive(E.player) or E.setup then return end
    if not E.gui then E.gui = GuiCreate() end
    trace("update")
    GuiStartFrame(E.gui)
    if E.editing then
        GuiBeginAutoBox(E.gui)
        if E.human then draw_human_error(E.gui) else draw_editor(E.gui) end
        GuiEndAutoBoxNinePiece(E.gui, 4)
        if traced["first_frame_done"] then trace("second_frame_done") end
        trace("first_frame_done")
        return
    end
    if E.agent then NoitaRun.update_agent(E.gui); return end
    if E.human then
        if GuiButton(E.gui, 10, 6, 6, "Restart course") then NoitaRun.restart_course("Restarted the course."); return end
    elseif GuiButton(E.gui, 10, 6, 6, "Return to editor") then enter_editor(); return end
    if E.run.course and GuiButton(E.gui, 11, 100, 6, "Skip room") then
        if E.run.index < #E.run.rooms then
            E.run.index, E.run.attempts, E.run.note = E.run.index + 1, 0, "Skipped to the next room."
            NoitaRun.start_room()
        elseif E.human then NoitaRun.restart_course("Skipped the last room. Starting again from room 1.")
        else enter_editor("Course ended (skipped the last room).") end
        return
    end
    NoitaRun.update_run(E.gui)
end
