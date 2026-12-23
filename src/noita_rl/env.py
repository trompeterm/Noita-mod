import random
from typing import TYPE_CHECKING, Any, ClassVar

import gymnasium as gym
import numpy as np

from noita_rl.combat import SHOP_HEAD_INDEX, combat_action_space
from noita_rl.episode import CourseProgress, episode_info, step_from_packets
from noita_rl.game.step import StepCommand
from noita_rl.spaces import SENSOR_VECTOR_SIZE, AgentPacket, sensor_vector

if TYPE_CHECKING:
    from noita_rl.game.protocol import Game


class CourseEnv(gym.Env):
    metadata: ClassVar[dict[str, list[str]]] = {"render_modes": []}

    def __init__(
        self,
        game: "Game",
        *,
        action_repeat: int = 4,
        rng_seed: int = 0,
        random_world: bool = True,
    ) -> None:
        super().__init__()
        if action_repeat < 1:
            msg = "action_repeat must be at least one game frame"
            raise ValueError(msg)
        self.game = game
        self._rng = random.Random(rng_seed)
        self.action_repeat = action_repeat
        self.random_world = random_world
        self._world_seed: int | None = None
        self._progress = CourseProgress()
        self.action_space = combat_action_space()
        self.observation_space = gym.spaces.Box(
            -np.inf,
            np.inf,
            shape=(SENSOR_VECTOR_SIZE,),
            dtype=np.float32,
        )
        self._packet: AgentPacket | None = None
        self._needs_reset = True

    def reset(
        self,
        *,
        seed: int | None = None,
        options: dict[str, Any] | None = None,  # noqa: ARG002
    ) -> tuple[np.ndarray, dict[str, Any]]:
        gym.Env.reset(self, seed=seed)
        if seed is not None:
            self._rng.seed(seed)
        self._needs_reset = True
        self._world_seed = self._rng.randrange(1, 2**31) if self.random_world else None
        packet = self.game.reset(world_seed=self._world_seed)
        self._packet = packet
        self._needs_reset = False
        extra = self._extra_info(packet)
        return sensor_vector(packet), episode_info(packet, self._progress, extra=extra)

    def _extra_info(self, packet: AgentPacket) -> dict[str, Any]:
        info: dict[str, Any] = {
            "depth": packet.depth,
            "biome_id": packet.biome_id,
            "held_slot": packet.held_slot,
            "in_workshop": packet.in_workshop,
        }
        if self._world_seed is not None:
            info["seed"] = self._world_seed
        return info

    def _cut_short(
        self, previous: AgentPacket, reason: str
    ) -> tuple[np.ndarray, float, bool, bool, dict[str, Any]]:
        self._needs_reset = True
        extra = self._extra_info(previous)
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
        if packet.frame - previous.frame != command.repeat and not packet.terminal:
            return self._cut_short(previous, "frame_delta")
        result = step_from_packets(previous, packet, self._progress)
        self._packet = packet
        self._progress = result.progress
        self._needs_reset = result.needs_reset
        result.info.update(self._extra_info(packet))
        return result.obs, result.reward, result.terminated, result.truncated, result.info

    def close(self) -> None:
        self._needs_reset = True
        self.game.close()
