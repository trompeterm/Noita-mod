import json
from dataclasses import dataclass
from enum import IntEnum
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np

from noita_rl.agents import agent_class, load_agent
from noita_rl.agents.random_agent import RandomAgent
from noita_rl.catalog.load import load_course
from noita_rl.combat import (
    COMBAT_BUTTON_SWEEPS,
    FIRE_ON,
    MOVE_LEFT,
    MOVE_RIGHT,
    combat_from_buttons,
    combat_to_wire,
    idle_combat_action,
    polar_aim_unit,
)
from noita_rl.env_params import HeadlessEnvParams

if TYPE_CHECKING:
    from collections.abc import Callable

    from noita_rl.env import CourseEnv

from noita_rl.game.headless import HeadlessGame
from noita_rl.game.session import open_headless
from noita_rl.game.x11_video import X11Recorder
from noita_rl.spaces import (
    BUTTONS,
    PACKET_BYTES,
    RAYS,
    SENSOR_VECTOR_SIZE,
    AgentPacket,
    HeldKind,
    Material,
    Objective,
    Stain,
    Terrain,
    packet_legend,
    sensor_vector,
)

PROBE_SHORT_STEPS = 30
PROBE_LONG_STEPS = 90
PROBE_LEFT_CAP = 200
PROBE_RIGHT_CAP = 400
_POS_EPS = 0.25
_AIM_EPS = 0.45
_MOTION_RIGHT_STEPS = 3

_COMBAT_POLAR_AIM_BIN = 6
_COMBAT_POLAR_AIM_R = 1


def _combat_sweep_actions() -> tuple[tuple[str, np.ndarray], ...]:
    polar = idle_combat_action()
    polar[2] = _COMBAT_POLAR_AIM_BIN
    polar[3] = _COMBAT_POLAR_AIM_R
    polar[4] = FIRE_ON
    move_right = idle_combat_action()
    move_right[0] = MOVE_RIGHT
    return (("polar_aim", polar), ("move_right", move_right))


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
        "gold": packet.gold,
        "flask_material": packet.flask_material,
        "flask_fill": packet.flask_fill,
        "wand_wait": list(packet.wand_wait),
        "statuses": packet.statuses,
        "portal": None if packet.portal is None else [packet.portal.dx, packet.portal.dy],
        "props": [{"dx": p.dx, "dy": p.dy, "kind": p.kind} for p in packet.props],
        "materials": list(packet.materials),
        "buttons": sorted(packet.buttons),
        "aim_x": packet.aim_x,
        "aim_y": packet.aim_y,
        "echo_aim_bin": packet.echo_aim_bin,
        "echo_aim_r": packet.echo_aim_r,
        "in_workshop": packet.in_workshop,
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


@dataclass(frozen=True, slots=True)
class ProbeTrace:
    name: str
    reason: str
    episode_return: float
    length: int
    game_seconds: float
    x: float
    y: float
    hp: float
    gold: int
    stains: int
    enemies_alive: int
    gold_left: int

    def to_json(self) -> dict[str, object]:
        return {
            "kind": "probe",
            "name": self.name,
            "reason": self.reason,
            "episode_return": self.episode_return,
            "length": self.length,
            "game_seconds": self.game_seconds,
            "x": self.x,
            "y": self.y,
            "hp": self.hp,
            "gold": self.gold,
            "stains": self.stains,
            "enemies_alive": self.enemies_alive,
            "gold_left": self.gold_left,
        }


@dataclass(frozen=True, slots=True)
class ProbeFinding:
    name: str
    held: bool
    detail: str

    def to_json(self) -> dict[str, object]:
        return {
            "kind": "probe_finding",
            "name": self.name,
            "held": self.held,
            "detail": self.detail,
        }


