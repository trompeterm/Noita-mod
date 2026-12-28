NoitaRules = {}

local function spawned_enemy(spawned)
    if spawned.role then return spawned.role == "enemy" end
    local info = NoitaRl.M.entities[spawned.kind]
    return info and info.enemy
end

local function room_gold(room)
    if room.level and not room.level.legacy then
        local _, gold = NoitaLevel.counts(room.level)
        return gold
    end
    local _, gold = NoitaRl.M.counts(room)
    return gold
end

function NoitaRules.room_result(room, ox, oy)
    local E, M = NoitaRl.E, NoitaRl.M
    local run = E.run
    local steps = GameGetFrameNum() - E.play_frame
    local objective = M.objectives[room.objective].id
    local seconds = string.format("%.1f s", steps / 60)
    local damage = NoitaRl.component("DamageModelComponent")
    local x, y = EntityGetTransform(E.player)
    local level = room.level

    local world = ModSettingGet("noita_rl.world") or "skills"
    if world == "mines" and (GameHasFlagRun("ending_game_completed") or M.in_the_work(BiomeMapGetName(x, y))) then
        return true, "the work", 5
    end
    if damage and ComponentGetValue2(damage, "hp") <= 0.04 then return false, "died", 2 end
    if world == "mines" then
        if steps >= M.mines_max_steps then
            return false, "timed out after " .. seconds, 4
        end
        return nil, math.ceil((M.mines_max_steps - steps) / 60)
    end
    local outside = level and NoitaLevel.outside(level, ox, oy, x, y) or M.outside(room, ox, oy, x, y)
    if outside then return false, "left the room", 3 end
    local needs = level and NoitaLevel.needs(level) or {objective}
    local unmet = 0
    for _, id in ipairs(needs) do
        local met = true
        if id == "reach_goal" then
            met = level and NoitaLevel.in_goal_world(level, ox, oy, x, y) or M.in_goal_world(room, ox, oy, x, y)
        elseif id == "kill_all" then
            local alive = 0
            for _, spawned in ipairs(E.spawned) do
                if spawned_enemy(spawned) and EntityGetIsAlive(spawned.entity) then alive = alive + 1 end
            end
            met = alive == 0
        elseif id == "collect_gold" then
            local wallet = NoitaRl.component("WalletComponent")
            met = wallet ~= nil and ComponentGetValue2(wallet, "money") >= room_gold(room)
        elseif id == "survive" then
            met = false
        end
        if not met then unmet = unmet + 1 end
    end
    local limit = level and NoitaLevel.max_steps(level) or M.max_steps(room)
    if unmet == 0 and objective ~= "survive" then
        return true, "solved in " .. seconds, 1
    end
    if steps >= limit then
        if objective == "survive" then return true, "survived " .. seconds, 1 end
        return false, "timed out after " .. seconds, 4
    end
    return nil, math.ceil((limit - steps) / 60)
end

local HIT_SCRIPT, HIT_KEY = "mods/noita_rl/files/env/hit.lua", "noita_rl_hit_"

local function hit_by_player(entity)
    local hit = GlobalsGetValue(HIT_KEY .. entity, "") ~= ""
    if hit then GlobalsSetValue(HIT_KEY .. entity, "") end
    return hit
end

local function enemy_damage(run)
    local seen, damage, own, kills = {}, 0, 0, 0
    for _, enemy in ipairs((NoitaAgent.live_targets(NoitaRl.E.player, NoitaAgent.TARGET_RANGE))) do
        if not EntityHasTag(enemy.entity, "noita_rl_tracked") then
            EntityAddTag(enemy.entity, "noita_rl_tracked")
            EntityAddComponent2(enemy.entity, "LuaComponent",
                {script_damage_received = HIT_SCRIPT, execute_every_n_frame = -1})
        end
        local lost = math.max(0, (run.enemies[enemy.entity] or enemy.hp) - enemy.hp)
        damage = damage + lost
        if hit_by_player(enemy.entity) then own = own + lost end
        seen[enemy.entity] = enemy.hp
    end
    for entity, hp in pairs(run.enemies) do
        if not seen[entity] and not EntityGetIsAlive(entity) then
            damage = damage + hp
            if hit_by_player(entity) then own, kills = own + hp, kills + 1 end
        end
    end
    run.enemies = seen
    run.own_damage, run.own_kills = run.own_damage + own, run.own_kills + kills
    return damage, own, kills
end

