import random
from typing import TYPE_CHECKING, Any, ClassVar

import gymnasium as gym
import numpy as np

from noita_rl.catalog.curriculum import Assignment, Curriculum, MinesStarts, Outcome
from noita_rl.combat import SHOP_HEAD_INDEX, combat_action_space
from noita_rl.episode import CourseProgress, episode_info, step_from_packets
from noita_rl.game.headless import HeadlessGame
from noita_rl.game.step import StepCommand
from noita_rl.spaces import SENSOR_VECTOR_SIZE, AgentPacket, Reason, sensor_vector

if TYPE_CHECKING:
    from noita_rl.game.protocol import Game

MAX_COURSE_ROOM = 999


class CourseEnv(gym.Env):
    metadata: ClassVar[dict[str, list[str]]] = {"render_modes": []}

    def __init__(
        self,
        game: "Game",
        *,
        curriculum: Curriculum | None = None,
        mines_starts: MinesStarts | None = None,
        room: int = 1,
        action_repeat: int = 4,
        rng_seed: int = 0,
    ) -> None:
        super().__init__()
        if action_repeat < 1:
            msg = "action_repeat must be at least one game frame"
            raise ValueError(msg)
        self.game = game
        self.curriculum = curriculum
        self.mines_starts = mines_starts
        self._start = "live"
        self._rng = random.Random(rng_seed)
        self.action_repeat = action_repeat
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
        snap_text = None
        self._start = "live"
        if self.curriculum is not None:
            self._assignment = self.curriculum.sample(self._rng)
            self._start = self._assignment.start.value
            packet = self.game.reset(self._assignment)
        else:
            self._assignment = None
            if self.mines_starts is not None:
                snap_text = self.mines_starts.sample(self._rng)
            try:
                packet = self.game.reset(room=room, snap_text=snap_text)
            except RuntimeError:
                if snap_text is None:
                    raise
                print("mines snapshot start failed; live reset", flush=True)
                snap_text = None
                packet = self.game.reset(room=room, snap_text=None)
            self._start = "failure" if snap_text else "live"
        self._packet = packet
        self._progress.room = room
        self._needs_reset = False
        extra = _assignment_info(self._assignment, packet)
        extra["start"] = self._start
        return sensor_vector(packet), episode_info(packet, self._progress, extra=extra)

    def _read_snap(self) -> str | None:
        if isinstance(self.game, HeadlessGame) and self.game.channel is not None:
            return self.game.channel.read_snapshot()
        return None

    def _observe_terminal(self, packet: AgentPacket) -> None:
        if not packet.terminal:
            return
        reason = packet.reason.name.lower()
        snap = self._read_snap() if packet.reason == Reason.DIED else None
        if self.mines_starts is not None:
            self.mines_starts.observe(reason, packet.depth, snap)
        if self.curriculum is None or self._assignment is None:
            return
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

    def _cut_short(
        self, previous: AgentPacket, reason: str
    ) -> tuple[np.ndarray, float, bool, bool, dict[str, Any]]:
        self._needs_reset = True
        extra = _assignment_info(self._assignment, previous)
        extra["start"] = self._start
        info = episode_info(previous, self._progress, extra=extra)
        info.update(reason=reason, is_success=False, course_complete=False)
        return sensor_vector(previous), 0.0, False, True, info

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
        if packet.frame - previous.frame != self.action_repeat and not packet.terminal:
            return self._cut_short(previous, "frame_delta")
        result = step_from_packets(previous, packet, self._progress)
        self._packet = packet
        self._progress = result.progress
        self._needs_reset = result.needs_reset
        if self._assignment is not None:
            result.info.update(_assignment_info(self._assignment, packet))
        result.info["start"] = self._start
        if result.needs_reset:
            self._observe_terminal(packet)
        return result.obs, result.reward, result.terminated, result.truncated, result.info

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
                "skill": assignment.skill,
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
