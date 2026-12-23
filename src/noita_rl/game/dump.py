import json
from dataclasses import dataclass
from enum import IntEnum
from typing import TYPE_CHECKING

import numpy as np

from noita_rl.combat import (
    COMBAT_BUTTON_SWEEPS,
    FIRE_ON,
    MOVE_RIGHT,
    combat_to_wire,
    idle_combat_action,
    polar_aim_unit,
)
from noita_rl.env_params import HeadlessEnvParams
from noita_rl.game.headless import HeadlessGame
from noita_rl.game.session import open_headless
from noita_rl.game.x11_video import X11Recorder
from noita_rl.spaces import (
    BUTTONS,
    MATERIAL_PATCH,
    PACKET_BYTES,
    SENSOR_VECTOR_SIZE,
    AgentPacket,
    HeldKind,
    packet_legend,
    sensor_vector,
)

if TYPE_CHECKING:
    from pathlib import Path

    from noita_rl.env import CourseEnv

_AIM_EPS = 0.45
_POS_EPS = 0.25
_FIRE_PROBE = 12


def _json_default(value: object) -> object:
    if isinstance(value, IntEnum):
        return value.name
    if isinstance(value, frozenset):
        return sorted(value)
    if isinstance(value, np.ndarray):
        return value.tolist()
    msg = f"Not JSON serializable: {type(value)}"
    raise TypeError(msg)


def packet_record(packet: AgentPacket, *, sensor: bool = True) -> dict[str, object]:
    row: dict[str, object] = {
        "frame": packet.frame,
        "episode": packet.episode,
        "room_index": packet.room_index,
        "objective": packet.objective.name,
        "terminal": packet.terminal,
        "reason": packet.reason.name,
        "steps": packet.steps,
        "max_steps": packet.max_steps,
        "reward": packet.reward,
        "episode_return": packet.episode_return,
        "x": packet.x,
        "y": packet.y,
        "vx": packet.vx,
        "vy": packet.vy,
        "hp": packet.hp,
        "max_hp": packet.max_hp,
        "on_ground": packet.on_ground,
        "has_goal": packet.has_goal,
        "in_goal": packet.in_goal,
        "goal_dx": packet.goal_dx,
        "goal_dy": packet.goal_dy,
        "goal_dist": packet.goal_dist,
        "enemies_alive": packet.enemies_alive,
        "gold_left": packet.gold_left,
        "held_slot": packet.held_slot,
        "held_kind": packet.held_kind.name,
        "stains": packet.stains,
        "materials": list(packet.materials),
        "buttons": sorted(packet.buttons),
        "aim_x": packet.aim_x,
        "aim_y": packet.aim_y,
        "echo_aim_bin": packet.echo_aim_bin,
        "echo_aim_r": packet.echo_aim_r,
        "in_workshop": packet.in_workshop,
        "depth": packet.depth,
        "biome_id": packet.biome_id,
        "gold": packet.gold,
        "mana": packet.mana,
        "mana_max": packet.mana_max,
        "wand_spells": list(packet.wand_spells),
        "fly": packet.fly,
        "air": packet.air,
        "rays": packet.rays,
        "liquid_rays": packet.liquid_rays,
    }
    if sensor:
        vec = sensor_vector(packet)
        row["sensor_len"] = int(vec.shape[0])
        row["sensor"] = vec
    return row


@dataclass(slots=True)
class DumpRow:
    kind: str
    checks: list[str]
    obs_shape: tuple[int, ...]
    packet: AgentPacket
    action: int | None = None
    reward: float | None = None
    terminated: bool | None = None
    truncated: bool | None = None

    def to_json(self) -> dict[str, object]:
        row: dict[str, object] = {
            "kind": self.kind,
            "checks": self.checks,
            "obs_shape": list(self.obs_shape),
            **packet_record(self.packet),
        }
        if self.action is not None:
            row["action"] = self.action
            if self.action < len(COMBAT_BUTTON_SWEEPS):
                row["button"] = COMBAT_BUTTON_SWEEPS[self.action][0]
        if self.reward is not None:
            row["reward"] = self.reward
        if self.terminated is not None:
            row["terminated"] = self.terminated
        if self.truncated is not None:
            row["truncated"] = self.truncated
        return row