local OWN_BLAST = "noita_rl_own_blast"

function NoitaRules.watch_own_blast(player)
    GlobalsSetValue(OWN_BLAST, "0")
    if EntityGetFirstComponentIncludingDisabled(player, "LuaComponent", OWN_BLAST) then return end
    EntityAddComponent2(player, "LuaComponent", {
        _tags = OWN_BLAST, execute_every_n_frame = -1,
        script_damage_received = "mods/noita_rl/files/env/own_blast.lua",
    })
end

function NoitaRules.perks(player)
    local count = 0
    for _, child in ipairs(EntityGetAllChildren(player) or {}) do
        if EntityHasTag(child, "perk_entity") then count = count + 1 end
    end
    return count
end

function NoitaRules.agent_reward(run, room, success)
    local E, M = NoitaRl.E, NoitaRl.M
    local world = ModSettingGet("noita_rl.world") or "skills"
    local rewards, reward
    if world == "mines" or M.is_mine_room(room) then
        rewards = M.mines_rewards
        local phi = M.depth_phi(room, EntityGetTransform(E.player))
        local damage, own, kills = enemy_damage(run)
        reward = math.max(0, phi - run.best_phi) + rewards.per_step
        if ModSettingGet("noita_rl.fight") then
            reward = reward + rewards.enemy_damage * own + rewards.own_kill * kills
        elseif ModSettingGet("noita_rl.fair") then
            reward = reward + rewards.enemy_damage * own
        else
            reward = reward + rewards.enemy_damage * damage
        end
        run.best_phi = math.max(phi, run.best_phi)
    else
        rewards = room.level and NoitaLevel.rewards(room.level, M) or M.rewards[M.objectives[room.objective].id]
        reward = rewards.per_step
        if M.objectives[room.objective].id == "reach_goal" then
            local ox, oy = 0, 0
            if not (E.agent and #run.rooms == 1) then ox, oy = M.room_origin(run.index) end
            local x, y = EntityGetTransform(E.player)
            local distance = room.level and NoitaLevel.goal_distance(room.level, ox, oy, x, y)
                or M.goal_distance(room, ox, oy, x, y)
            if distance and run.last_goal_distance then
                reward = reward + M.goal_progress_scale * (run.last_goal_distance - distance)
            end
            run.last_goal_distance = distance
        end
    end
    local damage = NoitaRl.component("DamageModelComponent")
    local hp = damage and ComponentGetValue2(damage, "hp") or 0
    if ModSettingGet("noita_rl.health") then
        reward = reward + M.health_value * (math.sqrt(math.max(0, hp) / 4) - math.sqrt(run.last_hp / 4))
    elseif hp < run.last_hp - 0.0001 or ModSettingGet("noita_rl.heal") then
        local cost = ModSettingGet("noita_rl.fair") and -rewards.enemy_damage or rewards.damage_taken
        reward = reward + cost * (run.last_hp - hp)
    end
    if run.own_blast_cost > 0 then
        local blast = tonumber(GlobalsGetValue(OWN_BLAST, "0"))
        reward = reward - run.own_blast_cost * math.min(blast, math.max(0, run.last_hp - math.max(0, hp)))
        GlobalsSetValue(OWN_BLAST, "0")
    end
    run.last_hp = math.max(0, hp)
    local wallet = NoitaRl.component("WalletComponent")
    local gold = wallet and ComponentGetValue2(wallet, "money") or 0
    if gold > run.last_gold then reward = reward + rewards.pickup_gold * (gold - run.last_gold) end
    run.last_gold = gold
    if world == "mines" and ModSettingGet("noita_rl.shop") then
        local perks = NoitaRules.perks(E.player)
        if perks > run.perks then reward = reward + M.perk_reward end
        run.perks = math.max(run.perks, perks)
    end
    local alive_now = 0
    for _, spawned in ipairs(E.spawned) do
        if spawned_enemy(spawned) and EntityGetIsAlive(spawned.entity) then alive_now = alive_now + 1 end
    end
    local enemies = room.level and select(1, NoitaLevel.counts(room.level)) or M.counts(room)
    local kills = enemies - alive_now
    if kills > run.kills then reward = reward + rewards.enemy_kill * (kills - run.kills) end
    run.kills = kills
    if success then reward = reward + rewards.goal_reached end
    if E.in_workshop and run.workshop_reward then
        reward = reward + run.workshop_reward
        run.workshop_reward = 0
    end
    return reward
end