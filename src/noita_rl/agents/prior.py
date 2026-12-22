import math

import numpy as np

from noita_rl.agents.base import Agent
from noita_rl.agents.registry import register_agent
from noita_rl.combat import (
    ACTION_HEAD_SIZES,
    ALT_KICK,
    FIRE_OFF,
    FIRE_ON,
    MOVE_LEFT,
    MOVE_RIGHT,
    SHOP_HEAD_INDEX,
    VERT_DOWN,
    VERT_UP,
    WorkshopOp,
    idle_combat_action,
    in_workshop_obs,
)
from noita_rl.spaces import Material, SensorView

_PRIOR = 6.0
_LAVA = float(Material.LAVA) / float(Material.GOLD)
_LAVA_SLACK = 0.05
_EMPTY = 1e-5
_FIGHT_RANGE = 0.85
_MANA_FIRE = 0.05
_KICK_RANGE = 0.12
_STRAFE = 0.08
_GOLD_SAFE = 0.45
_GOLD_DX = 0.05
_GOLD_DY = 0.1
_HOLE = 0.35
_SIDE_OPEN = 0.2
_HOP = 0.15
_RIGHT_BIAS = 0.12
_LIQUID_PAD = 0.15
_DOWN = 4
_DOWN_RIGHT = 3
_DOWN_LEFT = 5
_RIGHT = 0
_LEFT = 8
_AIM_BIN = 2
_AIM_RADIUS = 3
_AIM_BINS = 24
_MID_AIM = 1


def _aim_bin(dx: float, dy: float) -> int:
    return round(math.atan2(dy, dx) / (math.pi / 12.0)) % _AIM_BINS


def _clearance(view: SensorView, index: int) -> float:
    if float(view.ray_materials[index]) >= _LAVA - _LAVA_SLACK:
        return 0.0
    return min(float(view.rays[index]), float(view.liquid[index]) + _LIQUID_PAD)


def _nearest_enemy(view: SensorView) -> tuple[float, float, float] | None:
    best: tuple[float, float, float] | None = None
    best_d = 9.0
    for slot in view.enemies:
        dx, dy, hp = float(slot[0]), float(slot[1]), float(slot[2])
        if hp <= 0.0 and abs(dx) + abs(dy) <= _EMPTY:
            continue
        dist = math.hypot(dx, dy)
        if dist < best_d:
            best_d = dist
            best = (dx, dy, dist)
    return best


def _nearest_gold(view: SensorView) -> tuple[float, float, float] | None:
    best: tuple[float, float, float] | None = None
    best_d = 9.0
    for slot in view.golds:
        dx, dy, present = float(slot[0]), float(slot[1]), float(slot[2])
        if present <= 0.0:
            continue
        dist = math.hypot(dx, dy)
        if dist < best_d:
            best_d = dist
            best = (dx, dy, dist)
    return best


def _prior_lava(heads: list[np.ndarray], view: SensorView) -> None:
    move, vert = heads[0], heads[1]
    left = _clearance(view, _LEFT)
    right = _clearance(view, _RIGHT)
    vert[VERT_UP] = _PRIOR
    move[MOVE_LEFT if left > right else MOVE_RIGHT] = _PRIOR


def _prior_fight(
    heads: list[np.ndarray], view: SensorView, enemy: tuple[float, float, float]
) -> None:
    move, vert, aim, radius, fire, alt = heads[0], heads[1], heads[2], heads[3], heads[4], heads[5]
    dx, dy, dist = enemy
    aim[_aim_bin(dx, dy)] = _PRIOR
    radius[_MID_AIM] = _PRIOR
    if view.mana > _MANA_FIRE:
        fire[FIRE_ON] = _PRIOR
    if dist < _KICK_RANGE:
        alt[ALT_KICK] = _PRIOR
        move[MOVE_LEFT if dx > 0 else MOVE_RIGHT] = _PRIOR
    elif dx > _STRAFE:
        move[MOVE_RIGHT] = _PRIOR * 0.4
    elif dx < -_STRAFE:
        move[MOVE_LEFT] = _PRIOR * 0.4
    if not view.on_ground:
        vert[VERT_UP] = _PRIOR * 0.4