@dataclass(slots=True)
class DumpResult:
    records: list[DumpRow]
    course: str
    room: int
    world: str = "skills"
    probes: list[ProbeTrace] | None = None
    probe_findings: list[ProbeFinding] | None = None
    probe_checks: list[str] | None = None
    video_path: Path | None = None

    def checks_failed(self) -> int:
        return sum(len(row.checks) for row in self.records)

    def action_echo_ok(self) -> float:
        echo_rows = [r for r in self.records if r.kind == "step" and r.action is not None]
        if len(echo_rows) < len(COMBAT_BUTTON_SWEEPS):
            return 0.0
        sweep = echo_rows[: len(COMBAT_BUTTON_SWEEPS)]
        failed = sum(1 for row in sweep if row.checks)
        return 1.0 if failed == 0 else 0.0

    def action_state_ok(self) -> float:
        rows = [r for r in self.records if r.kind.startswith(("step", "combat:"))]
        if not rows:
            return 0.0
        failed = sum(1 for row in rows if row.checks)
        return 1.0 if failed == 0 else 0.0

    def right_dx(self) -> float:
        motion = [r for r in self.records if r.kind == "motion"]
        if not motion:
            return 0.0
        return float(motion[-1].packet.x - motion[0].packet.x)


def write_dump(path: Path, result: DumpResult) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = [packet_legend(), *[row.to_json() for row in result.records]]
    if result.probes:
        payload.extend(trace.to_json() for trace in result.probes)
    if result.probe_findings:
        payload.extend(finding.to_json() for finding in result.probe_findings)
    if result.probe_checks:
        payload.append({"kind": "probe_checks", "checks": result.probe_checks})
    with path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, default=_json_default)


def _room_name(course: str) -> str:
    blueprint = load_course(course)[0]
    return blueprint.split(":")[-1]


def flat_room_checks(packet: AgentPacket) -> list[str]:
    errors: list[str] = []
    if packet.objective != Objective.REACH_GOAL:
        errors.append(f"objective {packet.objective.name}, expected REACH_GOAL")
    if packet.enemies_alive != 0:
        errors.append(f"enemies_alive={packet.enemies_alive}, expected 0")
    if packet.gold_left != 0:
        errors.append(f"gold_left={packet.gold_left}, expected 0")
    if not packet.has_goal:
        errors.append("has_goal false")
    if packet.goal_dx <= 0:
        errors.append(f"goal_dx={packet.goal_dx:.1f}, expected positive (goal is right of spawn)")
    if len(packet.rays) != RAYS:
        errors.append(f"ray count {len(packet.rays)}, expected {RAYS}")
    return errors


def room_reset_checks(course: str, packet: AgentPacket) -> list[str]:
    name = _room_name(course)
    errors: list[str] | None = None
    if name == "flat":
        errors = flat_room_checks(packet)
    elif name == "lava":
        errors = ["material patch missing liquid"] if Material.WATER not in packet.materials else []
        if Terrain.HARM not in packet.terrain:
            errors.append("map missing harmful liquid")
    elif name == "water":
        errors = ["material patch missing water"] if Material.WATER not in packet.materials else []
        if Terrain.WATER not in packet.terrain:
            errors.append("map missing water")
    elif name == "enemies":
        if packet.objective != Objective.KILL_ALL:
            errors = [f"objective {packet.objective.name}, expected KILL_ALL"]
        elif packet.enemies_alive < 1:
            errors = [f"enemies_alive={packet.enemies_alive}, expected at least 1"]
        else:
            errors = []
    if errors is None:
        return []
    return errors


def space_checks(_env: "CourseEnv", obs: np.ndarray) -> list[str]:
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


def combat_state_checks(name: str, before: AgentPacket, after: AgentPacket) -> list[str]:
    errors: list[str] = []
    if after.steps <= before.steps:
        errors.append(f"steps {after.steps} did not advance from {before.steps}")
    if name == "move_right" and after.x < before.x + _POS_EPS:
        errors.append(f"x {after.x:.2f} did not increase from {before.x:.2f}")
    return errors


def _headless_capture(env: "CourseEnv") -> tuple[int, int, int]:
    game = env.game
    if not isinstance(game, HeadlessGame):
        msg = "video recording needs a headless Noita instance"
        raise TypeError(msg)
    return game.capture


