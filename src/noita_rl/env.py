from __future__ import annotations

import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import gymnasium as gym
import numpy as np

from noita_rl.channel import NO_COMMAND, FileChannel, button_mask
from noita_rl.episode_stats import EpisodeStats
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
    ) -> None:
        super().__init__()
        self.settings = settings or Settings()
        self._validate_room(room)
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
        self._episode_stats = EpisodeStats()
        self._last_frame_rgb: np.ndarray | None = None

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
        self._last_frame_rgb = pixels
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
        info = {
            "frame": packet.frame, "episode_id": packet.episode, "room": packet.room_index,
            "attempt": packet.attempt, "steps": packet.steps, "max_steps": packet.max_steps,
            "episode_return": packet.episode_return, "elapsed_frames": elapsed_frames,
            "is_success": packet.terminal and packet.reason == Reason.SUCCESS,
            "reason": packet.reason.name.lower(), "telemetry": packet,
            "room_count": packet.room_count, "completed_courses": self.completed_courses,
            "course_complete": packet.terminal and packet.reason == Reason.SUCCESS
            and packet.room_index == packet.room_count,
        }
        if packet.terminal:
            info.update(self._episode_stats.as_info(packet.hp))
        return info

    def _begin_episode_stats(self, packet: AgentPacket) -> None:
        self._episode_stats.begin(packet.hp, packet.gold)

    def reset(self, *, seed: int | None = None, options: dict[str, Any] | None = None):
        super().reset(seed=seed)
        if (options or {}).get("blueprint") is not None:
            raise ValueError("Loading a new room needs the file channel (noita-headless); "
                             "the live game plays its saved course")
        room = (options or {}).get("room", self.room)
        self._validate_room(room)
        self._needs_reset = True
        try:
            self._connect()
            before = self._wait_packet(lambda p: True, time.monotonic() + self.settings.step_timeout_s)
            if room > before.room_count:
                raise ValueError(f"Course has {before.room_count} rooms; requested room {room}")
            self._input.send_agent_command(int(room))
            packet = self._wait_packet(
                lambda p: p.cmd_seq == (before.cmd_seq + 1) % 256
                and p.episode != before.episode and p.room_index == room and not p.terminal,
                time.monotonic() + self.settings.step_timeout_s,
            )
            self._packet = packet
            self.room = room
            self._needs_reset = False
            self._begin_episode_stats(packet)
            return sensor_vector(packet), self._info(packet)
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
            return self._transition(previous, packet)
        except Exception:
            self._needs_reset = True
            self._input.release_all()
            raise

    def _transition(self, previous: AgentPacket, packet: AgentPacket):
        """The Gym step result between two packets of the same episode."""
        reward = float(packet.episode_return - previous.episode_return)
        truncated = bool(packet.terminal and packet.reason == Reason.TIMEOUT)
        terminated = bool(packet.terminal and not truncated)
        self._episode_stats.observe(packet.hp, packet.gold, previous.hp)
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
            sensor_vector(packet), reward, terminated, truncated,
            self._info(packet, packet.frame - previous.frame),
        )

    def close(self) -> None:
        # Leave the user's game open; no process restart is needed for training.
        self._needs_reset = True
        if self._input is not None:
            self._input.release_all()
        self._input = None
        self._window = None
        self._packet = None