@dataclass(slots=True)
class DumpResult:
    records: list[DumpRow]
    video_path: "Path | None" = None

    def checks_failed(self) -> int:
        return sum(len(row.checks) for row in self.records)


def write_dump(path: "Path", result: DumpResult) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = [packet_legend(), *[row.to_json() for row in result.records]]
    with path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, default=_json_default)


def mines_reset_checks(packet: AgentPacket) -> list[str]:
    errors: list[str] = []
    if packet.y >= 0:
        errors.append(f"spawn y={packet.y:.1f}, expected forest y<0")
    if packet.depth != 0:
        errors.append(f"spawn depth={packet.depth}, expected 0")
    if len(packet.materials) != MATERIAL_PATCH * MATERIAL_PATCH:
        errors.append(
            f"materials {len(packet.materials)}, expected {MATERIAL_PATCH * MATERIAL_PATCH}"
        )
    return errors


def space_checks(obs: np.ndarray) -> list[str]:
    errors: list[str] = []
    shape = tuple(int(s) for s in obs.shape)
    if shape != (SENSOR_VECTOR_SIZE,):
        errors.append(f"obs shape {shape}, expected ({SENSOR_VECTOR_SIZE},)")
    return errors


def button_echo_checks(action: np.ndarray, packet: AgentPacket) -> list[str]:
    mask, _, _ = combat_to_wire(action)
    expected = frozenset(BUTTONS[i].value for i in range(len(BUTTONS)) if mask >> i & 1)
    if packet.buttons != expected:
        got = sorted(packet.buttons)
        want = sorted(expected)
        return [f"buttons {got}, expected {want}"]
    return []


def slot_switch_checks(slot: int, packet: AgentPacket) -> list[str]:
    errors: list[str] = []
    if packet.held_slot != slot:
        errors.append(f"held_slot {packet.held_slot}, expected {slot}")
    if packet.held_kind != HeldKind.WAND:
        errors.append(f"held_kind {packet.held_kind.name}, expected WAND")
    return errors


def aim_echo_checks(action: np.ndarray, packet: AgentPacket) -> list[str]:
    _mask, aim_bin, aim_r = combat_to_wire(action)
    errors: list[str] = []
    if packet.echo_aim_bin != aim_bin:
        errors.append(f"echo_aim_bin {packet.echo_aim_bin}, expected {aim_bin}")
    if packet.echo_aim_r != aim_r:
        errors.append(f"echo_aim_r {packet.echo_aim_r}, expected {aim_r}")
    if int(action[4]) == FIRE_ON:
        want_x, want_y = polar_aim_unit(aim_bin)
        if abs(packet.aim_x - want_x) > _AIM_EPS or abs(packet.aim_y - want_y) > _AIM_EPS:
            errors.append(
                f"aim ({packet.aim_x:+.3f},{packet.aim_y:+.3f}), "
                f"expected ({want_x:+.3f},{want_y:+.3f}) for polar bin {aim_bin}"
            )
    return errors


def button_state_checks(button: str, before: AgentPacket, after: AgentPacket) -> list[str]:
    errors: list[str] = []
    if after.steps <= before.steps:
        errors.append(f"steps {after.steps} did not advance from {before.steps}")
    if button == "left" and after.x > before.x - _POS_EPS:
        errors.append(f"x {after.x:.2f} did not decrease from {before.x:.2f}")
    elif button == "right" and after.x < before.x + _POS_EPS:
        errors.append(f"x {after.x:.2f} did not increase from {before.x:.2f}")
    elif button == "jump" and not (
        not after.on_ground or after.y < before.y - _POS_EPS or after.vy > before.vy + 0.05
    ):
        errors.append(f"jump did not leave ground or move (y {after.y:.2f} vy {after.vy:+.2f})")
    elif button == "slot_1":
        errors.extend(slot_switch_checks(1, after))
    elif button == "slot_2":
        errors.extend(slot_switch_checks(2, after))
    return errors