def _run_dump(  # noqa: C901, PLR0912, PLR0915
    env: "CourseEnv",
    *,
    course: str,
    room: int,
    world: str = "skills",
    after_reset: "Callable[[], None] | None" = None,
) -> DumpResult:
    records: list[DumpRow] = []
    obs, info = env.reset()
    if after_reset is not None:
        after_reset()
    packet = info["telemetry"]
    reset_checks = space_checks(env, obs)
    if world != "mines":
        reset_checks += room_reset_checks(course, packet)
    records.append(
        DumpRow(
            kind="reset",
            checks=reset_checks,
            obs_shape=tuple(int(s) for s in obs.shape),
            packet=packet,
        )
    )

    before = packet
    for index, sweep in enumerate(COMBAT_BUTTON_SWEEPS):
        action = combat_from_buttons(sweep)
        obs, reward, term, trunc, info = env.step(action)
        packet = info["telemetry"]
        button = sweep[0]
        step_checks = (
            button_echo_checks(action, packet)
            + button_state_checks(button, before, packet)
            + aim_echo_checks(action, packet)
        )
        shape = tuple(int(s) for s in obs.shape)
        if shape != (SENSOR_VECTOR_SIZE,):
            step_checks.append(f"obs shape {shape}, expected ({SENSOR_VECTOR_SIZE},)")
        records.append(
            DumpRow(
                kind="step",
                checks=step_checks,
                obs_shape=shape,
                packet=packet,
                action=index,
                reward=float(reward),
                terminated=bool(term),
                truncated=bool(trunc),
            )
        )
        before = packet
        if term or trunc:
            break

    if not any(r.terminated or r.truncated for r in records if r.kind == "step"):
        for name, action in _combat_sweep_actions():
            before = packet
            obs, reward, term, trunc, info = env.step(action)
            packet = info["telemetry"]
            combat_checks = (
                button_echo_checks(action, packet)
                + aim_echo_checks(action, packet)
                + combat_state_checks(name, before, packet)
            )
            shape = tuple(int(s) for s in obs.shape)
            if shape != (SENSOR_VECTOR_SIZE,):
                combat_checks.append(f"obs shape {shape}, expected ({SENSOR_VECTOR_SIZE},)")
            records.append(
                DumpRow(
                    kind=f"combat:{name}",
                    checks=combat_checks,
                    obs_shape=shape,
                    packet=packet,
                    reward=float(reward),
                    terminated=bool(term),
                    truncated=bool(trunc),
                )
            )
            if term or trunc:
                break

    ended = any(
        r.terminated or r.truncated for r in records if r.kind.startswith(("step", "combat:"))
    )
    if ended:
        return DumpResult(records=records, course=course, room=room, world=world)

    obs, info = env.reset()
    x_before = info["telemetry"].x
    motion_ended = False
    for _ in range(_MOTION_RIGHT_STEPS):
        action = idle_combat_action()
        action[0] = MOVE_RIGHT
        obs, reward, term, trunc, info = env.step(action)
        packet = info["telemetry"]
        motion_checks: list[str] = []
        shape = tuple(int(s) for s in obs.shape)
        if shape != (SENSOR_VECTOR_SIZE,):
            motion_checks.append(f"obs shape {shape}, expected ({SENSOR_VECTOR_SIZE},)")
        records.append(
            DumpRow(
                kind="motion",
                checks=motion_checks,
                obs_shape=shape,
                packet=packet,
                action=0,
                reward=float(reward),
                terminated=bool(term),
                truncated=bool(trunc),
            )
        )
        if term or trunc:
            motion_ended = True
            break
    x_after = records[-1].packet.x
    if not motion_ended and x_after <= x_before:
        records[-1].checks.append(
            f"x {x_after:.2f} did not increase from {x_before:.2f} after right steps"
        )

    return DumpResult(records=records, course=course, room=room, world=world)


def _run_probe_trace(env: "CourseEnv", name: str, action: np.ndarray, cap: int) -> ProbeTrace:
    _obs, info = env.reset()
    episode_return = 0.0
    length = 0
    for _ in range(cap):
        _obs, reward, terminated, truncated, info = env.step(action)
        episode_return += float(reward)
        length += 1
        if terminated or truncated:
            break
    packet = info["telemetry"]
    return ProbeTrace(
        name=name,
        reason=str(info.get("reason") or packet.reason.name.lower()),
        episode_return=episode_return,
        length=length,
        game_seconds=packet.steps / 60,
        x=packet.x,
        y=packet.y,
        hp=packet.hp,
        gold=packet.gold,
        stains=packet.stains,
        enemies_alive=packet.enemies_alive,
        gold_left=packet.gold_left,
    )


