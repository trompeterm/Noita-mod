"""ToyCourseEnv: a fast, deterministic stand-in for Noita, for developing algorithms.

It is NOT a Noita simulator. It is a crude 2D platformer with the same room size
(32 x 20 tiles of 8 px), the same sensors (built as an AgentPacket and turned into the
exact sensor_vector the real env returns), the same actions (MOVEMENT_ACTIONS), the same
reward terms and the same episode endings. That makes "does my algorithm learn at all?"
a matter of seconds and lets it run in tests, with Noita as the final check.

Rooms (pick with layouts=[...], or reset(options={"room": N}) like the real course):
    flat  walk right to the goal
    step  a 2-tile block to jump over
    gap   a pit in the floor to jump across (falling in = left the room)
    wall  a 6-tile wall: jump, then levitate over it

It also plays generated levels (noita_rl.levels), so curricula can be tried in seconds:
reset(options={"blueprint": level}) replaces a course room, as on noita-headless. In a level,
solids, powders and rigid bodies are walls, hazards (lava, acid, ...) kill on touch, other
liquids are open space, enemies stand still and hurt on touch (1 HP, then a second of
invincibility), and gold is picked up on touch. Rewards and success follow the mod
(EditorModel.rewards, NoitaLevel.rewards and room_result). Enemies can't be shot (no fire
action), so kill-all levels can't be won here.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field

import gymnasium as gym
import numpy as np

from noita_rl.env import MOVEMENT_ACTIONS
from noita_rl.episode_stats import EpisodeStats
from noita_rl.telemetry.agent_packet import (
    ENEMY_SLOTS,
    GOLD_SLOTS,
    RAY_RANGE,
    RAYS,
    SENSOR_VECTOR_SIZE,
    AgentPacket,
    Objective,
    Reason,
    Target,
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
PER_FRAME, GOAL_BONUS, PROGRESS_PER_PIXEL = -0.001, 5.0, 0.01
# EditorModel.rewards, per objective.
REWARDS = {
    "reach_goal": {"per_step": -0.001, "pickup_gold": 0.0, "enemy_kill": 0.0, "damage_taken": -0.2, "goal_reached": 5.0},
    "kill_all": {"per_step": -0.001, "pickup_gold": 0.0, "enemy_kill": 1.0, "damage_taken": -0.2, "goal_reached": 3.0},
    "collect_gold": {"per_step": -0.001, "pickup_gold": 0.02, "enemy_kill": 0.0, "damage_taken": -0.2, "goal_reached": 3.0},
    "survive": {"per_step": 0.001, "pickup_gold": 0.0, "enemy_kill": 0.0, "damage_taken": -0.5, "goal_reached": 1.0},
}
OBJECTIVES = {"reach_goal": Objective.REACH_GOAL, "kill_all": Objective.KILL_ALL,
              "collect_gold": Objective.COLLECT_GOLD, "survive": Objective.SURVIVE}
TOUCH = 8.0  # pixels: enemies and gold this close to the body touch it
INVINCIBLE_FRAMES = 60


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


@dataclass
class _Room:
    """One playable room: a built-in layout or a generated level."""

    name: str
    solid: np.ndarray
    hazard: np.ndarray
    cell: int = CELL
    spawn: tuple[float, float] = SPAWN
    goal: tuple[float, float, float, float] | None = (GOAL_CELLS[0] * CELL, GOAL_CELLS[1] * CELL,
                                                      (GOAL_CELLS[2] + 1) * CELL, (GOAL_CELLS[3] + 1) * CELL)
    objective: str = "reach_goal"
    require: list[str] = field(default_factory=list)
    max_frames: int | None = None  # None: the env's time limit
    hp: float = 4.0
    golds: list[tuple[float, float, int]] = field(default_factory=list)
    enemies: list[tuple[float, float]] = field(default_factory=list)

    @property
    def width(self) -> int:
        return self.solid.shape[1] * self.cell

    @property
    def height(self) -> int:
        return self.solid.shape[0] * self.cell

    def needs(self) -> list[str]:
        return [self.objective] + [r for r in self.require if r != self.objective]

    def rewards(self) -> dict[str, float]:
        rewards = dict(REWARDS[self.objective])
        for need in self.require:
            rewards["enemy_kill"] = max(rewards["enemy_kill"], REWARDS[need]["enemy_kill"])
            rewards["pickup_gold"] = max(rewards["pickup_gold"], REWARDS[need]["pickup_gold"])
        return rewards


def _from_layout(name: str) -> _Room:
    solid = _layout(name)
    return _Room(name, solid, np.zeros_like(solid))


def _from_level(level) -> _Room:
    from noita_rl.levels.catalog import load_catalog

    catalog = load_catalog()
    issue = level.problem()
    if issue:
        raise ValueError(f"Level {level.name} can't be played: {issue}")
    kinds = {m: catalog.kind(m) for m in level.palette}
    blocks = {i for i, m in enumerate(level.palette) if kinds[m] in ("solid", "powder", "rigid", "unknown")}
    kills = {i for i, m in enumerate(level.palette) if catalog.is_hazard(m)}
    tiles = np.asarray(level.tiles).reshape(level.rows, level.cols)
    # The mod spawns the player at the spawn cell's centre and it drops onto the floor.
    return _Room(
        level.name, np.isin(tiles, list(blocks)), np.isin(tiles, list(kills)), level.cell,
        (float(level.spawn[0]), float(level.spawn[1])), level.goal, level.objective, list(level.require),
        level.frames, float(level.hp),
        golds=[(e.x, e.y, int(e.gold or 0)) for e in level.entities if e.role == "gold"],
        enemies=[(e.x, e.y) for e in level.entities if e.role == "enemy"],
    )


class ToyCourseEnv(gym.Env):
    """A course of toy rooms with the real env's spaces, rewards and info keys."""

    metadata = {"render_modes": []}
    realtime = False

    def __init__(self, layouts: Sequence[str] = ("flat", "step", "gap", "wall"), room: int = 1,
                 action_repeat: int = 4, time_limit_s: float = 30.0, random_rooms: bool = False) -> None:
        super().__init__()
        if not layouts:
            raise ValueError("ToyCourseEnv needs at least one layout")
        self.layouts = [str(name) for name in layouts]
        self.rooms = [_from_layout(name) for name in self.layouts]
        self.room_names = list(self.layouts)  # replaced rooms (curriculum) get their level's name
        if not 1 <= room <= len(self.rooms):
            raise ValueError(f"room must be 1..{len(self.rooms)}")
        self.room = room
        self.action_repeat = int(action_repeat)
        self.max_frames = int(time_limit_s * 60)
        self.random_rooms = random_rooms
        self.action_buttons = tuple(frozenset(b) for b in MOVEMENT_ACTIONS)
        self.action_space = gym.spaces.Discrete(len(self.action_buttons))
        self.observation_space = gym.spaces.Box(-np.inf, np.inf, shape=(SENSOR_VECTOR_SIZE,), dtype=np.float32)
        self.frame = 0
        self.episode = 0
        self.attempts = 0
        self.completed_courses = 0
        self._done = True
        self._episode_stats = EpisodeStats()
        self._last_hp: float = 0.0

    # ----- physics ----------------------------------------------------------------------

    def _cell_at(self, grid: np.ndarray, x: float, y: float) -> bool:
        cell = self.current.cell
        col, row = math.floor(x / cell), math.floor(y / cell)
        if 0 <= row < grid.shape[0] and 0 <= col < grid.shape[1]:
            return bool(grid[row, col])
        return False  # outside the room is open (falling out = leaving the room)

    def _solid_at(self, x: float, y: float) -> bool:
        return self._cell_at(self.solid, x, y)

    def _collides(self, x: float, y: float) -> bool:
        # Feet stand just above the floor line (as Noita's player transform does).
        return any(self._solid_at(px, py) for px in (x - 3, x + 3) for py in (y, y - 6, y - 11))

    def _in_hazard(self) -> bool:
        return any(self._cell_at(self.current.hazard, px, py) for px in (self.x - 3, self.x + 3)
                   for py in (self.y, self.y - 6, self.y - 11))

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

    def _goal(self) -> tuple[float, float, float, float] | None:
        return self.current.goal

    def _in_goal(self) -> bool:
        goal = self._goal()
        if goal is None:
            return False
        x0, y0, x1, y1 = goal
        return x0 <= self.x <= x1 and y0 <= self.y <= y1

    def _goal_distance(self) -> float | None:
        goal = self._goal()
        if goal is None:
            return None
        x0, y0, x1, y1 = goal
        dx = max(x0 - self.x, 0, self.x - x1)
        dy = max(y0 - self.y, 0, self.y - y1)
        return math.hypot(dx, dy)

    def _touching(self, x: float, y: float) -> bool:
        return abs(x - self.x) <= TOUCH and (self.y - 12 - TOUCH) <= y <= self.y + TOUCH

    def _packet(self, reward: float, terminal: bool, reason: Reason) -> AgentPacket:
        goal = self._goal()
        if goal is not None:
            x0, y0, x1, y1 = goal
            gdx, gdy = (x0 + x1) / 2 - self.x, (y0 + y1) / 2 - self.y
        else:
            gdx = gdy = 0.0
        rays = [self._ray(i) for i in range(RAYS)]
        enemies = sorted(((ex - self.x, ey - self.y) for ex, ey in self.current.enemies), key=lambda e: math.hypot(*e))
        golds = sorted(((gx - self.x, gy - self.y) for gx, gy, _ in self.golds_left), key=lambda g: math.hypot(*g))
        return AgentPacket(
            frame=self.frame, episode=self.episode, cmd_seq=0, room_index=self.room,
            room_count=len(self.rooms), attempt=self.attempts, objective=OBJECTIVES[self.current.objective],
            terminal=terminal, reason=reason, steps=self.steps, max_steps=self.limit,
            reward=reward, episode_return=self.episode_return, x=self.x, y=self.y, vx=self.vx, vy=self.vy,
            hp=self.hp, max_hp=self.current.hp, gold=self.money, on_ground=self.on_ground,
            has_goal=goal is not None, in_goal=self._in_goal(),
            overlay=False, buttons=frozenset(self.buttons), aim_x=self.aim_x, aim_y=0.0,
            mana=0, mana_max=0, goal_dx=gdx, goal_dy=gdy, goal_dist=math.hypot(gdx, gdy),
            enemies_alive=len(self.current.enemies), gold_left=len(self.golds_left),
            enemies=[Target(dx, dy, 1.0) for dx, dy in enemies[:ENEMY_SLOTS]],
            golds=[Target(dx, dy) for dx, dy in golds[:GOLD_SLOTS]],
            rays=rays, liquid_rays=list(rays),
        )

    def _info(self, packet: AgentPacket, elapsed: int = 0) -> dict:
        success = packet.terminal and packet.reason == Reason.SUCCESS
        info = {
            "frame": packet.frame, "episode_id": packet.episode, "room": packet.room_index,
            "attempt": packet.attempt, "steps": packet.steps, "max_steps": packet.max_steps,
            "episode_return": packet.episode_return, "elapsed_frames": elapsed,
            "is_success": success, "reason": packet.reason.name.lower(), "telemetry": packet,
            "room_count": packet.room_count, "completed_courses": self.completed_courses,
            "course_complete": success and packet.room_index == packet.room_count,
            "layout": self.room_names[packet.room_index - 1], "room_name": self.room_names[packet.room_index - 1],
        }
        if packet.terminal:
            info.update(self._episode_stats.as_info(packet.hp))
        return info

    # ----- gym API ----------------------------------------------------------------------

    def reset(self, *, seed=None, options=None):
        super().reset(seed=seed)
        room = (options or {}).get("room")
        if room is None and self.random_rooms:
            room = int(self.np_random.integers(1, len(self.rooms) + 1))
        if room is not None:
            if not 1 <= room <= len(self.rooms):
                raise ValueError(f"Course has {len(self.rooms)} rooms; requested room {room}")
            if room != self.room:
                self.attempts = 0
            self.room = room
        blueprint = (options or {}).get("blueprint")
        if blueprint is not None:
            from noita_rl.levels.level import load_level

            level = load_level(blueprint)
            self.rooms[self.room - 1] = _from_level(level)
            self.room_names[self.room - 1] = level.name
            self.attempts = 0
        self.current = self.rooms[self.room - 1]
        self.solid = self.current.solid
        self.limit = self.current.max_frames or self.max_frames
        self.x, self.y = self.current.spawn
        self.vx = self.vy = 0.0
        self.on_ground, self.flight, self.aim_x = True, FLIGHT_SECONDS, 1.0
        self.buttons: frozenset[str] = frozenset()
        self.steps, self.episode_return = 0, 0.0
        self.hp, self.money, self.invincible = self.current.hp, 0, 0
        self.golds_left = list(self.current.golds)
        self.last_distance = self._goal_distance()
        self.episode += 1
        self.attempts += 1
        self._done = False
        self._episode_stats.begin(self.hp, self.money)
        self._last_hp = self.hp
        packet = self._packet(0.0, False, Reason.NONE)
        return sensor_vector(packet), self._info(packet)

    def _result(self) -> Reason:
        """Like the mod's room_result: died, left, solved (every need met), timed out."""
        room = self.current
        if self.hp <= 0:
            return Reason.DIED
        if not (-32 <= self.x <= room.width + 32 and -32 <= self.y <= room.height + 32):
            return Reason.LEFT_ROOM
        unmet = 0
        for need in room.needs():
            met = {"reach_goal": self._in_goal(), "collect_gold": not self.golds_left,
                   "kill_all": not room.enemies}.get(need, False)
            unmet += not met
        if unmet == 0:
            return Reason.SUCCESS
        if self.steps >= self.limit:
            return Reason.SUCCESS if room.objective == "survive" and unmet == 1 else Reason.TIMEOUT
        return Reason.NONE

    def step(self, action):
        if self._done:
            raise gym.error.ResetNeeded("Call reset() before stepping or after an episode ends.")
        if not self.action_space.contains(action):
            raise ValueError(f"Action {action!r} is outside {self.action_space}")
        self.buttons = self.action_buttons[int(action)]
        rewards = self.current.rewards()
        wants_goal = "reach_goal" in self.current.needs()
        reward, reason = 0.0, Reason.NONE
        frames = 0
        for _ in range(self.action_repeat):
            self._physics_frame(self.buttons)
            self.frame += 1
            self.steps += 1
            frames += 1
            frame_reward = rewards["per_step"]
            if wants_goal:
                distance = self._goal_distance()
                frame_reward += PROGRESS_PER_PIXEL * (self.last_distance - distance)
                self.last_distance = distance
            if self._in_hazard():
                self.hp = 0.0
                frame_reward += rewards["damage_taken"]
            if self.invincible > 0:
                self.invincible -= 1
            elif any(self._touching(ex, ey) for ex, ey in self.current.enemies):
                self.hp -= 1.0
                self.invincible = INVINCIBLE_FRAMES
                frame_reward += rewards["damage_taken"]
            for gold in [g for g in self.golds_left if self._touching(g[0], g[1])]:
                self.golds_left.remove(gold)
                self.money += gold[2]
                frame_reward += rewards["pickup_gold"] * gold[2]
            reason = self._result()
            if reason == Reason.SUCCESS:
                frame_reward += rewards["goal_reached"]
            reward += frame_reward
            self.episode_return += frame_reward
            if reason != Reason.NONE:
                break
        terminal = reason != Reason.NONE
        truncated = reason == Reason.TIMEOUT
        packet = self._packet(reward, terminal, reason)
        self._episode_stats.observe(packet.hp, packet.gold, self._last_hp)
        self._last_hp = packet.hp
        self._done = terminal
        if terminal:  # same course progression as the live game: advance on success, retry otherwise
            if reason == Reason.SUCCESS:
                if self.room == len(self.rooms):
                    self.completed_courses += 1
                self.room = self.room % len(self.rooms) + 1
                self.attempts = 0
        return sensor_vector(packet), float(reward), terminal and not truncated, truncated, self._info(packet, frames)
