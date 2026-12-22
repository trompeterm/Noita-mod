import math
from dataclasses import dataclass
from enum import IntEnum

import gymnasium as gym
import numpy as np

from noita_rl.spaces import BUTTONS


def _button_mask(buttons: list[str]) -> int:
    by_name = {button.value: index for index, button in enumerate(BUTTONS)}
    return sum(1 << by_name[name] for name in buttons)


class WorkshopOp(IntEnum):
    DONE = 0
    PICK_PERK_0 = 1
    PICK_PERK_1 = 2
    PICK_PERK_2 = 3
    REROLL_PERKS = 4
    BUY_SHOP_0 = 5
    BUY_SHOP_1 = 6
    BUY_SHOP_2 = 7
    BUY_SHOP_3 = 8
    BUY_SHOP_4 = 9
    BUY_SHOP_5 = 10


WORKSHOP_OP_COUNT = int(WorkshopOp.BUY_SHOP_5) + 1
COMBAT_HEAD_SIZES = (3, 3, 24, 3, 2, 5, 5)
ACTION_HEAD_SIZES = (*COMBAT_HEAD_SIZES, WORKSHOP_OP_COUNT)
COMBAT_HEADS = len(COMBAT_HEAD_SIZES)
SHOP_HEAD_INDEX = len(COMBAT_HEAD_SIZES)
AIM_RADIUS_PX = (32, 96, 192)
GAMMA_COMBAT = 0.995
GAMMA_WORKSHOP = 0.99
WORKSHOP_STEP_CAP = 16
_AIM_BIN_MOD = 24
_AIM_RADIUS_MOD = 3
_WAND_SLOT_CAP = 4

MOVE_IDLE, MOVE_LEFT, MOVE_RIGHT = 0, 1, 2
VERT_IDLE, VERT_UP, VERT_DOWN = 0, 1, 2
FIRE_OFF, FIRE_ON = 0, 1
ALT_NONE, ALT_KICK, ALT_INTERACT, ALT_SPRAY, ALT_THROW = 0, 1, 2, 3, 4
WAND_KEEP = 0

_BASE_SENSOR = 12
_STAIN_SENSOR = 4
_MATERIAL_SENSOR = 25
_IN_WORKSHOP_SENSOR_INDEX = _BASE_SENSOR + _STAIN_SENSOR + _MATERIAL_SENSOR
_DEPTH_SENSOR_INDEX = _IN_WORKSHOP_SENSOR_INDEX + 1
_WORKSHOP_SENSOR_ON = 0.5


@dataclass(frozen=True, slots=True)
class CombatHeadMask:
    move: bool = True
    vertical: bool = True
    aim_angle: bool = True
    aim_radius: bool = True
    fire: bool = True
    alt: bool = True
    wand: bool = True
    shop: bool = False

    def active_sizes(self) -> tuple[int, ...]:
        flags = (
            self.move,
            self.vertical,
            self.aim_angle,
            self.aim_radius,
            self.fire,
            self.alt,
            self.wand,
            self.shop,
        )
        return tuple(size for size, on in zip(ACTION_HEAD_SIZES, flags, strict=True) if on)


def combat_action_space() -> gym.spaces.MultiDiscrete:
    return gym.spaces.MultiDiscrete(np.asarray(ACTION_HEAD_SIZES, dtype=np.int64))


def in_workshop_obs(obs: np.ndarray) -> bool:
    return float(obs[_IN_WORKSHOP_SENSOR_INDEX]) > _WORKSHOP_SENSOR_ON


def workshop_action_space() -> gym.spaces.Discrete:
    return gym.spaces.Discrete(WORKSHOP_OP_COUNT)


def polar_aim_unit(aim_bin: int) -> tuple[float, float]:
    angle = (aim_bin % _AIM_BIN_MOD) * (math.pi / 12.0)
    return math.cos(angle), math.sin(angle)


def _combat_move_buttons(move: int, vert: int) -> list[str]:
    buttons: list[str] = []
    if move == MOVE_LEFT:
        buttons.append("left")
    elif move == MOVE_RIGHT:
        buttons.append("right")
    if vert == VERT_UP:
        buttons.extend(("jump", "up"))
    elif vert == VERT_DOWN:
        buttons.append("down")
    return buttons


def _combat_action_buttons(fire: int, alt: int, wand: int) -> list[str]:
    buttons: list[str] = []
    if fire == FIRE_ON:
        buttons.append("fire")
    if alt == ALT_KICK:
        buttons.append("kick")
    elif alt == ALT_INTERACT:
        buttons.append("interact")
    elif alt == ALT_SPRAY:
        buttons.append("spray")
    elif alt == ALT_THROW:
        buttons.append("throw")
    if wand > WAND_KEEP:
        slot = min(wand, _WAND_SLOT_CAP)
        buttons.append(f"slot_{slot}")
    return buttons


def combat_to_wire(action: np.ndarray | list[int] | tuple[int, ...]) -> tuple[int, int, int]:
    move, vert, aim_bin, aim_r, fire, alt, wand = (int(v) for v in action[:7])
    mask = _button_mask(_combat_move_buttons(move, vert) + _combat_action_buttons(fire, alt, wand))
    return mask, aim_bin % _AIM_BIN_MOD, aim_r % _AIM_RADIUS_MOD


def idle_combat_action() -> np.ndarray:
    return np.zeros(len(ACTION_HEAD_SIZES), dtype=np.int64)


def head_mask_for_obs(*, in_workshop: bool) -> CombatHeadMask:
    if in_workshop:
        return CombatHeadMask(
            move=False,
            vertical=False,
            aim_angle=False,
            aim_radius=False,
            fire=False,
            alt=False,
            wand=False,
            shop=True,
        )
    return CombatHeadMask()


def _movement_from_names(names: set[str], action: np.ndarray) -> None:
    if "left" in names:
        action[0] = MOVE_LEFT
    elif "right" in names:
        action[0] = MOVE_RIGHT
    if "jump" in names or "up" in names:
        action[1] = VERT_UP
    elif "down" in names:
        action[1] = VERT_DOWN


def _modifier_from_names(names: set[str], action: np.ndarray) -> None:
    if "fire" in names:
        action[4] = FIRE_ON
    if "kick" in names:
        action[5] = ALT_KICK
    elif "interact" in names:
        action[5] = ALT_INTERACT
    elif "spray" in names:
        action[5] = ALT_SPRAY
    elif "throw" in names:
        action[5] = ALT_THROW
    for slot in range(1, 5):
        if f"slot_{slot}" in names:
            action[6] = slot


def combat_from_buttons(buttons: tuple[str, ...] | frozenset[str]) -> np.ndarray:
    action = idle_combat_action()
    names = set(buttons)
    _movement_from_names(names, action)
    _modifier_from_names(names, action)
    return action


MOVEMENT_ACTIONS = (
    (),
    ("left",),
    ("right",),
    ("jump",),
    ("left", "jump"),
    ("right", "jump"),
    ("fire",),
    ("right", "fire"),
    ("left", "fire"),
)

COMBAT_BUTTON_SWEEPS = (
    ("left",),
    ("right",),
    ("up",),
    ("down",),
    ("jump",),
    ("fire",),
    ("kick",),
    ("interact",),
    ("spray",),
    ("throw",),
    ("slot_1",),
    ("slot_2",),
    ("slot_3",),
    ("slot_4",),
)