def probe_findings(traces: dict[str, ProbeTrace], *, course: str = "flat") -> list[ProbeFinding]:
    idle_short = traces["idle_short"]
    idle_long = traces["idle_long"]
    left = traces["left"]
    right = traces["right"]
    right_short = traces["right_short"]
    findings = [
        ProbeFinding(
            "living_cost",
            idle_long.episode_return < idle_short.episode_return,
            (
                f"idle_long {idle_long.episode_return:+.3f} vs "
                f"idle_short {idle_short.episode_return:+.3f}"
            ),
        ),
        ProbeFinding(
            "fail_fast",
            left.reason == "left_room" and left.episode_return > idle_long.episode_return,
            (
                f"left {left.reason} {left.episode_return:+.3f} vs "
                f"idle_long {idle_long.episode_return:+.3f}"
            ),
        ),
        ProbeFinding(
            "success_ranks",
            right.reason == "success" and right.episode_return > left.episode_return,
            (
                f"right {right.reason} {right.episode_return:+.3f} vs "
                f"left {left.reason} {left.episode_return:+.3f}"
            ),
        ),
        ProbeFinding(
            "goal_shaping",
            right_short.episode_return > idle_short.episode_return,
            (
                f"right_short {right_short.episode_return:+.3f} vs "
                f"idle_short {idle_short.episode_return:+.3f}"
            ),
        ),
    ]
    name = course.split(",", maxsplit=1)[0]
    if name == "lava":
        findings.append(
            ProbeFinding(
                "lava_hurts",
                right_short.hp < idle_short.hp - 0.01
                or right.reason == "died"
                or right_short.episode_return < idle_short.episode_return - 0.05,
                (
                    f"right_short hp {right_short.hp:.2f} ret {right_short.episode_return:+.3f} vs "
                    f"idle hp {idle_short.hp:.2f} ret {idle_short.episode_return:+.3f}"
                ),
            )
        )
    elif name == "water":
        findings.append(
            ProbeFinding(
                "water_stains",
                bool(right_short.stains & Stain.WET) or bool(right.stains & Stain.WET),
                f"right_short stains {right_short.stains} right stains {right.stains}",
            )
        )
    elif name == "gold":
        findings.append(
            ProbeFinding(
                "gold_pays",
                right.gold > idle_short.gold or right.episode_return > idle_short.episode_return,
                (
                    f"right gold {right.gold} ret {right.episode_return:+.3f} vs "
                    f"idle gold {idle_short.gold} ret {idle_short.episode_return:+.3f}"
                ),
            )
        )
    elif name == "enemies":
        findings.append(
            ProbeFinding(
                "combat_hurts",
                left.reason == "died"
                or right.reason == "died"
                or min(left.hp, right.hp, idle_long.hp) < idle_short.hp - 0.01,
                f"left {left.reason} hp {left.hp:.2f} right {right.reason} hp {right.hp:.2f}",
            )
        )
    return findings


def probe_run_checks(traces: dict[str, ProbeTrace]) -> list[str]:
    errors: list[str] = []
    left = traces["left"]
    right = traces["right"]
    if left.reason != "left_room":
        errors.append(f"left reason {left.reason}, expected left_room")
    if right.reason != "success":
        errors.append(f"right reason {right.reason}, expected success")
    return errors


def run_reward_probes(
    env: "CourseEnv",
    *,
    course: str = "flat",
) -> tuple[list[ProbeTrace], list[ProbeFinding], list[str]]:
    left = idle_combat_action()
    left[0] = MOVE_LEFT
    right = idle_combat_action()
    right[0] = MOVE_RIGHT
    traces = {
        "idle_short": _run_probe_trace(env, "idle_short", idle_combat_action(), PROBE_SHORT_STEPS),
        "idle_long": _run_probe_trace(env, "idle_long", idle_combat_action(), PROBE_LONG_STEPS),
        "right_short": _run_probe_trace(env, "right_short", right, PROBE_SHORT_STEPS),
        "left": _run_probe_trace(env, "left", left, PROBE_LEFT_CAP),
        "right": _run_probe_trace(env, "right", right, PROBE_RIGHT_CAP),
    }
    return list(traces.values()), probe_findings(traces, course=course), probe_run_checks(traces)


