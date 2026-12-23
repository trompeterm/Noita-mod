NoitaRules = {}

function NoitaRules.room_result(room, ox, oy)
    local E, M = NoitaRl.E, NoitaRl.M
    local steps = GameGetFrameNum() - E.play_frame
    local seconds = string.format("%.1f s", steps / 60)
    local damage = NoitaRl.component("DamageModelComponent")
    local x, y = EntityGetTransform(E.player)

    if GameHasFlagRun("ending_game_completed") or M.in_the_work(BiomeMapGetName(x, y)) then
        return true, "the work", 5
    end
    if damage and ComponentGetValue2(damage, "hp") <= 0.04 then return false, "died", 2 end
    if steps >= M.mines_max_steps then
        return false, "timed out after " .. seconds, 4
    end
    return nil, math.ceil((M.mines_max_steps - steps) / 60)
end

function NoitaRules.agent_reward(run, room, success)
    local E, M = NoitaRl.E, NoitaRl.M
    local rewards = M.mines_rewards
    local x, y = EntityGetTransform(E.player)
    local phi = M.mines_phi(x, y)
    local prev = run.last_phi or 0
    local reward = (phi - prev) + rewards.per_step
    run.last_phi = phi
    local damage = NoitaRl.component("DamageModelComponent")
    local hp = damage and ComponentGetValue2(damage, "hp") or 0
    if hp < run.last_hp - 0.0001 then
        reward = reward + rewards.damage_taken * (run.last_hp - hp)
    end
    run.last_hp = hp
    local wallet = NoitaRl.component("WalletComponent")
    local gold = wallet and ComponentGetValue2(wallet, "money") or 0
    if gold > run.last_gold then reward = reward + rewards.pickup_gold * (gold - run.last_gold) end
    run.last_gold = gold
    if success then reward = reward + rewards.goal_reached end
    if E.in_workshop and run.workshop_reward then
        reward = reward + run.workshop_reward
        run.workshop_reward = 0
    end
    return reward
end
