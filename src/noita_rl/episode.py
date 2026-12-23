from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import numpy as np

from noita_rl.spaces import AgentPacket, Reason, sensor_vector


@dataclass
class CourseProgress:
    room: int = 1
    completed_courses: int = 0


@dataclass(frozen=True)
class StepResult:
    obs: "np.ndarray"
    reward: float
    terminated: bool
    truncated: bool
    info: dict[str, Any]
    progress: CourseProgress
    needs_reset: bool


def episode_info(
    packet: AgentPacket,
    progress: CourseProgress,
    *,
    elapsed_frames: int = 0,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    info = {
        "frame": packet.frame,
        "episode_id": packet.episode,
        "room": packet.room_index,
        "depth": packet.depth,
        "biome_id": packet.biome_id,
        "x": packet.x,
        "y": packet.y,
        "hp": packet.hp,
        "max_hp": packet.max_hp,
        "gold": packet.gold,
        "held_slot": packet.held_slot,
        "held_kind": packet.held_kind.name,
        "in_workshop": packet.in_workshop,
        "stains": packet.stains,
        "fly": packet.fly,
        "air": packet.air,
        "wand_spells": packet.wand_spells,
        "buttons": packet.buttons,
        "enemy_hp": packet.enemies[0].hp if packet.enemies else None,
        "attempt": packet.attempt,
        "steps": packet.steps,
        "max_steps": packet.max_steps,
        "episode_return": packet.episode_return,
        "elapsed_frames": elapsed_frames,
        "is_success": packet.terminal and packet.reason in (Reason.SUCCESS, Reason.WON),
        "reason": packet.reason.name.lower(),
        "telemetry": packet,
        "room_count": packet.room_count,
        "completed_courses": progress.completed_courses,
        "course_complete": packet.terminal
        and packet.reason == Reason.SUCCESS
        and packet.room_index == packet.room_count,
    }
    if extra:
        info.update(extra)
    return info


def step_from_packets(
    previous: AgentPacket,
    packet: AgentPacket,
    progress: CourseProgress,
) -> StepResult:
    reward = float(packet.episode_return - previous.episode_return)
    truncated = bool(packet.terminal and packet.reason == Reason.TIMEOUT)
    terminated = bool(packet.terminal and not truncated)
    new_progress = CourseProgress(progress.room, progress.completed_courses)
    if packet.terminal and packet.reason == Reason.SUCCESS:
        new_progress.room = packet.room_index % packet.room_count + 1
        if packet.room_index == packet.room_count:
            new_progress.completed_courses += 1
    else:
        new_progress.room = packet.room_index
    return StepResult(
        obs=sensor_vector(packet),
        reward=reward,
        terminated=terminated,
        truncated=truncated,
        info=episode_info(packet, new_progress, elapsed_frames=packet.frame - previous.frame),
        progress=new_progress,
        needs_reset=packet.terminal,
    )
