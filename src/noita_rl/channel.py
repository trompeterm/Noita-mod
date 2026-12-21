"""The lockstep file channel to a headless Noita (mod/files/agent/agent.lua, A.exchange).

Unlike the screen strip, the game waits here for Python at every decision frame, so a
policy update or a slow neighbour never makes the game run ahead of the agent:

    mod -> Python  noita_rl_obs.bin  b"NRCH", u32 seq (LE), then the telemetry packet
    Python -> mod  noita_rl_act.txt  "seq mask command repeat [blueprint]"

An observation is tagged with the seq of the last action the mod applied. send() writes
the next action; read(seq) waits for the observation that follows it. A command that
starts course room N may carry an NRE2 blueprint: the mod puts that room in place of room N
first, so a running game can be handed new rooms.
"""

from __future__ import annotations

import os
import time
from collections.abc import Iterable
from pathlib import Path

from noita_rl.telemetry.agent_packet import BUTTONS, AgentPacket, parse_packet

OBS_FILE, ACT_FILE = "noita_rl_obs.bin", "noita_rl_act.txt"
MAGIC = b"NRCH"
NO_COMMAND, RESTART = -1, 0


def button_mask(buttons: Iterable[str]) -> int:
    return sum(1 << BUTTONS.index(name) for name in buttons)


class FileChannel:
    def __init__(self, directory: Path, poll_s: float = 0.0005) -> None:
        self.directory = Path(directory)
        self.obs_path = self.directory / OBS_FILE
        self.act_path = self.directory / ACT_FILE
        self.poll_s = poll_s
        self.seq = 0  # last action seq sent (or seen, after sync)

    def _try_read(self) -> tuple[int, AgentPacket] | None:
        try:
            data = self.obs_path.read_bytes()
        except OSError:
            return None
        if len(data) < 8 or data[:4] != MAGIC:
            return None
        try:  # a half-written file fails the packet length or checksum: read again
            return int.from_bytes(data[4:8], "little"), parse_packet(data[8:])
        except ValueError:
            return None

    def read(self, seq: int | None = None, timeout_s: float = 30.0, alive=None) -> tuple[int, AgentPacket]:
        """Wait for an observation tagged `seq` (any observation if None).

        alive: optional callable; when it returns False (the game exited), give up at once
        instead of waiting out the timeout.
        """
        deadline = time.monotonic() + timeout_s
        next_check = time.monotonic() + 0.5
        while True:
            found = self._try_read()
            if found and (seq is None or found[0] == seq):
                return found
            if alive is not None and time.monotonic() > next_check:
                next_check = time.monotonic() + 0.5
                if not alive():
                    raise TimeoutError("the game process exited")
            if time.monotonic() > deadline:
                state = f"last seq {found[0]}" if found else "no valid observation"
                raise TimeoutError(f"Noita did not answer action {seq} within {timeout_s:.0f} s ({state})")
            time.sleep(self.poll_s)

    def sync(self, timeout_s: float = 30.0, alive=None) -> AgentPacket:
        """Attach to a waiting game: continue from the seq it last applied."""
        self.seq, packet = self.read(None, timeout_s, alive)
        return packet

    def send(self, mask: int, command: int = NO_COMMAND, repeat: int = 1, blueprint: str | None = None) -> int:
        # A room: an NRE2 blueprint, or "@<file>" naming a level file (NRL1) in the channel directory.
        if blueprint is not None and (command < 1 or not blueprint.startswith(("NRE2:", "@"))
                                      or any(c.isspace() for c in blueprint)):
            raise ValueError("A blueprint goes with a room number and is an NRE2 string or @file without spaces")
        self.seq += 1
        tmp = self.act_path.with_name(ACT_FILE + ".tmp")
        line = f"{self.seq} {int(mask)} {int(command)} {max(1, int(repeat))}" + (f" {blueprint}" if blueprint else "")
        tmp.write_text(line + "\n", encoding="ascii")
        for attempt in range(200):  # the mod never sees a half-written action
            try:
                os.replace(tmp, self.act_path)
                break
            except PermissionError:  # Windows: the reader has the file open right now
                if attempt == 199:
                    raise
                time.sleep(0.001)
        return self.seq

    def act(self, mask: int, command: int = NO_COMMAND, repeat: int = 1,
            timeout_s: float = 30.0, alive=None, blueprint: str | None = None) -> AgentPacket:
        """Send an action and return the observation at the next decision frame."""
        return self.read(self.send(mask, command, repeat, blueprint), timeout_s, alive)[1]