def _headless_capture(env: "CourseEnv") -> tuple[int, int, int]:
    game = env.game
    if not isinstance(game, HeadlessGame):
        msg = "video recording needs a headless Noita instance"
        raise TypeError(msg)
    return game.capture


def _hold(
    env: "CourseEnv", action: np.ndarray, n: int
) -> tuple[np.ndarray, AgentPacket, bool, list[AgentPacket]]:
    obs: np.ndarray | None = None
    packet: AgentPacket | None = None
    frames: list[AgentPacket] = []
    ended = False
    for _ in range(n):
        obs, _, terminated, truncated, info = env.step(action)
        packet = info["telemetry"]
        frames.append(packet)
        if terminated or truncated:
            ended = True
            break
    if obs is None or packet is None:
        msg = "hold issued no steps"
        raise RuntimeError(msg)
    return obs, packet, ended, frames


def _probe_row(kind: str, obs: np.ndarray, packet: AgentPacket, checks: list[str]) -> DumpRow:
    return DumpRow(
        kind=kind,
        checks=checks,
        obs_shape=tuple(int(s) for s in obs.shape),
        packet=packet,
    )


def _fire_slot(env: "CourseEnv", slot: int) -> tuple[np.ndarray, AgentPacket, bool, list[str]]:
    fire = idle_combat_action()
    fire[4] = FIRE_ON
    fire[6] = slot
    obs, packet, ended, frames = _hold(env, fire, _FIRE_PROBE)
    checks: list[str] = []
    if slot != 1:
        checks.extend(slot_switch_checks(slot, packet))
    spent = any(frame.mana_max > 0 and frame.mana < frame.mana_max for frame in frames)
    if not spent:
        checks.append(f"mana {packet.mana}/{packet.mana_max} after fire")
    if ended:
        checks.append("episode ended during fire")
    return obs, packet, ended, checks


def run_headless_dump(
    game_dir: "Path",
    workdir: "Path",
    *,
    video: "Path | None" = None,
    fast: bool = False,
) -> DumpResult:
    params = HeadlessEnvParams(
        action_repeat=4,
        gpu="auto",
        fast=fast and video is None,
    )
    if video is not None:
        params.overlay = True
    env = open_headless(game_dir, workdir, params)
    recorder: X11Recorder | None = None
    try:
        obs, info = env.reset()
        if video is not None:
            display, width, height = _headless_capture(env)
            recorder = X11Recorder(display, width, height, video)
            recorder.start()
        packet = info["telemetry"]
        records = [_probe_row("reset", obs, packet, space_checks(obs) + mines_reset_checks(packet))]
        obs, packet, ended, fire_checks = _fire_slot(env, 1)
        records.append(_probe_row("fire", obs, packet, fire_checks))
        if not ended:
            obs, packet, ended, slot2_checks = _fire_slot(env, 2)
            records.append(_probe_row("fire_slot2", obs, packet, slot2_checks))
        if not ended:
            walk = idle_combat_action()
            walk[0] = MOVE_RIGHT
            start_x = packet.x
            obs, packet, ended, _frames = _hold(env, walk, _FIRE_PROBE)
            walk_checks: list[str] = []
            if packet.x < start_x + _POS_EPS:
                walk_checks.append(f"x {packet.x:.2f} did not increase from {start_x:.2f}")
            if ended:
                walk_checks.append("episode ended during walk")
            records.append(_probe_row("walk", obs, packet, walk_checks))
        return DumpResult(records=records, video_path=video)
    finally:
        if recorder is not None:
            recorder.stop()
        env.close()


def dump_metrics(result: DumpResult) -> dict[str, float]:
    return {
        "spaces/obs_dim": float(SENSOR_VECTOR_SIZE),
        "spaces/packet_bytes": float(PACKET_BYTES),
        "dump/checks_failed": float(result.checks_failed()),
    }
