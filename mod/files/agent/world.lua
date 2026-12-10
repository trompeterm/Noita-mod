-- Mode "world": the RL agent plays Noita's real world (vanilla terrain, enemies, starting
-- loadout) from the normal start, for the world benchmark (src/noita_rl/world.py).
--
-- One game = one episode. It ends when the player dies (or stops existing, e.g. polymorph)
-- or after noita_rl.world_frames game frames. Then it stays ended: Python starts a new game,
-- with a new noita_rl.world_seed, for the next episode. Fatal damage never opens the death
-- screen (wait_for_kill_flag_on_death), so the last observation is always delivered.
--
-- The observation is the same packet as in rooms (agent.lua), so any agent can play:
--   x, y         position relative to where the player spawned (the packet clamps at
--                about +-3276 px; the real depth is in the stats file)
--   objective    "survive" and no goal: the real game has no goal marker
--   enemies/gold the nearest ones within NEARBY px, found by tag
--   reward       for training (W.reward): + per px of new underground depth (the benchmark's
--                score), + a little per px of new ground covered sideways (to find the way
--                in at all; ground covered west of the spawn counts `west` times, 0 = east
--                only: the Mines entrance is east), - a fixed amount for dying, so dying
--                always costs more than running out of time.
--                Scales: noita_rl.world_reward_{depth,explore,death,west}.
-- What the benchmark scores goes to a stats file in the channel directory, rewritten at
-- every decision frame before the observation (key=value lines, see W.write_stats).
NoitaWorld = {}
local W = NoitaWorld
local A = NoitaAgent

W.NEARBY = 256          -- world px: enemies and gold this close are sensed
W.STATS_FILE = "noita_rl_world.txt"
W.BIOME_EVERY = 10      -- frames between biome samples
W.DEFAULT_FRAMES = 5 * 60 * 60
-- What Noita's biome map calls the open air around the start (the mountain, the lake):
-- depth there is not progress, so the score only counts depth reached anywhere else.
W.SURFACE = "_EMPTY_"
W.REWARD = {depth = 0.01, explore = 0.001, death = 5, west = 1}
W.DAMAGE_SCRIPT = "mods/noita_rl/files/agent/damage_log.lua"
W.LAST_DAMAGE = "noita_rl.last_damage" -- a global (damage_log.lua sets it, write_stats reads it)

local function first(entity, kind)
    return EntityGetFirstComponentIncludingDisabled(entity, kind)
end

local function controls_enabled(player, enabled)
    local control = player and EntityGetIsAlive(player) and first(player, "ControlsComponent")
    if control then ComponentSetValue2(control, "enabled", enabled) end
    return control
end

local function biome_at(x, y)
    local ok, name = pcall(BiomeMapGetName, x, y)
    if ok and type(name) == "string" and name ~= "" then return name end
    return "?"
end

local function stat(name)
    local ok, value = pcall(StatsGetValue, name)
    if ok and value ~= nil then return tostring(value) end
    return ""
end

function W.new(channel)
    local frames = math.floor(tonumber(ModSettingGet("noita_rl.world_frames")) or W.DEFAULT_FRAMES)
    local scales = {}
    for key, default in pairs(W.REWARD) do
        scales[key] = tonumber(ModSettingGet("noita_rl.world_reward_" .. key)) or default
    end
    return {channel = channel, max_frames = math.max(1, frames), seed = ModSettingGet("noita_rl.world_seed"),
            scales = scales, episode_return = 0,
            control_state = {}, biomes = {}, biome_order = {}, buttons = 0, aim_x = 0, aim_y = 0,
            overlay = ModSettingGet("noita_rl.agent_overlay") ~= false}
end

-- The player spawned: start the episode (the first spawn only; a game is one episode).
function W.spawn(w, player)
    if w.player then return end
    w.player = player
    local damage = first(player, "DamageModelComponent")
    if damage then ComponentSetValue2(damage, "wait_for_kill_flag_on_death", true) end
    -- What hurt the player last (damage_log.lua), written to the stats file: a death's cause.
    GlobalsSetValue(W.LAST_DAMAGE, "")
    EntityAddComponent2(player, "LuaComponent", {script_damage_received = W.DAMAGE_SCRIPT, execute_every_n_frame = -1})
    controls_enabled(player, false)
    w.ox, w.oy = EntityGetTransform(player)
    w.start_frame = GameGetFrameNum()
    w.max_y, w.min_x, w.max_x = w.oy, w.ox, w.ox
    w.underground_y = nil -- deepest y away from the surface biome (nil: never left it)
    w.deepest_biome = biome_at(w.ox, w.oy)
end

function W.pre_update(w)
    local control = controls_enabled(w.player, false)
    if not control then return end
    if not w.done and GameGetFrameNum() > w.start_frame + 1 then
        w.buttons, w.aim_x, w.aim_y = A.apply_controls(w.player, control, w.control_state,
            w.channel and w.channel.mask)
    else
        A.release_controls(control, w.control_state)
        w.buttons, w.aim_x, w.aim_y = 0, 0, 0
    end
end

local function track(w, x, y, now)
    if y > w.max_y then
        w.max_y = y
    end
    if not w.underground_y or y > w.underground_y then
        local biome = biome_at(x, y)
        if biome ~= W.SURFACE then
            w.underground_y = y
            w.deepest_biome = biome
        end
    end
    if x < w.min_x then w.min_x = x end
    if x > w.max_x then w.max_x = x end
    if (now - w.start_frame) % W.BIOME_EVERY == 0 then
        local biome = biome_at(x, y)
        if not w.biomes[biome] then
            w.biomes[biome] = now - w.start_frame
            table.insert(w.biome_order, biome)
        end
    end
