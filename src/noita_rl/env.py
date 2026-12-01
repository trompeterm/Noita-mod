from __future__ import annotations

import time
from collections.abc import Sequence
from typing import Any

import gymnasium as gym
import numpy as np

from noita_rl.settings import Settings
from noita_rl.telemetry.agent_packet import (
    BUTTONS,
    SENSOR_VECTOR_SIZE,
    AgentPacket,
    Reason,
    decode_agent_strip,
    sensor_vector,
)

MOVEMENT_ACTIONS = ((), ("left",), ("right",), ("jump",), ("left", "jump"), ("right", "jump"))


class NoitaRLEnv(gym.Env):
    """Train on a saved course in an already running Noita RL-agent session.

    Start a new game with Mode = RL agent and a saved course selected. Keep the
    window unminimized and disable pause on loss of focus. Only one environment
    may control a game. reset(options={"room": N}) selects a 1-based course room;
    otherwise resets advance after success and retry after failure. The last room
    wraps to room 1. A reset during an unfinished attempt retries that room.
    The constructor's room is the starting room, not a fixed training target.

    Observations are the normalised sensor_vector, not screenshots. Actions index
    action_buttons. action_repeat targets game frames, not captures. The game
    runs during Python computation: exact timing and deterministic resets are not
    available. seed seeds Gym's RNG only, not the running Noita simulation.
    """

    metadata = {"render_modes": []}
    realtime = True  # the game keeps running while Python computes (see training.Trainer)

    def __init__(
        self,
        *,
        room: int = 1,
        settings: Settings | None = None,
        auto_launch: bool = False,
        action_buttons: Sequence[Sequence[str]] = MOVEMENT_ACTIONS,
        room_order: str = "course",
        random_goals: bool = False,
        hide_position: bool = False,
    ) -> None:
        """room_order: "course" (advance on success, retry on failure) or "random" (any room,
        uniformly, each reset). random_goals: the mod moves the goal to a random reachable spot
        every attempt. hide_position: zero the absolute position in observations."""
        super().__init__()
        self.settings = settings or Settings()
        self._validate_room(room)
        if room_order not in ("course", "random"):
            raise ValueError('room_order must be "course" or "random"')
        self.room_order = room_order
        self.random_goals = bool(random_goals)
        self.hide_position = bool(hide_position)
        if self.settings.action_repeat < 1:
            raise ValueError("action_repeat must be at least one game frame")
        if self.settings.step_timeout_s <= 0 or self.settings.frame_wait_s <= 0:
            raise ValueError("step_timeout_s and frame_wait_s must be positive")
        self.room = room
        self.completed_courses = 0
        self.action_buttons = tuple(frozenset(buttons) for buttons in action_buttons)
        if not self.action_buttons or any(buttons - set(BUTTONS) for buttons in self.action_buttons):
            raise ValueError(f"Supply at least one action, using buttons from {BUTTONS}")
        self.action_space = gym.spaces.Discrete(len(self.action_buttons))
        self.observation_space = gym.spaces.Box(
            -np.inf, np.inf, shape=(SENSOR_VECTOR_SIZE,), dtype=np.float32,
        )
        self._auto_launch = auto_launch
        self._process = None
        self._capture = None
        self._input = None
        self._window = None
        self._hint = None
        self._packet: AgentPacket | None = None
        self._needs_reset = True

    @staticmethod
    def _validate_room(room: int) -> None:
        if isinstance(room, bool) or not isinstance(room, (int, np.integer)) or not 1 <= room <= 999:
            raise ValueError("room must be a 1-based course room number (1..999)")

    def _connect(self) -> None:
        # Lazy imports permit observation/action inspection and mocked tests off Windows.
        from noita_rl.platform.windows.capture import PrintWindowCapture
        from noita_rl.platform.windows.input import NoitaWindowInput
        from noita_rl.platform.windows.process import WindowsProcessController, make_dpi_aware

        make_dpi_aware()
        if self._input is not None:
            self._input.release_all()
        if self._process is None:
            self._process = WindowsProcessController(str(self.settings.noita_exe), [])
        window = self._process.find_window(self.settings.window_title)
        if window is None:
            if not self._auto_launch:
                raise RuntimeError("Start Noita in RL agent mode with a saved course before reset().")
            if not self._process.is_running():
                self._process.launch()
            window = self._process.wait_for_window(self.settings.window_title, self.settings.launch_timeout_s)
        self._window = window
        self._input = NoitaWindowInput(window.hwnd)
        self._capture = PrintWindowCapture()
        self._hint = None

    def _read_packet(self) -> AgentPacket:
        from noita_rl.platform.windows.process import client_area

        pixels = self._capture.capture(client_area(self._window.hwnd))
        packet, self._hint = decode_agent_strip(pixels, self._hint)
        return packet

    def _wait_packet(self, accept, deadline: float) -> AgentPacket:
        error = None
        while time.monotonic() < deadline:
            try:
                packet = self._read_packet()
            except ValueError as exc:
                error = exc
            else:
                if accept(packet):
                    return packet
            time.sleep(min(self.settings.frame_wait_s, 0.01))
        raise TimeoutError(
            "No matching course telemetry arrived. Check RL agent mode, an unminimized "
            "window, and pause-on-unfocus disabled."
        ) from error

    def _info(self, packet: AgentPacket, elapsed_frames: int = 0) -> dict[str, Any]:
        return {
            "frame": packet.frame, "episode_id": packet.episode, "room": packet.room_index,
            "attempt": packet.attempt, "steps": packet.steps, "max_steps": packet.max_steps,
            "episode_return": packet.episode_return, "elapsed_frames": elapsed_frames,
            "is_success": packet.terminal and packet.reason == Reason.SUCCESS,
            "reason": packet.reason.name.lower(), "telemetry": packet,
            "room_count": packet.room_count, "completed_courses": self.completed_courses,
            "course_complete": packet.terminal and packet.reason == Reason.SUCCESS
            and packet.room_index == packet.room_count,
        }

    def reset(self, *, seed: int | None = None, options: dict[str, Any] | None = None):
        super().reset(seed=seed)
        room = (options or {}).get("room")
        if room is not None:
            self._validate_room(room)
        self._needs_reset = True
        try:
            self._connect()
            before = self._wait_packet(lambda p: True, time.monotonic() + self.settings.step_timeout_s)
            if room is None:
                room = (int(self.np_random.integers(1, before.room_count + 1))
                        if self.room_order == "random" else self.room)
            if room > before.room_count:
                raise ValueError(f"Course has {before.room_count} rooms; requested room {room}")
            self._input.send_agent_command(int(room), random_goal=self.random_goals)
            packet = self._wait_packet(
                lambda p: p.cmd_seq == (before.cmd_seq + 1) % 256
                and p.episode != before.episode and p.room_index == room and not p.terminal,
                time.monotonic() + self.settings.step_timeout_s,
            )
            self._packet = packet
            self.room = room
            self._needs_reset = False
            return sensor_vector(packet, self.hide_position), self._info(packet)
        except Exception:
            if self._input is not None:
                self._input.release_all()
            raise

    def step(self, action: int):
        if self._needs_reset:
            raise gym.error.ResetNeeded("Call reset() before stepping or after an episode ends/errors.")
        if not self.action_space.contains(action):
            raise ValueError(f"Action {action!r} is outside {self.action_space}")
        previous = self._packet
        try:
            self._input.hold(self.action_buttons[int(action)])

            def ready(packet: AgentPacket) -> bool:
                if packet.episode != previous.episode or packet.cmd_seq != previous.cmd_seq:
                    raise RuntimeError(
                        "Noita changed episodes before Python captured the ending. "
                        "The transition cannot be recovered; call reset(). "
                        "Keep training updates short enough to observe the 30-frame terminal hold."
                    )
                return packet.frame > previous.frame and (
                    packet.terminal or packet.frame - previous.frame >= self.settings.action_repeat
                )

            packet = self._wait_packet(ready, time.monotonic() + self.settings.step_timeout_s)
            # Stop inputs during policy inference/updates and on all terminal paths.
            self._input.release_all()
            reward = float(packet.episode_return - previous.episode_return)
            truncated = bool(packet.terminal and packet.reason == Reason.TIMEOUT)
            terminated = bool(packet.terminal and not truncated)
            self._packet = packet
            self._needs_reset = packet.terminal
            # Update the target only from an ending actually returned to the learner.
            # The game may auto-advance while PPO computes; reset must not advance twice.
            if packet.terminal and packet.reason == Reason.SUCCESS:
                self.room = packet.room_index % packet.room_count + 1
                if packet.room_index == packet.room_count:
                    self.completed_courses += 1
            else:
                self.room = packet.room_index
            return (
                sensor_vector(packet, self.hide_position), reward, terminated, truncated,
                self._info(packet, packet.frame - previous.frame),
            )
        except Exception:
            self._needs_reset = True
            self._input.release_all()
            raise

    def close(self) -> None:
        # Leave the user's game open; no process restart is needed for training.
        self._needs_reset = True
        if self._input is not None:
            self._input.release_all()
        self._input = None
        self._window = None
        self._packet = None