def run_headless_dump(  # noqa: PLR0913
    game_dir: Path,
    workdir: Path,
    *,
    course: str = "flat",
    room: int = 1,
    world: str = "skills",
    probes: bool = False,
    video: Path | None = None,
    fast: bool = False,
) -> DumpResult:
    params = HeadlessEnvParams(
        course=course,
        room=room,
        world=world,
        action_repeat=4,
        gpu="auto",
        fast=fast and video is None,
    )
    if video is not None:
        params.overlay = True
    env = open_headless(game_dir, workdir, params)
    recorder: X11Recorder | None = None

    def start_video() -> None:
        nonlocal recorder
        if video is None or recorder is not None:
            return
        display, width, height = _headless_capture(env)
        recorder = X11Recorder(display, width, height, video)
        recorder.start()

    try:
        if probes:
            obs, info = env.reset()
            start_video()
            packet = info["telemetry"]
            result = DumpResult(
                records=[
                    DumpRow(
                        kind="reset",
                        checks=space_checks(env, obs)
                        + ([] if world == "mines" else room_reset_checks(course, packet)),
                        obs_shape=tuple(int(s) for s in obs.shape),
                        packet=packet,
                    )
                ],
                course=course,
                room=room,
                world=world,
                video_path=video,
            )
            traces, findings, checks = run_reward_probes(env, course=course)
            result.probes = traces
            result.probe_findings = findings
            result.probe_checks = checks
            return result
        result = _run_dump(env, course=course, room=room, world=world, after_reset=start_video)
        result.video_path = video
        return result
    finally:
        if recorder is not None:
            recorder.stop()
        env.close()


def dump_metrics(result: DumpResult) -> dict[str, float]:
    metrics = {
        "spaces/obs_dim": float(SENSOR_VECTOR_SIZE),
        "spaces/action_n": float(len(COMBAT_BUTTON_SWEEPS)),
        "spaces/packet_bytes": float(PACKET_BYTES),
        "dump/checks_failed": float(result.checks_failed()),
        "action/echo_ok": result.action_echo_ok(),
        "action/state_ok": result.action_state_ok(),
        "action/right_dx": result.right_dx(),
    }
    if result.probe_checks is not None:
        metrics["dump/probe_checks_failed"] = float(len(result.probe_checks))
    if result.probe_findings:
        for finding in result.probe_findings:
            metrics[f"probe/{finding.name}"] = 1.0 if finding.held else 0.0
    return metrics


def record_rollout(  # noqa: PLR0913
    game_dir: Path,
    workdir: Path,
    *,
    params: HeadlessEnvParams | None = None,
    course: str = "flat",
    room: int = 1,
    steps: int = 64,
    seed: int = 0,
    agent_name: str = "random",
    checkpoint: Path | None = None,
    video: Path | None = None,
    explore: bool | None = None,
) -> Path:
    if checkpoint is not None and agent_name != "random":
        msg = "record_rollout takes checkpoint or agent_name, not both"
        raise ValueError(msg)
    headless = params or HeadlessEnvParams(course=course, room=room, action_repeat=4)
    if video is not None:
        headless.overlay = True
        headless.fast = False
    env = open_headless(game_dir, workdir, headless)
    out = Path(workdir) / "rollout.jsonl"
    rows: list[dict[str, object]] = []
    recorder: X11Recorder | None = None
    try:
        if checkpoint is not None:
            policy = load_agent(checkpoint, env.observation_space, env.action_space)
            do_explore = True if explore is None else explore
        elif agent_name == "random":
            policy = RandomAgent(env.observation_space, env.action_space, seed=seed)
            do_explore = True if explore is None else explore
        else:
            policy = agent_class(agent_name)(env.observation_space, env.action_space, {}, seed)
            do_explore = True if explore is None else explore
        obs, _info = env.reset(seed=seed)
        if video is not None:
            display, width, height = _headless_capture(env)
            recorder = X11Recorder(display, width, height, video)
            recorder.start()
        for _ in range(steps):
            action = policy.act(obs, explore=do_explore)
            next_obs, reward, term, trunc, _info = env.step(action)
            act_row = action.tolist() if isinstance(action, np.ndarray) else int(action)
            rows.append(
                {
                    "obs": obs.tolist(),
                    "action": act_row,
                    "reward": float(reward),
                    "done": bool(term or trunc),
                }
            )
            obs = next_obs
            if term or trunc:
                obs, _info = env.reset()
        out.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")
        return out
    finally:
        if recorder is not None:
            recorder.stop()
        env.close()