def _prior_gold(
    heads: list[np.ndarray], view: SensorView, gold: tuple[float, float, float]
) -> None:
    move, vert = heads[0], heads[1]
    dx, dy, _dist = gold
    if dx > _GOLD_DX:
        move[MOVE_RIGHT] = _PRIOR
    elif dx < -_GOLD_DX:
        move[MOVE_LEFT] = _PRIOR
    if dy > _GOLD_DY:
        vert[VERT_DOWN] = _PRIOR * 0.5
    elif dy < -_GOLD_DY and view.on_ground:
        vert[VERT_UP] = _PRIOR


def _prior_move(heads: list[np.ndarray], view: SensorView) -> None:
    move, vert, aim = heads[0], heads[1], heads[2]
    down = _clearance(view, _DOWN)
    left = _clearance(view, _LEFT)
    right = _clearance(view, _RIGHT)
    down_left = _clearance(view, _DOWN_LEFT)
    down_right = _clearance(view, _DOWN_RIGHT)
    if down > _HOLE:
        go_right = down_right + _RIGHT_BIAS >= down_left
        move[MOVE_RIGHT if go_right else MOVE_LEFT] = _PRIOR * 0.7
        if view.on_ground:
            vert[VERT_UP] = _PRIOR * 0.5
        else:
            vert[VERT_DOWN] = _PRIOR * 0.4
        aim[_aim_bin(0.2, 1.0)] = _PRIOR * 0.3
    elif down_right + _RIGHT_BIAS >= down_left:
        move[MOVE_RIGHT] = _PRIOR
        if view.on_ground:
            vert[VERT_UP] = _PRIOR * 0.8
    elif down_left > _SIDE_OPEN + _RIGHT_BIAS:
        move[MOVE_LEFT] = _PRIOR
        if view.on_ground:
            vert[VERT_UP] = _PRIOR * 0.6
    else:
        if left > right + _RIGHT_BIAS and right < _SIDE_OPEN:
            move[MOVE_LEFT] = _PRIOR
        else:
            move[MOVE_RIGHT] = _PRIOR
        if view.on_ground:
            vert[VERT_UP] = _PRIOR * 0.7
        elif down > _HOP:
            vert[VERT_DOWN] = _PRIOR * 0.4


def prior_logits(obs: np.ndarray) -> list[np.ndarray]:
    heads = [np.zeros(size, dtype=np.float32) for size in ACTION_HEAD_SIZES]
    view = SensorView.from_obs(obs)
    if view.in_workshop:
        heads[SHOP_HEAD_INDEX][int(WorkshopOp.PICK_PERK_2)] = _PRIOR
        heads[SHOP_HEAD_INDEX][int(WorkshopOp.DONE)] = _PRIOR * 0.5
        return heads
    enemy = _nearest_enemy(view)
    gold = _nearest_gold(view)
    lava_below = float(view.ray_materials[_DOWN]) >= _LAVA - _LAVA_SLACK
    if lava_below:
        _prior_lava(heads, view)
    elif enemy is not None and enemy[2] < _FIGHT_RANGE:
        _prior_fight(heads, view, enemy)
    elif gold is not None and (enemy is None or enemy[2] > _GOLD_SAFE):
        _prior_gold(heads, view, gold)
    else:
        _prior_move(heads, view)
    return heads


def prior_action(obs: np.ndarray) -> np.ndarray:
    logits = prior_logits(obs)
    action = idle_combat_action()
    if in_workshop_obs(obs):
        action[SHOP_HEAD_INDEX] = int(np.argmax(logits[SHOP_HEAD_INDEX]))
        return action
    for index, head in enumerate(logits):
        action[index] = int(np.argmax(head))
    if action[4] == FIRE_OFF:
        action[_AIM_BIN] = 0
        action[_AIM_RADIUS] = 0
    return action


@register_agent("prior")
class PriorAgent(Agent):
    def act(self, obs: np.ndarray, *, explore: bool = True) -> np.ndarray:
        del explore
        return prior_action(obs)
