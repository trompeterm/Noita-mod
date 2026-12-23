from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from noita_rl.catalog.curriculum import Assignment
    from noita_rl.game.step import StepCommand
    from noita_rl.spaces import AgentPacket


class Game(Protocol):
    def reset(
        self,
        assignment: "Assignment | None" = None,
        *,
        room: int = 1,
        world_seed: int | None = None,
    ) -> "AgentPacket": ...
    def step(self, command: "StepCommand") -> "AgentPacket": ...
    def reconnect(self) -> None: ...
    def close(self) -> None: ...

    @property
    def workdir(self) -> str: ...