class HeadlessNoitaEnv(NoitaRLEnv):
    """A Noita instance this env launches and owns (Linux: Wine + Xvfb), in lockstep.

    The game waits for every action (noita_rl.channel.FileChannel), so the env is not
    real time: slow updates, other envs in a VecEnv and Python pauses cost nothing but
    wall-clock time. Same observations, actions, rewards and course progression as
    NoitaRLEnv. If the game stops answering (a Wine crash), the instance is restarted
    and the episode is returned as truncated, so one crash doesn't end a long run.

    reset(options={"blueprint": room}) plays a new room (a provision.Room, an NRE2 string or
    a noita_rl.levels.Level) in place of course room `room` (default 1), without restarting
    the game; the curriculum uses this. A Level is written to LEVEL_FILE in the channel
    directory and named on the action line ("@" + file), since its NRL1 text has spaces.
    info["room_name"] names the room being played.
    """

    realtime = False
    LEVEL_FILE = "noita_rl_level.txt"

    def __init__(self, *, game_dir: str | Path, workdir: str | Path, rooms: Sequence[str] = ("flat", "step"),
                 room: int = 1, action_repeat: int = 4, action_buttons: Sequence[Sequence[str]] = MOVEMENT_ACTIONS,
                 render_threads: int = 2, overlay: bool = False, gpu: str = "", step_timeout_s: float = 60.0,
                 launch_timeout_s: float = 180.0, max_restarts: int = 20, instance=None) -> None:
        super().__init__(room=room, settings=Settings(action_repeat=action_repeat),
                         action_buttons=action_buttons)
        if not rooms:
            raise ValueError("rooms: give at least one course room")
        import os

        os.environ.setdefault("NOITA_DIR", str(game_dir))  # levels.biome reads the game's biomes from here
        if instance is None:
            from noita_rl.platform.linux.instance import NoitaInstance

            instance = NoitaInstance(Path(game_dir), Path(workdir), list(rooms),
                                     render_threads=render_threads, overlay=overlay, gpu=gpu)
        self.instance = instance
        self.step_timeout_s = step_timeout_s
        self.launch_timeout_s = launch_timeout_s
        self.max_restarts = max_restarts
        self.restarts = 0
        self.channel = None
        self._masks = tuple(button_mask(buttons) for buttons in self.action_buttons)
        from noita_rl.provision import room_blueprint

        self.room_names = [room_blueprint(r)[0] for r in getattr(instance, "rooms", [])]

    def _alive(self) -> bool:
        return self.instance.running()

    def _connect(self, restart: bool) -> None:
        """(Re)start the game and attach to it, retrying a failed start."""
        self.channel = None
        while True:
            if restart:
                self.restarts += 1
                if self.restarts > self.max_restarts:
                    raise RuntimeError(f"Noita crashed {self.restarts} times in {self.instance.workdir}; giving up")
                self.instance.restart()
            else:
                self.instance.start()
            channel = FileChannel(self.instance.channel_dir)
            try:
                channel.sync(self.launch_timeout_s, alive=self._alive)
            except TimeoutError as error:
                print(f"Noita in {self.instance.workdir} did not start: {error}", flush=True)
                restart = True
                continue
            self.channel = channel
            return

    def _act(self, mask: int, command: int, repeat: int, blueprint: str | None = None):
        return self.channel.act(mask, command, repeat, self.step_timeout_s, alive=self._alive, blueprint=blueprint)

    def _info(self, packet: AgentPacket, elapsed_frames: int = 0) -> dict[str, Any]:
        info = super()._info(packet, elapsed_frames)
        if 1 <= packet.room_index <= len(self.room_names):
            info["room_name"] = self.room_names[packet.room_index - 1]
        return info

    @staticmethod
    def _blueprint(room) -> tuple[str, str]:
        """(name, payload) of a room to load, checked here so a bad one fails in Python: an
        NRE2 blueprint, or for a Level its NRL1 text (sent as a file, see _send_room)."""
        from noita_rl.generator import problem
        from noita_rl.levels.level import Level
        from noita_rl.provision import Room

        if isinstance(room, Level):
            return room.name, room.encode()  # encode() raises if the level can't be played
        if isinstance(room, Room):
            issue = problem(room)
            if issue:
                raise ValueError(f"Room {room.name} can't be played: {issue}")
            return room.name, room.encode()
        if isinstance(room, str) and room.startswith("NRL1;"):
            return room.split(";", 2)[1].removeprefix("name "), room
        if not isinstance(room, str) or not room.startswith("NRE2:"):
            raise ValueError("blueprint: give a provision.Room, a levels.Level, or an NRE2/NRL1 string")
        return room.rsplit(":", 1)[-1], room

    def reset(self, *, seed: int | None = None, options: dict[str, Any] | None = None):
        gym.Env.reset(self, seed=seed)
        room = (options or {}).get("room", self.room)
        self._validate_room(room)
        blueprint = (options or {}).get("blueprint")
        name, text = self._blueprint(blueprint) if blueprint is not None else (None, None)
        self._needs_reset = True
        for _ in range(3):  # a crash during the reset gets a restart and another try
            try:
                if self.channel is None:
                    self._connect(restart=False)
                elif not self._alive():
                    self._connect(restart=True)
                before = self.channel.read(self.channel.seq, self.step_timeout_s, alive=self._alive)[1]
                if room > before.room_count:
                    raise ValueError(f"Course has {before.room_count} rooms; requested room {room}")
                # A restart re-provisions the original course, so this loop resends the room.
                packet = self._act(0, room, 1, self._send_room(text))
                # The command takes effect on the next frame; step single frames until it has.
                for _ in range(10):
                    if packet.episode != before.episode and packet.room_index == room and not packet.terminal:
                        break
                    packet = self._act(0, NO_COMMAND, 1)
                else:
                    raise RuntimeError(f"Noita did not start room {room} (last packet: room "
                                       f"{packet.room_index}, episode {packet.episode})")
            except TimeoutError as error:
                print(f"Noita in {self.instance.workdir} stopped answering during reset: {error}", flush=True)
                self._connect(restart=True)
                continue
            if name is not None:
                self.room_names += [""] * (room - len(self.room_names))
                self.room_names[room - 1] = name
            self._packet, self.room, self._needs_reset = packet, room, False
            self._begin_episode_stats(packet)
            self._capture_display_frame()
            return sensor_vector(packet), self._info(packet)
        raise RuntimeError(f"Could not reset Noita in {self.instance.workdir}")

    def _send_room(self, text: str | None) -> str | None:
        """What goes on the action line for a room: NRE2 as is; an NRL1 level is written to
        LEVEL_FILE in the channel directory (again after every restart) and named."""
        if text is None or not text.startswith("NRL1;"):
            return text
        directory = Path(self.instance.channel_dir)
        directory.mkdir(parents=True, exist_ok=True)
        temporary = directory / (self.LEVEL_FILE + ".tmp")
        temporary.write_text(text, encoding="utf-8")
        temporary.replace(directory / self.LEVEL_FILE)
        return "@" + self.LEVEL_FILE

    def _cut_short(self, previous: AgentPacket, reason: str):
        self._needs_reset = True
        self._episode_stats.observe(previous.hp, previous.gold)
        info = self._info(previous)
        info.update(reason=reason, is_success=False, course_complete=False,
                    **self._episode_stats.as_info(previous.hp))
        return sensor_vector(previous), 0.0, False, True, info

    def step(self, action: int):
        if self._needs_reset:
            raise gym.error.ResetNeeded("Call reset() before stepping or after an episode ends/errors.")
        if not self.action_space.contains(action):
            raise ValueError(f"Action {action!r} is outside {self.action_space}")
        previous = self._packet
        try:
            packet = self._act(self._masks[int(action)], NO_COMMAND, self.settings.action_repeat)
        except TimeoutError as error:
            # The game died or stopped answering: restart it and end this episode as cut short.
            print(f"Noita in {self.instance.workdir} stopped answering: {error}; restarting", flush=True)
            self._connect(restart=True)
            return self._cut_short(previous, "crash")
        if packet.episode != previous.episode:
            # Only possible if the game stopped waiting for us (its own timeout): cut the
            # episode rather than return a transition across two attempts.
            return self._cut_short(previous, "desync")
        result = self._transition(previous, packet)
        self._capture_display_frame()
        return result

    def _capture_display_frame(self) -> None:
        display = getattr(self.instance, "display", None)
        if display is None:
            return
        try:
            from noita_rl.video import grab_x_display

            self._last_frame_rgb = grab_x_display(f":{display}")
        except Exception:  # noqa: BLE001 - optional for training throughput
            pass

    def close(self) -> None:
        self._needs_reset = True
        self.channel = None
        self.instance.close()
