from dataclasses import dataclass
from typing import TYPE_CHECKING

from noita_rl.combat import combat_to_wire
from noita_rl.game.channel import SHOP_NONE

if TYPE_CHECKING:
    from collections.abc import Sequence

    import numpy as np


@dataclass(frozen=True, slots=True)
class StepCommand:
    mask: int = 0
    repeat: int = 4
    aim_bin: int = 0
    aim_r: int = 0
    shop: int = SHOP_NONE

    @classmethod
    def from_combat(cls, action: "np.ndarray | Sequence[int]", repeat: int) -> "StepCommand":
        mask, aim_bin, aim_r = combat_to_wire(action)
        return cls(mask=mask, repeat=repeat, aim_bin=aim_bin, aim_r=aim_r)

    @classmethod
    def workshop(cls, op: int) -> "StepCommand":
        return cls(mask=0, repeat=1, shop=int(op))
