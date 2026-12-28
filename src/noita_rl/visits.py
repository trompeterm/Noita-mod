from typing import TYPE_CHECKING

from noita_rl.spaces import MAP_START, MEMORY_START, VISIT_CELL, VISIT_PATCH, sensor_vector

if TYPE_CHECKING:
    import numpy as np

    from noita_rl.spaces import AgentPacket


class Visits:
    def __init__(self) -> None:
        self._cells: set[tuple[int, int]] = set()
        self._deepest = 0.0

    def begin(self, packet: "AgentPacket") -> None:
        self._cells.clear()
        self._deepest = packet.y
        self.add(packet)

    def add(self, packet: "AgentPacket") -> bool:
        self._deepest = max(self._deepest, packet.y)
        cell = (int(packet.x // VISIT_CELL), int(packet.y // VISIT_CELL))
        new = cell not in self._cells
        self._cells.add(cell)
        return new

    def observation(self, packet: "AgentPacket") -> "np.ndarray":
        obs = sensor_vector(packet)
        x, y = int(packet.x // VISIT_CELL), int(packet.y // VISIT_CELL)
        around = range(-(VISIT_PATCH // 2), VISIT_PATCH // 2 + 1)
        obs[MEMORY_START:MAP_START] = [
            *((x + dx, y + dy) in self._cells for dy in around for dx in around),
            (self._deepest - packet.y) / 512,
        ]
        return obs
