"""ToyCourseEnv: a fast, deterministic stand-in for Noita, for developing algorithms.

It is NOT a Noita simulator. It is a crude 2D platformer with the same room size
(32 x 20 tiles of 8 px), the same sensors (built as an AgentPacket and turned into the
exact sensor_vector the real env returns), the same actions (MOVEMENT_ACTIONS), the same
reward terms and the same episode endings. That makes "does my algorithm learn at all?"
a matter of seconds and lets it run in tests, with Noita as the final check.

Options mirror the live env: room_order ("course" or "random"), random_goals (a new goal
position every attempt, so memorizing "the goal is over there" stops working) and
hide_position (zero the absolute position in observations).

Rooms (pick with layouts=[...], or reset(options={"room": N}) like the real course):
    flat  walk right to the goal
    step  a 2-tile block to jump over
    gap   a pit in the floor to jump across (falling in = left the room)
    wall  a 6-tile wall: jump, then levitate over it
"""

from __future__ import annotations

import math
from collections.abc import Sequence

import gymnasium as gym
import numpy as np

from noita_rl.env import MOVEMENT_ACTIONS
from noita_rl.telemetry.agent_packet import (
    RAY_RANGE,
    RAYS,
    SENSOR_VECTOR_SIZE,
    AgentPacket,
    Objective,
    Reason,
    sensor_vector,
)

COLS, ROWS, CELL = 32, 20, 8
WIDTH, HEIGHT = COLS * CELL, ROWS * CELL
GOAL_CELLS = (27, 14, 30, 17)  # x0, y0, x1, y1 (inclusive), as in the editor's default room
SPAWN = (2 * CELL + 4, 18 * CELL - 0.01)  # feet, just above the floor
DT = 1 / 60
RUN_SPEED, JUMP_SPEED, GRAVITY, MAX_FALL = 80.0, 170.0, 600.0, 300.0
LEVITATE_ACCEL, LEVITATE_SPEED, FLIGHT_SECONDS = 900.0, 90.0, 3.0
# Same reward terms as the mod's reach-goal rooms (model.lua rewards + progress shaping).
PER_FRAME, GOAL_BONUS, PROGRESS_PER_PIXEL, EMPTY_FLY = -0.001, 5.0, 0.01, 0.002


def _base() -> np.ndarray:
    solid = np.zeros((ROWS, COLS), dtype=bool)
    solid[0, :] = solid[:, 0] = solid[:, -1] = True  # ceiling and side walls
    solid[18:, :] = True  # floor
    return solid


def _layout(name: str) -> np.ndarray:
    solid = _base()
    if name == "flat":
        pass
    elif name == "step":
        solid[16:18, 14:16] = True
    elif name == "gap":
        solid[18:, 13:17] = False
    elif name == "wall":
        solid[12:18, 15] = True
    else:
        raise ValueError(f"Unknown toy layout {name!r}: use flat, step, gap or wall")
    return solid


