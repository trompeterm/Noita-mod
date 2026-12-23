from dataclasses import replace
from typing import TYPE_CHECKING

from noita_rl.combat import polar_aim_unit
from noita_rl.game.fixture import build_packet_bytes
from noita_rl.spaces import BUTTONS, AgentPacket, Reason, parse_packet

if TYPE_CHECKING:
    from pathlib import Path

    from noita_rl.catalog.curriculum import Assignment
    from noita_rl.game.step import StepCommand

_GOAL_X = 148.0


class SimGame:
    def __init__(self, workdir: "Path") -> None:
        self._workdir = workdir
        self._episode = 1
        self._frame = 0
        self._room = 1
        self._x = 24.0
        self._steps = 0
        self._episode_return = 0.0
        self._new_episode_after_terminal = False

    @property
    def workdir(self) -> str:
        return str(self._workdir)

    def _packet(self) -> AgentPacket:
        packet = parse_packet(build_packet_bytes())
        return replace(
            packet,
            frame=self._frame,
            episode=self._episode,
            room_index=self._room,
            room_count=1,
            steps=self._steps,
            x=self._x,
            episode_return=self._episode_return,
            terminal=False,
            reason=Reason.NONE,
            buttons=frozenset(),
        )

    def reset(
        self,
        _assignment: "Assignment | None" = None,
        *,
        room: int = 1,
        world_seed: int | None = None,
    ) -> AgentPacket:
        self.world_seed = world_seed
        if self._new_episode_after_terminal:
            self._episode += 1
            self._new_episode_after_terminal = False
        self._frame += 1
        self._room = room
        self._x = 24.0
        self._steps = 0
        self._episode_return = 0.0
        return self._packet()

    def step(self, command: "StepCommand") -> AgentPacket:
        mask, repeat = command.mask, command.repeat
        aim_bin, aim_r = command.aim_bin, command.aim_r
        buttons = frozenset(name for bit, name in enumerate(BUTTONS) if mask >> bit & 1)
        self._frame += repeat
        self._steps += repeat
        if "right" in buttons:
            self._x += 0.5 * repeat
        if "left" in buttons:
            self._x -= 0.5 * repeat
        aim_x, aim_y = polar_aim_unit(aim_bin)
        reward_delta = 0.01 * repeat
        self._episode_return += reward_delta
        terminal = False
        reason = Reason.NONE
        in_goal = False
        if self._x >= _GOAL_X:
            terminal = True
            reason = Reason.SUCCESS
            in_goal = True
            self._episode_return += 5.0
            self._new_episode_after_terminal = True
        return replace(
            self._packet(),
            buttons=buttons,
            aim_x=aim_x,
            aim_y=aim_y,
            echo_aim_bin=aim_bin,
            echo_aim_r=aim_r,
            reward=reward_delta,
            episode_return=self._episode_return,
            terminal=terminal,
            reason=reason,
            in_goal=in_goal,
        )

    def reconnect(self) -> None:
        pass

    def close(self) -> None:
        pass
