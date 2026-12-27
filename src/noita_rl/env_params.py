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
    contextual_rewards: bool = False
    forest_progress_reward: bool = False
    exit_only_reward: bool = False
    counterattack_bonus: bool = False
    combat_stall_penalty: bool = False
    aimed_shot_bonus: bool = False
    projectile_damage_bonus: bool = False
    fixed_wand_spells: bool = False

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
