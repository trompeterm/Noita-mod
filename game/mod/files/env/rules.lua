NoitaRules = {}

function NoitaRules.spawned_enemy(spawned)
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
                if NoitaRules.spawned_enemy(spawned) and EntityGetIsAlive(spawned.entity) then alive = alive + 1 end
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

function NoitaRules.shot_has_target(run)
    local E, settings = NoitaRl.E, NoitaRl.M.aimed_shot_bonus
    if run.rewarded_shots >= settings.max_shots
        or GameGetFrameNum() + 1 - run.last_rewarded_shot < settings.cooldown_frames
        or not run.shot_targets then return false end
    local x, y = EntityGetTransform(E.player)
    local aim_x, aim_y = E.aim_x or 0, E.aim_y or 0
    for _, enemy in ipairs(run.shot_targets) do
        if enemy.dist > NoitaAgent.RAY_RANGE then break end
        local dx, dy = enemy.dx, enemy.dy
        local length = math.sqrt(dx * dx + dy * dy)
        if length > 0 and aim_x * dx + aim_y * dy >= settings.aim_cos * length
            and not RaytraceSurfaces(x, y - 4, x + dx, y - 4 + dy) then
            return true
        end
    end
    return false
end

function NoitaRules.combat_stall_cost(run, x, y, frame)
    local settings = NoitaRl.M.combat_stall_penalty
    if run.nearby_enemies == 0 then
        run.stall_frame = nil
        return 0
    end
    if not run.stall_frame
        or (x - run.stall_x)^2 + (y - run.stall_y)^2 > settings.radius^2 then
        run.stall_x, run.stall_y, run.stall_frame = x, y, frame
        return 0
    end
    if frame - run.stall_frame >= settings.grace_frames then return settings.per_frame end
    return 0
end

function NoitaRules.agent_reward(run, room, success)
    local E, M = NoitaRl.E, NoitaRl.M
    local world = ModSettingGet("noita_rl.world") or "skills"
    local rewards, reward
    if world == "mines" then
        rewards = M.mines_rewards
        local x, y = EntityGetTransform(E.player)
        local phi = M.mines_phi(y)
        local prev = run.last_phi or 0
        reward = (phi - prev) + rewards.per_step
        run.last_phi = phi
        if run.forest_progress_reward and not run.entered_mines then
            local biome = M.biome_id(BiomeMapGetName(x, y))
            run.entered_mines = biome == 12 or biome == 3
            local forest_phi = run.entered_mines and M.forest_progress.reward or M.forest_phi(x)
            reward = reward + forest_phi - run.last_forest_phi
            run.last_forest_phi = forest_phi
        end
    else
        rewards = room.level and NoitaLevel.rewards(room.level, M) or M.rewards[M.objectives[room.objective].id]
        reward = rewards.per_step
        if not run.exit_only_reward and M.objectives[room.objective].id == "reach_goal" then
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
    if hp < run.last_hp - 0.0001 then
        reward = reward + rewards.damage_taken * (run.last_hp - hp)
    end
    run.last_hp = hp
    local wallet = NoitaRl.component("WalletComponent")
    local gold = wallet and ComponentGetValue2(wallet, "money") or 0
    if gold > run.last_gold then
        local rate = rewards.pickup_gold
        if run.contextual_rewards and run.nearby_gold and run.nearby_enemies == 0 then
            rate = rate + M.contextual_rewards.quiet_gold * M.rewards.collect_gold.pickup_gold
        end
        reward = reward + rate * (gold - run.last_gold)
    end
    run.last_gold = gold
    local alive_now = 0
    for _, spawned in ipairs(E.spawned) do
        if NoitaRules.spawned_enemy(spawned) and EntityGetIsAlive(spawned.entity) then alive_now = alive_now + 1 end
    end
    local enemies = room.level and select(1, NoitaLevel.counts(room.level)) or M.counts(room)
    local kills = enemies - alive_now
    if kills > run.kills then
        local rate = rewards.enemy_kill
        if run.contextual_rewards then
            local weights = M.contextual_rewards
            local combat = weights.combat_per_enemy * math.min(run.nearby_enemies, weights.max_combat_enemies)
            rate = rate + combat * M.rewards.kill_all.enemy_kill
        end
        reward = reward + rate * (kills - run.kills)
    end
    run.kills = kills
    if run.damage_bonus then
        local settings = M.projectile_damage_bonus
        local damage = tonumber(GlobalsGetValue("noita_rl.projectile_damage", "0"))
        local bonus = math.min(settings.max_reward, damage * settings.per_hp)
        reward = reward + (bonus - run.damage_bonus)
        run.damage_bonus = bonus
    end
    if run.counterattack_bonus then
        local settings = M.counterattack_bonus
        local damage = tonumber(GlobalsGetValue("noita_rl.counterattack_damage", "0"))
        local bonus = math.min(settings.max_reward, damage * settings.per_hp)
        reward = reward + bonus - run.counterattack_bonus
        run.counterattack_bonus = bonus
    end
    if run.combat_stall_penalty then
        local x, y = EntityGetTransform(E.player)
        reward = reward + NoitaRules.combat_stall_cost(run, x, y, GameGetFrameNum())
    end
    if run.shot_has_target then
        local frame = GameGetFrameNum()
        if tonumber(GlobalsGetValue("noita_rl.wand_shot_frame", "-1")) == frame then
            run.rewarded_shots = run.rewarded_shots + 1
            run.last_rewarded_shot = frame
            reward = reward + M.aimed_shot_bonus.reward
        end
    end
    if success then reward = reward + rewards.goal_reached end
    if E.in_workshop and run.workshop_reward then
        reward = reward + run.workshop_reward
        run.workshop_reward = 0
    end
    return reward
end