end

function W.write_stats(w, s)
    if not w.channel then return end
    local visited = {}
    for _, biome in ipairs(w.biome_order) do table.insert(visited, biome .. "@" .. w.biomes[biome]) end
    local lines = {
        "seed=" .. tostring(w.seed), "game_seed=" .. stat("world_seed"), "frame=" .. s.steps, "max_frames=" .. w.max_frames,
        "terminal=" .. (w.done and 1 or 0), "reason=" .. s.reason,
        "spawn_x=" .. w.ox, "spawn_y=" .. w.oy, "x=" .. (w.x or w.ox), "y=" .. (w.y or w.oy),
        "max_depth=" .. (w.max_y - w.oy),
        "underground_depth=" .. (w.underground_y and math.max(0, w.underground_y - w.oy) or 0), "min_x=" .. (w.min_x - w.ox), "max_x=" .. (w.max_x - w.ox),
        "hp=" .. s.hp, "max_hp=" .. s.max_hp, "gold=" .. s.gold,
        "biome=" .. (w.biome or "?"), "deepest_biome=" .. w.deepest_biome,
        "biomes=" .. table.concat(visited, ","),
        "enemies_killed=" .. stat("enemies_killed"), "damage_taken=" .. stat("damage_taken"),
        "episode_return=" .. w.episode_return,
        "last_damage=" .. GlobalsGetValue(W.LAST_DAMAGE, ""),
    }
    local file = io.open(w.channel.dir .. W.STATS_FILE, "wb")
    if not file then return end
    file:write(table.concat(lines, "\n") .. "\n")
    file:close()
end

-- Ground covered sideways, for the explore reward: west of the spawn counts `west` times.
function W.width(w)
    return (w.max_x - w.ox) + w.scales.west * (w.ox - w.min_x)
end

-- This frame's reward, from what track() just measured (before/after of the extents).
function W.reward(w, before, died)
    local sc = w.scales
    local depth = w.underground_y and math.max(0, w.underground_y - w.oy) or 0
    local width = W.width(w)
    local reward = sc.depth * (depth - before.depth) + sc.explore * (width - before.width)
    if died then reward = reward - sc.death end
    return reward
end

local function blank_sense(w)
    -- No player to measure (it stopped existing): the last known state, terminal.
    local s = w.last or {x = 0, y = 0, vx = 0, vy = 0, on_ground = false, hp = 0, max_hp = 0, gold = 0,
        mana = 0, mana_max = 0, has_goal = false, in_goal = false, goal_dx = 0, goal_dy = 0, goal_dist = 0,
        enemies_alive = 0, gold_left = 0, enemies = {}, golds = {}, rays = {}, liquid_rays = {}}
    for i = 1, A.RAYS do s.rays[i] = s.rays[i] or 0; s.liquid_rays[i] = s.liquid_rays[i] or 0 end
    s.hp = 0
    return s
end

function W.update(w, gui)
    if not w.player then return end
    local now = GameGetFrameNum()
    local alive = EntityGetIsAlive(w.player)
    local s
    local before = {depth = w.underground_y and math.max(0, w.underground_y - w.oy) or 0, width = W.width(w)}
    if alive then
        s = A.sense({player = w.player, room = {}, ox = w.ox, oy = w.oy, nearby = W.NEARBY, model = EditorModel})
        local x, y = EntityGetTransform(w.player)
        w.x, w.y, w.biome = x, y, biome_at(x, y)
        if not w.done then track(w, x, y, now) end
        w.last = s
    else
        s = blank_sense(w)
    end
    local reward = 0
    if not w.done then
        local steps = now - w.start_frame
        local reason
        if not alive or s.hp <= 0.04 then reason = A.REASON.died
        elseif steps >= w.max_frames then reason = A.REASON.timeout end
        if reason then w.done = {reason = reason, frame = now, steps = steps} end
        reward = W.reward(w, before, reason == A.REASON.died)
        w.episode_return = w.episode_return + reward
    end
    s.frame, s.episode, s.cmd_seq = now, 1, 0
    s.room_index, s.room_count, s.attempt, s.objective = 1, 1, 1, 4 -- objective: survive
    s.terminal, s.reason = w.done ~= nil, w.done and w.done.reason or 0
    s.steps = w.done and w.done.steps or (now - w.start_frame)
    s.max_steps = w.max_frames
    s.reward, s.episode_return, s.overlay = reward, w.episode_return, w.overlay
    s.buttons, s.aim_x, s.aim_y = w.buttons or 0, w.aim_x or 0, w.aim_y or 0
    local bytes = A.pack(s)
    local top = A.draw_strip(gui, bytes)
    if w.overlay and alive then
        A.draw_overlay(gui, s, w.x, w.y, top, {room = "world seed " .. tostring(w.seed),
            objective = w.biome or "", reason = w.done and (w.done.reason == A.REASON.died and "died" or "time up") or "",
            buttons = ""})
    end
    if w.channel then
        W.write_stats(w, s)
        A.exchange(w.channel, bytes, now, w.done ~= nil and w.done.frame == now)
    end
end
