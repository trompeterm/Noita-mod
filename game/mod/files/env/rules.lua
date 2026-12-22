NoitaRules = {}

function NoitaRules.room_result(room, ox, oy)
    local E, M = NoitaRl.E, NoitaRl.M
    local run = E.run
    local steps = GameGetFrameNum() - E.play_frame
    local objective = M.objectives[room.objective].id
    local seconds = string.format("%.1f s", steps / 60)
    local damage = NoitaRl.component("DamageModelComponent")
    local x, y = EntityGetTransform(E.player)

    if damage and ComponentGetValue2(damage, "hp") <= 0.04 then return false, "died", 2 end
    local world = ModSettingGet("noita_rl.world") or "skills"
    if world == "mines" then
        local name = BiomeMapGetName(x, y) or ""
        local hp = damage and ComponentGetValue2(damage, "hp") or 0
        if M.in_holy_mountain(name) and hp > 0.1 then
            local row = math.floor(y / 512)
            if run.holy_row ~= row then
                run.holy_row = row
                run.holy_count = (run.holy_count or 0) + 1
            end
            local need = tonumber(ModSettingGet("noita_rl.mines_win_holy")) or 1
            if run.holy_count >= need then
                return true, "holy mountain " .. run.holy_count, 5
            end
        end
        if steps >= M.mines_max_steps then
            return false, "timed out after " .. seconds, 4
        end
        return nil, math.ceil((M.mines_max_steps - steps) / 60)
    end
    if M.outside(room, ox, oy, x, y) then return false, "left the room", 3 end
    if objective == "reach_goal" then
        if M.in_goal_world(room, ox, oy, x, y) then return true, "reached goal in " .. seconds, 1 end
    elseif objective == "kill_all" then
        local alive = 0
        for _, spawned in ipairs(E.spawned) do
            if M.entities[spawned.kind].enemy and EntityGetIsAlive(spawned.entity) then alive = alive + 1 end
        end
        if alive == 0 then return true, "all enemies killed in " .. seconds, 1 end
    elseif objective == "collect_gold" then
        local _, gold = M.counts(room)
        local wallet = NoitaRl.component("WalletComponent")
        if wallet and ComponentGetValue2(wallet, "money") >= gold then
            return true, "collected all gold in " .. seconds, 1
        end
    end
    if steps >= M.max_steps(room) then
        if objective == "survive" then return true, "survived " .. seconds, 1 end
        return false, "timed out after " .. seconds, 4
    end
    return nil, M.time_limits[room.time] - math.floor(steps / 60)
end

function NoitaRules.agent_reward(run, room, success)
    local E, M = NoitaRl.E, NoitaRl.M
    local world = ModSettingGet("noita_rl.world") or "skills"
    local rewards, reward
    if world == "mines" then
        rewards = M.mines_rewards
        local _, y = EntityGetTransform(E.player)
        local phi = M.mines_depth_scale * math.max(0, y) / 512
        local prev = run.last_phi or 0
        reward = 0
        if y < 0 then
            reward = rewards.per_step
        end
        reward = reward + (phi - prev)
        run.last_phi = phi
    else
        rewards = M.rewards[M.objectives[room.objective].id]
        reward = rewards.per_step
        if M.objectives[room.objective].id == "reach_goal" then
            local ox, oy = 0, 0
            if not (E.agent and #run.rooms == 1) then ox, oy = M.room_origin(run.index) end
            local x, y = EntityGetTransform(E.player)
            local distance = M.goal_distance(room, ox, oy, x, y)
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
    if world == "mines" and hp <= 0.04 then
        reward = reward - (run.last_phi or 0)
    end
    local wallet = NoitaRl.component("WalletComponent")
    local gold = wallet and ComponentGetValue2(wallet, "money") or 0
    if gold > run.last_gold then reward = reward + rewards.pickup_gold * (gold - run.last_gold) end
    run.last_gold = gold
    local alive_now = 0
    for _, spawned in ipairs(E.spawned) do
        if M.entities[spawned.kind].enemy and EntityGetIsAlive(spawned.entity) then alive_now = alive_now + 1 end
    end
    local enemies = M.counts(room)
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