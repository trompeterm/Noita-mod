import os
import time
from collections.abc import Iterable
from pathlib import Path

from noita_rl.spaces import BUTTONS, AgentPacket, parse_packet

OBS_FILE, ACT_FILE = "noita_rl_obs.bin", "noita_rl_act.txt"
ROOM_FILE, SNAP_FILE = "noita_rl_room.txt", "noita_rl_snap.txt"
MAGIC = b"NRCH"
NO_COMMAND, RESTART = -1, 0


def button_mask(buttons: Iterable[str]) -> int:
    by_name = {button.value: index for index, button in enumerate(BUTTONS)}
    return sum(1 << by_name[name] for name in buttons)


class FileChannel:
    def __init__(self, directory: Path, poll_s: float = 0.0005) -> None:
        self.directory = Path(directory)
        self.obs_path = self.directory / OBS_FILE
        self.act_path = self.directory / ACT_FILE
        self.room_path = self.directory / ROOM_FILE
        self.snap_path = self.directory / SNAP_FILE
        self.poll_s = poll_s
        self.seq = 0

    def _try_read(self) -> tuple[int, AgentPacket] | None:
        try:
            data = self.obs_path.read_bytes()
        except OSError:
            return None
        if len(data) < 8 or data[:4] != MAGIC:
            return None
        try:
            return int.from_bytes(data[4:8], "little"), parse_packet(data[8:])
        except ValueError:
            return None

    def read(
        self, seq: int | None = None, timeout_s: float = 30.0, alive=None
    ) -> tuple[int, AgentPacket]:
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
                raise TimeoutError(
                    f"Noita did not answer action {seq} within {timeout_s:.0f} s ({state})"
                )
            time.sleep(self.poll_s)

    def sync(self, timeout_s: float = 30.0, alive=None) -> AgentPacket:
        self.seq, packet = self.read(None, timeout_s, alive)
        return packet

    def _atomic_write(self, path: Path, text: str) -> None:
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        for attempt in range(200):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:
                if attempt == 199:
                    raise
                time.sleep(0.001)

    def write_room(self, blueprint: str) -> None:
        self._atomic_write(
            self.room_path, blueprint if blueprint.endswith("\n") else blueprint + "\n"
        )

    def write_snapshot(self, text: str | None) -> None:
        if text is None:
            try:
                self.snap_path.unlink(missing_ok=True)
            except OSError:
                pass
            return
        self._atomic_write(self.snap_path, text if text.endswith("\n") else text + "\n")

    def read_snapshot(self) -> str | None:
        try:
            text = self.snap_path.read_text(encoding="utf-8")
        except OSError:
            return None
        return text.strip() or None

    def send(self, mask: int, command: int = NO_COMMAND, repeat: int = 1) -> int:
        self.seq += 1
        tmp = self.act_path.with_name(ACT_FILE + ".tmp")
        tmp.write_text(
            f"{self.seq} {int(mask)} {int(command)} {max(1, int(repeat))}\n", encoding="ascii"
        )
        for attempt in range(200):
            try:
                os.replace(tmp, self.act_path)
                break
            except PermissionError:
                if attempt == 199:
                    raise
                time.sleep(0.001)
        return self.seq

    def act(
        self,
        mask: int,
        command: int = NO_COMMAND,
        repeat: int = 1,
        timeout_s: float = 30.0,
        alive=None,
    ) -> AgentPacket:
        return self.read(self.send(mask, command, repeat), timeout_s, alive)[1]
