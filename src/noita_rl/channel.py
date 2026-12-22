"""The lockstep file channel to a headless Noita (mod/files/agent/agent.lua, A.exchange).

Unlike the screen strip, the game waits here for Python at every decision frame, so a
policy update or a slow neighbour never makes the game run ahead of the agent:

    mod -> Python  noita_rl_obs.bin  b"NRCH", u32 seq (LE), then the telemetry packet
    Python -> mod  noita_rl_act.txt  "seq mask command repeat sum", padded to ACT_BYTES

An observation is tagged with the seq of the last action the mod applied. send() writes
the next action; read(seq) waits for the observation that follows it. Both files are
overwritten in place, because the mod keeps them open.
"""

from __future__ import annotations

import ctypes
import os
import select
import sys
import time
from collections.abc import Iterable
from pathlib import Path

from noita_rl.telemetry.agent_packet import BUTTONS, AgentPacket, parse_packet

OBS_FILE, ACT_FILE = "noita_rl_obs.bin", "noita_rl_act.txt"
MAGIC = b"NRCH"
NO_COMMAND, RESTART = -1, 0
ACT_BYTES = 48


def button_mask(buttons: Iterable[str]) -> int:
    return sum(1 << BUTTONS.index(name) for name in buttons)


def _watch(path: Path):
    """A file that becomes readable when `path` is written to (Linux inotify), or None."""
    if not sys.platform.startswith("linux"):
        return None
    libc = ctypes.CDLL(None)
    fd = libc.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)
    if fd < 0:  # the user has too many already
        return None
    events = open(fd, "rb", buffering=0)
    in_modify = 2
    return events if libc.inotify_add_watch(fd, os.fsencode(path), in_modify) >= 0 else None


class FileChannel:
    def __init__(self, directory: Path, poll_s: float = 0.0005) -> None:
        self.directory = Path(directory)
        self.obs_path = self.directory / OBS_FILE
        self.act_path = self.directory / ACT_FILE
        self.poll_s = poll_s
        self.seq = 0  # last action seq sent (or seen, after sync)
        self.obs_path.touch()
        self._events = _watch(self.obs_path)
        self.act_path.touch()

    def _wait(self) -> None:
        """Until the game writes something, or a moment has passed."""
        if self._events is None:
            time.sleep(self.poll_s)
        elif select.select([self._events], [], [], 0.1)[0]:
            self._events.read(4096)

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
            self._wait()

    def sync(self, timeout_s: float = 30.0, alive=None) -> AgentPacket:
        """Attach to a waiting game: continue from the seq it last applied."""
        self.seq, packet = self.read(None, timeout_s, alive)
        return packet

    def send(self, mask: int, command: int = NO_COMMAND, repeat: int = 1) -> int:
        self.seq += 1
        action = (self.seq, int(mask), int(command), max(1, int(repeat)))
        with open(self.act_path, "r+b", buffering=0) as file:  # not truncated
            file.write(f"{' '.join(map(str, action))} {sum(action)}".ljust(ACT_BYTES).encode())
        return self.seq

    def act(self, mask: int, command: int = NO_COMMAND, repeat: int = 1,
            timeout_s: float = 30.0, alive=None) -> AgentPacket:
        """Send an action and return the observation at the next decision frame."""
        return self.read(self.send(mask, command, repeat), timeout_s, alive)[1]
