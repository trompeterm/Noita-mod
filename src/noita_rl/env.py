import random
from collections.abc import Sequence
from typing import Any, ClassVar

import gymnasium as gym
import numpy as np

from noita_rl.catalog.curriculum import Assignment, Curriculum, Outcome
from noita_rl.episode import CourseProgress, episode_info, step_from_packets
from noita_rl.game.channel import button_mask
from noita_rl.game.headless import HeadlessGame
from noita_rl.game.protocol import Game
from noita_rl.spaces import BUTTONS, SENSOR_VECTOR_SIZE, AgentPacket, Reason, sensor_vector

MOVEMENT_ACTIONS = (
    (),
    ("left",),
    ("right",),
    ("jump",),
    ("left", "jump"),
    ("right", "jump"),
    ("fire",),
    ("right", "fire"),
    ("left", "fire"),
)


class CourseEnv(gym.Env):
    metadata: ClassVar[dict[str, list[str]]] = {"render_modes": []}

    def __init__(
        self,
        game: Game,
        *,
        curriculum: Curriculum | None = None,
        room: int = 1,
        action_repeat: int = 4,
        action_buttons: Sequence[Sequence[str]] = MOVEMENT_ACTIONS,
        rng_seed: int = 0,
    ) -> None:
        super().__init__()
        if action_repeat < 1:
            raise ValueError("action_repeat must be at least one game frame")
        self.game = game
        self.curriculum = curriculum
        self._rng = random.Random(rng_seed)
        self.action_repeat = action_repeat
        self._progress = CourseProgress(room=room)
        self._assignment: Assignment | None = None
        self.action_buttons = tuple(frozenset(buttons) for buttons in action_buttons)
        allowed = {b.value for b in BUTTONS}
        if not self.action_buttons or any(buttons - allowed for buttons in self.action_buttons):
            raise ValueError(f"Supply at least one action, using buttons from {BUTTONS}")
        self.action_space = gym.spaces.Discrete(len(self.action_buttons))
        self.observation_space = gym.spaces.Box(
            -np.inf,
            np.inf,
            shape=(SENSOR_VECTOR_SIZE,),
            dtype=np.float32,
        )
        self._masks = tuple(button_mask(buttons) for buttons in self.action_buttons)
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
            or not 1 <= room <= 999
        ):
            raise ValueError("room must be a 1-based course room number (1..999)")

    def reset(self, *, seed: int | None = None, options: dict[str, Any] | None = None):
        gym.Env.reset(self, seed=seed)
        if seed is not None:
            self._rng.seed(seed)
        room = (options or {}).get("room", self._progress.room)
        self._validate_room(room)
        self._needs_reset = True
        if self.curriculum is not None:
            self._assignment = self.curriculum.sample(self._rng)
            packet = self.game.reset(self._assignment)
        else:
            self._assignment = None
            packet = self.game.reset(room=room)
        self._packet = packet
        self._progress.room = room
        self._needs_reset = False
        extra = _assignment_info(self._assignment)
        return sensor_vector(packet), episode_info(packet, self._progress, extra=extra)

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
                success=packet.reason == Reason.SUCCESS,
                reason=reason,
                blueprint=self._assignment.blueprint,
                snap_text=snap,
            )
        )

    def _cut_short(self, previous: AgentPacket, reason: str):
        self._needs_reset = True
        extra = _assignment_info(self._assignment)
        info = episode_info(previous, self._progress, extra=extra)
        info.update(reason=reason, is_success=False, course_complete=False)
        return sensor_vector(previous), 0.0, False, True, info

    def step(self, action: int):
        if self._needs_reset:
            raise gym.error.ResetNeeded(
                "Call reset() before stepping or after an episode ends/errors."
            )
        if not self.action_space.contains(action):
            raise ValueError(f"Action {action!r} is outside {self.action_space}")
        previous = self._packet
        try:
            packet = self.game.step(self._masks[int(action)], self.action_repeat)
        except TimeoutError as error:
            print(
                f"Noita in {self.game.workdir} stopped answering: {error}; restarting", flush=True
            )
            self.game.reconnect()
            return self._cut_short(previous, "crash")
        if packet.episode != previous.episode:
            return self._cut_short(previous, "desync")
        result = step_from_packets(previous, packet, self._progress)
        self._packet = packet
        self._progress = result.progress
        self._needs_reset = result.needs_reset
        if self._assignment is not None:
            result.info.update(_assignment_info(self._assignment))
        if result.needs_reset:
            self._observe_terminal(packet)
        return result.obs, result.reward, result.terminated, result.truncated, result.info

    def close(self) -> None:
        self._needs_reset = True
        self.game.close()


def _assignment_info(assignment: Assignment | None) -> dict[str, Any]:
    if assignment is None:
        return {}
    return {
        "room_name": assignment.room.name,
        "skill": assignment.skill,
        "difficulty": assignment.difficulty,
        "seed": assignment.seed,
        "mix": assignment.mix.value,
        "start": assignment.start.value,
    }
