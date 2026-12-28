import random
from typing import TYPE_CHECKING, Any, ClassVar

import gymnasium as gym
import numpy as np

from noita_rl.catalog.curriculum import Assignment, Curriculum, GeneratedCurriculum, Outcome
from noita_rl.combat import SHOP_HEAD_INDEX, combat_action_space
from noita_rl.episode import CourseProgress, episode_info, step_from_packets
from noita_rl.episode_stats import EpisodeStats
from noita_rl.game.headless import HeadlessGame
from noita_rl.game.step import StepCommand
from noita_rl.spaces import (
    MAP_START,
    MEMORY_START,
    SENSOR_VECTOR_SIZE,
    VISIT_CELL,
    VISIT_PATCH,
    AgentPacket,
    Reason,
    sensor_vector,
)

if TYPE_CHECKING:
    from noita_rl.game.protocol import Game

MAX_COURSE_ROOM = 999
NEW_CELL_REWARD = 0.03


def draw_world_seed(rng: random.Random) -> int:
    return rng.randrange(1, 2**31)


class CourseEnv(gym.Env):
    metadata: ClassVar[dict[str, list[str]]] = {"render_modes": []}

    def __init__(
        self,
        game: "Game",
        *,
        curriculum: Curriculum | GeneratedCurriculum | None = None,
        room: int = 1,
        action_repeat: int = 4,
        rng_seed: int = 0,
        random_world: bool = False,
        stall_limit: int = 0,
        death_cost: float = 0.0,
        move_cost: float = 0.0,
        stall_cost: float = 0.0,
    ) -> None:
        super().__init__()
        if action_repeat < 1:
            msg = "action_repeat must be at least one game frame"
            raise ValueError(msg)
        self.game = game
        self.curriculum = curriculum
        self._rng = random.Random(rng_seed)
        self.action_repeat = action_repeat
        self.random_world = random_world
        self.stall_limit = stall_limit
        self.death_cost = death_cost
        self.move_cost = move_cost
        self.stall_cost = stall_cost
        self._stalled = 0
        self._world_seed: int | None = None
        self._progress = CourseProgress(room=room)
        self._assignment: Assignment | None = None
        self.action_space = combat_action_space()
        self.observation_space = gym.spaces.Box(
            -np.inf,
            np.inf,
            shape=(SENSOR_VECTOR_SIZE,),
            dtype=np.float32,
        )
        self._packet: AgentPacket | None = None
        self._needs_reset = True
        self._visited: set[tuple[int, int]] = set()
        self._deepest = 0.0
        self._episode_stats = EpisodeStats()

    @property
    def room(self) -> int:
        return self._progress.room

    @property
    def completed_courses(self) -> int:
        return self._progress.completed_courses

    @property
    def assignment(self) -> Assignment | None:
        return self._assignment

    @staticmethod
    def _validate_room(room: int) -> None:
        if (
            isinstance(room, bool)
            or not isinstance(room, (int, np.integer))
            or not 1 <= room <= MAX_COURSE_ROOM
        ):
            msg = "room must be a 1-based course room number (1..999)"
            raise ValueError(msg)

    def reset(
        self, *, seed: int | None = None, options: dict[str, Any] | None = None
    ) -> tuple[np.ndarray, dict[str, Any]]:
        gym.Env.reset(self, seed=seed)
        if seed is not None:
            self._rng.seed(seed)
        room = (options or {}).get("room", self._progress.room)
        self._validate_room(room)
        self._needs_reset = True
        self._world_seed = draw_world_seed(self._rng) if self.random_world else None
        self._world_seed = (options or {}).get("world_seed", self._world_seed)
        if self.curriculum is not None:
            self._assignment = self.curriculum.sample(self._rng)
            packet = self.game.reset(self._assignment, world_seed=self._world_seed)
        else:
            self._assignment = None
            packet = self.game.reset(room=room, world_seed=self._world_seed)
        self._packet = packet
        self._progress.room = room
        self._needs_reset = False
        self._visited.clear()
        self._stalled = 0
        self._deepest = packet.y
        extra = self._extra_info(packet)
        self._visit(packet)
        self._episode_stats.begin(packet.hp, packet.gold)
        extra.update(self._episode_stats.as_info(packet.hp))
        return self._observation(packet), episode_info(packet, self._progress, extra=extra)

    def _visit(self, packet: AgentPacket) -> bool:
        self._deepest = max(self._deepest, packet.y)
        cell = (int(packet.x // VISIT_CELL), int(packet.y // VISIT_CELL))
        new = cell not in self._visited
        self._visited.add(cell)
        return new

    def _observation(self, packet: AgentPacket) -> np.ndarray:
        obs = sensor_vector(packet)
        x, y = int(packet.x // VISIT_CELL), int(packet.y // VISIT_CELL)
        around = range(-(VISIT_PATCH // 2), VISIT_PATCH // 2 + 1)
        obs[MEMORY_START:MAP_START] = [
            *((x + dx, y + dy) in self._visited for dy in around for dx in around),
            (self._deepest - packet.y) / 512,
        ]
        return obs

    def _read_snap(self) -> str | None:
        if isinstance(self.game, HeadlessGame) and self.game.channel is not None:
            return self.game.channel.read_snapshot()
        return None

    def _observe_terminal(self, packet: AgentPacket) -> None:
        if self.curriculum is None or self._assignment is None or not packet.terminal:
            return
        reason = packet.reason.name.lower()
        snap = self._read_snap() if packet.reason == Reason.DIED else None
        self.curriculum.observe(
            Outcome(
                skill=self._assignment.skill,
                difficulty=self._assignment.difficulty,
                seed=self._assignment.seed,
                mix=self._assignment.mix,
                success=packet.reason in (Reason.SUCCESS, Reason.WON),
                reason=reason,
                blueprint=self._assignment.blueprint,
                snap_text=snap,
            )
        )

    def _extra_info(self, packet: AgentPacket) -> dict[str, Any]:
        info = _assignment_info(self._assignment, packet)
        if self._world_seed is not None:
            info["seed"] = self._world_seed
        return info

    def _cut_short(
        self, previous: AgentPacket, reason: str
    ) -> tuple[np.ndarray, float, bool, bool, dict[str, Any]]:
        self._needs_reset = True
        extra = self._extra_info(previous)
        info = episode_info(previous, self._progress, extra=extra)
        info.update(self._episode_stats.as_info(previous.hp))
        info.update(reason=reason, is_success=False, course_complete=False)
        return self._observation(previous), 0.0, False, True, info

    def step(self, action: np.ndarray) -> tuple[np.ndarray, float, bool, bool, dict[str, Any]]:
        if self._needs_reset:
            msg = "Call reset() before stepping or after an episode ends/errors."
            raise gym.error.ResetNeeded(msg)
        if not self.action_space.contains(action):
            msg = f"Action {action!r} is outside {self.action_space}"
            raise ValueError(msg)
        previous = self._packet
        if previous.in_workshop:
            command = StepCommand.workshop(int(action[SHOP_HEAD_INDEX]))
        else:
            command = StepCommand.from_combat(action, self.action_repeat)
        try:
            packet = self.game.step(command)
        except TimeoutError as error:
            print(
                f"Noita in {self.game.workdir} stopped answering: {error}; restarting", flush=True
            )
            self.game.reconnect()
            return self._cut_short(previous, "crash")
        if packet.episode != previous.episode:
            return self._cut_short(previous, "desync")
        if packet.frame - previous.frame != command.repeat and not packet.terminal:
            return self._cut_short(previous, "frame_delta")
        result = step_from_packets(previous, packet, self._progress)
        self._packet = packet
        self._progress = result.progress
        self._needs_reset = result.needs_reset
        self._episode_stats.observe(packet.hp, packet.gold, previous.hp)
        if self._assignment is not None or self._world_seed is not None:
            result.info.update(self._extra_info(packet))
        if result.needs_reset:
            result.info.update(self._episode_stats.as_info(packet.hp))
            self._observe_terminal(packet)
        new = self._visit(packet)
        died = result.terminated and result.info["reason"] == "died"
        reward = result.reward + NEW_CELL_REWARD * new - self.move_cost - self.death_cost * died
        self._stalled = 0 if new else self._stalled + 1
        if self.stall_limit and self._stalled >= self.stall_limit and not result.needs_reset:
            obs, _, *end = self._cut_short(packet, "stalled")
            return obs, -self.stall_cost, *end
        return self._observation(packet), reward, result.terminated, result.truncated, result.info

    def close(self) -> None:
        self._needs_reset = True
        self.game.close()


def _assignment_info(
    assignment: Assignment | None,
    packet: AgentPacket | None = None,
) -> dict[str, Any]:
    info: dict[str, Any] = {}
    if assignment is not None:
        info.update(
            {
                "room_name": assignment.room.name,
                "skill": assignment.skill.value
                if hasattr(assignment.skill, "value")
                else assignment.skill,
                "difficulty": assignment.difficulty,
                "seed": assignment.seed,
                "mix": assignment.mix.value,
                "start": assignment.start.value,
            }
        )
    if packet is not None:
        info.update(
            depth=packet.depth,
            biome_id=packet.biome_id,
            held_slot=packet.held_slot,
            in_workshop=packet.in_workshop,
        )
    return info
