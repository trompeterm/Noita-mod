NoitaWorkshop = {}

local REROLL_COST = 50
local SHOP_PRICES = {80, 120, 60, 200, 90, 150}

function NoitaWorkshop.new()
    return {
        perks = {"HEAVY_SHOT", "BREATHLESS", "EXTRA_HP"},
        picked = {},
        rerolls = 0,
        shop_bought = {},
        steps = 0,
    }
end

local function wallet_gold(player)
    local wallet = EntityGetFirstComponentIncludingDisabled(player, "WalletComponent")
    if not wallet then return 0 end
    return ComponentGetValue2(wallet, "money") or 0
end

function NoitaWorkshop.legal(state, player)
    if not state then return 0 end
    local gold = wallet_gold(player)
    local mask = 1
    for i = 0, 2 do
        if state.perks[i + 1] and not state.picked[i + 1] then
            mask = mask + 2 ^ i
        end
    end
    if gold >= REROLL_COST and state.rerolls < 3 then
        mask = mask + 8
    end
    for j = 0, 5 do
        if not state.shop_bought[j + 1] and gold >= SHOP_PRICES[j + 1] then
            mask = mask + 2 ^ (9 + j)
        end
    end
    return mask
end

local function pick_perk(state, index)
    if not state.perks[index] or state.picked[index] then return false end
    state.picked[index] = true
    return true
end

local function buy_shop(state, player, index)
    if state.shop_bought[index] then return false end
    local price = SHOP_PRICES[index]
    local gold = wallet_gold(player)
    if gold < price then return false end
    edit_component(player, "WalletComponent", function(_, vars)
        vars.money = gold - price
    end)
    state.shop_bought[index] = true
    return true
end

function NoitaWorkshop.apply(state, player, op)
    if not state then return false end
    state.steps = state.steps + 1
    if op == 0 then return true end
    if op >= 1 and op <= 3 then return pick_perk(state, op) end
    if op == 4 then
        local gold = wallet_gold(player)
        if gold < REROLL_COST or state.rerolls >= 3 then return false end
        edit_component(player, "WalletComponent", function(_, vars)
            vars.money = gold - REROLL_COST
        end)
        state.perks = {"TELEPORT", "IRON_STOMACH", "WAND_EXPERIMENTER"}
        state.picked = {}
        state.rerolls = state.rerolls + 1
        return true
    end
    if op >= 5 and op <= 10 then return buy_shop(state, player, op - 4) end
    return false
end

function NoitaWorkshop.reward(state, op)
    if op == 0 then return 0.5 end
    if op >= 1 and op <= 3 then return 1.0 end
    if op == 4 then return -0.1 end
    if op >= 5 and op <= 10 then return 0.3 end
    return 0.0
end