class ToyCourseEnv(gym.Env):
    """A course of toy rooms with the real env's spaces, rewards and info keys."""

    metadata = {"render_modes": []}
    realtime = False

    def __init__(self, layouts: Sequence[str] = ("flat", "step", "gap", "wall"), room: int = 1,
                 action_repeat: int = 4, time_limit_s: float = 30.0, room_order: str = "course",
                 random_goals: bool = False, hide_position: bool = False) -> None:
        super().__init__()
        if not layouts:
            raise ValueError("ToyCourseEnv needs at least one layout")
        self.layouts = [str(name) for name in layouts]
        self.rooms = [_layout(name) for name in self.layouts]
        if not 1 <= room <= len(self.rooms):
            raise ValueError(f"room must be 1..{len(self.rooms)}")
        self.room = room
        self.action_repeat = int(action_repeat)
        self.max_frames = int(time_limit_s * 60)
        if room_order not in ("course", "random"):
            raise ValueError('room_order must be "course" or "random"')
        self.room_order = room_order
        self.random_goals = bool(random_goals)
        self.hide_position = bool(hide_position)
        self.goal_cells = GOAL_CELLS
        self.action_buttons = tuple(frozenset(b) for b in MOVEMENT_ACTIONS)
        self.action_space = gym.spaces.Discrete(len(self.action_buttons))
        self.observation_space = gym.spaces.Box(-np.inf, np.inf, shape=(SENSOR_VECTOR_SIZE,), dtype=np.float32)
        self.frame = 0
        self.episode = 0
        self.attempts = 0
        self.completed_courses = 0
        self._done = True

    # ----- physics ----------------------------------------------------------------------

    def _solid_at(self, x: float, y: float) -> bool:
        col, row = math.floor(x / CELL), math.floor(y / CELL)
        if 0 <= col < COLS and 0 <= row < ROWS:
            return bool(self.solid[row, col])
        return False  # outside the room is open (falling out = leaving the room)

    def _collides(self, x: float, y: float) -> bool:
        # Feet stand just above the floor line (as Noita's player transform does).
        return any(self._solid_at(px, py) for px in (x - 3, x + 3) for py in (y, y - 6, y - 11))

    def _physics_frame(self, buttons: frozenset[str]) -> None:
        direction = ("right" in buttons) - ("left" in buttons)
        self.vx = RUN_SPEED * direction
        if direction:
            self.aim_x = float(direction)
        if "jump" in buttons:
            if self.on_ground:
                self.vy = -JUMP_SPEED
            elif self.flight > 0:
                self.vy = max(self.vy - LEVITATE_ACCEL * DT, -LEVITATE_SPEED)
                self.flight -= DT
        self.vy = min(self.vy + GRAVITY * DT, MAX_FALL)
        nx = self.x + self.vx * DT
        if self._collides(nx, self.y):
            self.vx = 0.0
        else:
            self.x = nx
        ny = self.y + self.vy * DT
        if self._collides(self.x, ny):
            self.vy = 0.0
        else:
            self.y = ny
        self.on_ground = self._collides(self.x, self.y + 1)
        if self.on_ground:
            self.flight = FLIGHT_SECONDS

    def _ray(self, angle_index: int) -> float:
        angle = angle_index * 2 * math.pi / RAYS
        dx, dy = math.cos(angle), math.sin(angle)
        cx, cy = self.x, self.y - 4
        distance = 0.0
        while distance < RAY_RANGE:
            distance += 2.0
            if self._solid_at(cx + dx * distance, cy + dy * distance):
                return distance
        return RAY_RANGE

    # ----- task -------------------------------------------------------------------------

    def _random_goal(self) -> tuple[int, int, int, int]:
        """Same rules as EditorModel.with_random_goal in the mod: same size as the default
        goal, only air, touching a cell reachable from the spawn, at least 4 cells away."""
        x0, y0, x1, y1 = GOAL_CELLS
        w, h = x1 - x0, y1 - y0
        sx, sy = int(SPAWN[0] // CELL), int(SPAWN[1] // CELL)
        open_ = ~self.solid
        open_[18:, :] = False  # never inside the floor line (a pit there would be a death trap)
        reach, stack = np.zeros_like(open_), [(sy, sx)]
        while stack:
            y, x = stack.pop()
            if 0 <= y < ROWS and 0 <= x < COLS and open_[y, x] and not reach[y, x]:
                reach[y, x] = True
                stack += [(y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)]
        candidates = []
        for gy in range(ROWS - h):
            for gx in range(COLS - w):
                block = (slice(gy, gy + h + 1), slice(gx, gx + w + 1))
                far = max(max(gx - sx, 0, sx - (gx + w)), max(gy - sy, 0, sy - (gy + h))) >= 4
                if open_[block].all() and reach[block].any() and far:
                    candidates.append((gx, gy, gx + w, gy + h))
        return candidates[int(self.np_random.integers(len(candidates)))] if candidates else GOAL_CELLS

    def _goal(self) -> tuple[float, float, float, float]:
        x0, y0, x1, y1 = self.goal_cells
        return x0 * CELL, y0 * CELL, (x1 + 1) * CELL, (y1 + 1) * CELL

    def _in_goal(self) -> bool:
        x0, y0, x1, y1 = self._goal()
        return x0 <= self.x <= x1 and y0 <= self.y <= y1

    def _goal_distance(self) -> float:
        x0, y0, x1, y1 = self._goal()
        dx = max(x0 - self.x, 0, self.x - x1)
        dy = max(y0 - self.y, 0, self.y - y1)
        return math.hypot(dx, dy)

    def _packet(self, reward: float, terminal: bool, reason: Reason) -> AgentPacket:
        x0, y0, x1, y1 = self._goal()
        gdx, gdy = (x0 + x1) / 2 - self.x, (y0 + y1) / 2 - self.y
        rays = [self._ray(i) for i in range(RAYS)]
        return AgentPacket(
            frame=self.frame, episode=self.episode, cmd_seq=0, room_index=self.room,
            room_count=len(self.rooms), attempt=self.attempts, objective=Objective.REACH_GOAL,
            terminal=terminal, reason=reason, steps=self.steps, max_steps=self.max_frames,
            reward=reward, episode_return=self.episode_return, x=self.x, y=self.y, vx=self.vx, vy=self.vy,
            hp=4.0, max_hp=4.0, gold=0, on_ground=self.on_ground, has_goal=True, in_goal=self._in_goal(),
            overlay=False, buttons=frozenset(self.buttons), aim_x=self.aim_x, aim_y=0.0,
            mana=0, mana_max=0, fly_left=max(self.flight, 0.0), fly_max=FLIGHT_SECONDS, goal_dx=gdx, goal_dy=gdy, goal_dist=math.hypot(gdx, gdy),
            enemies_alive=0, gold_left=0, rays=rays, liquid_rays=list(rays),
        )

    def _info(self, packet: AgentPacket, elapsed: int = 0) -> dict:
        success = packet.terminal and packet.reason == Reason.SUCCESS
        return {
            "frame": packet.frame, "episode_id": packet.episode, "room": packet.room_index,
            "attempt": packet.attempt, "steps": packet.steps, "max_steps": packet.max_steps,
            "episode_return": packet.episode_return, "elapsed_frames": elapsed,
            "is_success": success, "reason": packet.reason.name.lower(), "telemetry": packet,
            "room_count": packet.room_count, "completed_courses": self.completed_courses,
            "course_complete": success and packet.room_index == packet.room_count,
            "layout": self.layouts[packet.room_index - 1],
        }

    # ----- gym API ----------------------------------------------------------------------

    def reset(self, *, seed=None, options=None):
        super().reset(seed=seed)
        room = (options or {}).get("room")
        if room is None and self.room_order == "random":
            room = int(self.np_random.integers(1, len(self.rooms) + 1))
        if room is not None:
            if not 1 <= room <= len(self.rooms):
                raise ValueError(f"Course has {len(self.rooms)} rooms; requested room {room}")
            if room != self.room:
                self.attempts = 0
            self.room = room
        self.solid = self.rooms[self.room - 1]
        self.goal_cells = self._random_goal() if self.random_goals else GOAL_CELLS
        self.x, self.y = SPAWN
        self.vx = self.vy = 0.0
        self.on_ground, self.flight, self.aim_x = True, FLIGHT_SECONDS, 1.0
        self.buttons: frozenset[str] = frozenset()
        self.steps, self.episode_return = 0, 0.0
        self.last_distance = self._goal_distance()
        self.episode += 1
        self.attempts += 1
        self._done = False
        packet = self._packet(0.0, False, Reason.NONE)
        return sensor_vector(packet, self.hide_position), self._info(packet)

    def step(self, action):
        if self._done:
            raise gym.error.ResetNeeded("Call reset() before stepping or after an episode ends.")
        if not self.action_space.contains(action):
            raise ValueError(f"Action {action!r} is outside {self.action_space}")
        self.buttons = self.action_buttons[int(action)]
        reward, reason = 0.0, Reason.NONE
        frames = 0
        for _ in range(self.action_repeat):
            self._physics_frame(self.buttons)
            self.frame += 1
            self.steps += 1
            frames += 1
            distance = self._goal_distance()
            frame_reward = PER_FRAME + PROGRESS_PER_PIXEL * (self.last_distance - distance)
            if "jump" in self.buttons and not self.on_ground and self.flight <= 0:
                frame_reward -= EMPTY_FLY  # trying to fly on an empty meter (as in the mod)
            self.last_distance = distance
            if self._in_goal():
                reason, frame_reward = Reason.SUCCESS, frame_reward + GOAL_BONUS
            elif not (-32 <= self.x <= WIDTH + 32 and -32 <= self.y <= HEIGHT + 32):
                reason = Reason.LEFT_ROOM
            elif self.steps >= self.max_frames:
                reason = Reason.TIMEOUT
            reward += frame_reward
            self.episode_return += frame_reward
            if reason != Reason.NONE:
                break
        terminal = reason != Reason.NONE
        truncated = reason == Reason.TIMEOUT
        packet = self._packet(reward, terminal, reason)
        self._done = terminal
        if terminal:  # same course progression as the live game: advance on success, retry otherwise
            if reason == Reason.SUCCESS:
                if self.room == len(self.rooms):
                    self.completed_courses += 1
                self.room = self.room % len(self.rooms) + 1
                self.attempts = 0
        return sensor_vector(packet, self.hide_position), float(reward), terminal and not truncated, truncated, self._info(packet, frames)
