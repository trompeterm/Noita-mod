-- Mode "world": the agent plays Noita's real game (vanilla terrain, enemies and starting
-- loadout) from the normal start, to see whether what it learned in rooms carries over.
--
-- One game = one episode. It ends when the player dies, or after noita_rl.world_frames game
-- frames, and stays ended: Python starts a new game with a new noita_rl.world_seed.
-- The agent perceives it through the same A.sense as in rooms, with no target, so the arrow
-- points straight down. There is no reward: this mode measures, it doesn't train.
-- What it measures goes to STATS_FILE in the channel directory (key=value lines).
NoitaWorld = {}
local W = NoitaWorld
local A = NoitaAgent

W.STATS_FILE = "noita_rl_world.txt"
W.DEFAULT_FRAMES = 3 * 60 * 60
-- What Noita's biome map calls the open air around the start. Walking down the mountain
-- outside is not progress, so depth only counts in any other biome.
W.SURFACE = "_EMPTY_"
W.OBJECTIVE_SURVIVE = 4

local function first(entity, kind)
    return EntityGetFirstComponentIncludingDisabled(entity, kind)
end

-- The player's ControlsComponent with the real keyboard cut off, or nil if the player is gone.
local function controls(player)
    local control = player and EntityGetIsAlive(player) and first(player, "ControlsComponent")
    if control then ComponentSetValue2(control, "enabled", false) end
    return control
end

function W.new(channel)
    return {channel = channel, control_state = {}, buttons = 0, aim_x = 0, aim_y = 0,
            max_frames = math.floor(tonumber(ModSettingGet("noita_rl.world_frames")) or W.DEFAULT_FRAMES),
            overlay = ModSettingGet("noita_rl.agent_overlay") ~= false}
end

-- The player spawned: the episode starts (once per game).
function W.spawn(w, player)
    if w.player then return end
    w.player = player
    local damage = first(player, "DamageModelComponent")
    -- Fatal damage must not open the death screen: Python still has to see the last frame.
    if damage then ComponentSetValue2(damage, "wait_for_kill_flag_on_death", true) end
    controls(player)
    w.ox, w.oy = EntityGetTransform(player)
    w.start_frame = GameGetFrameNum()
    w.depth, w.biome = 0, W.SURFACE
end

function W.pre_update(w)
    local control = controls(w.player)
    if not control then return end
    if not w.done and GameGetFrameNum() > w.start_frame + 1 then
        w.buttons, w.aim_x, w.aim_y = A.apply_controls(w.player, control, w.control_state,
            w.channel and w.channel.mask)
    else
        A.release_controls(control, w.control_state)
        w.buttons, w.aim_x, w.aim_y = 0, 0, 0
    end
end

local function track_depth(w)
    local x, y = EntityGetTransform(w.player)
    if y - w.oy <= w.depth then return end
    local biome = BiomeMapGetName(x, y)
    if biome ~= W.SURFACE then w.depth, w.biome = y - w.oy, biome end
end

local function write_stats(w)
    local file = w.channel and io.open(w.channel.dir .. W.STATS_FILE, "wb")
    if not file then return end
    file:write("depth=" .. w.depth .. "\nbiome=" .. w.biome .. "\n")
    file:close()
end

function W.update(w, gui)
    if not w.player then return end
    local now = GameGetFrameNum()
    local alive = EntityGetIsAlive(w.player)
    local s = w.last
    if alive then
        s = A.sense({player = w.player, ox = w.ox, oy = w.oy})
        if not w.done then track_depth(w) end
        w.last = s
    else
        s.hp = 0 -- the player stopped existing (e.g. polymorph): repeat the last frame, dead
    end
    if not w.done then
        local reason
        if s.hp <= 0 then reason = A.REASON.died
        elseif now - w.start_frame >= w.max_frames then reason = A.REASON.timeout end
        if reason then w.done = {reason = reason, frame = now, steps = now - w.start_frame} end
    end
    s.frame, s.episode, s.cmd_seq = now, 1, 0
    s.room_index, s.room_count, s.attempt, s.objective = 1, 1, 1, W.OBJECTIVE_SURVIVE
    s.terminal, s.reason = w.done ~= nil, w.done and w.done.reason or 0
    s.steps, s.max_steps = w.done and w.done.steps or (now - w.start_frame), w.max_frames
    s.reward, s.episode_return, s.overlay = 0, 0, w.overlay
    s.buttons, s.aim_x, s.aim_y = w.buttons, w.aim_x, w.aim_y
    local top = w.channel and A.ORIGIN_Y or A.draw_strip(gui, A.pack(s))
    if w.overlay and alive then
        local x, y = EntityGetTransform(w.player)
        A.draw_overlay(gui, s, x, y, top, {room = "real game", objective = w.biome, reason = "", buttons = ""})
    end
    if w.channel then
        write_stats(w)
        if A.due(w.channel, now) or w.done and w.done.frame == now then A.exchange(w.channel, A.pack(s), now) end
    end
end
