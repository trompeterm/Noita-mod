from dataclasses import asdict, dataclass, fields
from typing import Any, Self


@dataclass
class HeadlessEnvParams:
    course: str | list[str] = "flat"
    world: str = "skills"
    action_repeat: int = 4
    render_threads: int = 2
    room: int = 1
    overlay: bool = False
    gpu: str = ""
    fast: bool = False
    stall_limit: int = 0
    room_every: int = 2
    fight: bool = False
    health: bool = False
    fair: bool = False
    heal: bool = False
    shop: bool = False
    own_blast: float = 0.0
    death_cost: float = 0.0
    move_cost: float = 0.0
    stall_cost: float = 0.0
    holy_every: int = 0
    bomb_every: int = 0

    @classmethod
    def from_mapping(cls, data: dict[str, Any] | None) -> Self:
        if not data:
            return cls()
        known = {f.name for f in fields(cls)}
        unknown = sorted(set(data) - known)
        if unknown:
            msg = f"Unknown headless parameter(s) {unknown}. Valid: {', '.join(sorted(known))}"
            raise ValueError(msg)
        return cls(**{k: data[k] for k in known if k in data})

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
