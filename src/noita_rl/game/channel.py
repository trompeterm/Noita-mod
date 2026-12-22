import contextlib
import time
from pathlib import Path
from typing import TYPE_CHECKING

from noita_rl.spaces import BUTTONS, AgentPacket, parse_packet

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

OBS_FILE, ACT_FILE = "noita_rl_obs.bin", "noita_rl_act.txt"
ROOM_FILE, SNAP_FILE = "noita_rl_room.txt", "noita_rl_snap.txt"
MAGIC = b"NRCH"
HEADER_BYTES = 8
REPLACE_ATTEMPTS = 200
LAST_REPLACE_ATTEMPT = REPLACE_ATTEMPTS - 1
NO_COMMAND, RESTART = -1, 0
SHOP_NONE = -1


def button_mask(buttons: "Iterable[str]") -> int:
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
        if len(data) < HEADER_BYTES or data[:4] != MAGIC:
            return None
        try:
            return int.from_bytes(data[4:8], "little"), parse_packet(data[8:])
        except ValueError:
            return None

    def read(
        self,
        seq: int | None = None,
        timeout_s: float = 30.0,
        alive: "Callable[[], bool] | None" = None,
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
                    msg = "the game process exited"
                    raise TimeoutError(msg)
            if time.monotonic() > deadline:
                state = f"last seq {found[0]}" if found else "no valid observation"
                msg = f"Noita did not answer action {seq} within {timeout_s:.0f} s ({state})"
                raise TimeoutError(msg)
            time.sleep(self.poll_s)

    def sync(
        self, timeout_s: float = 30.0, alive: "Callable[[], bool] | None" = None
    ) -> AgentPacket:
        self.seq, packet = self.read(None, timeout_s, alive)
        return packet

    def _atomic_write(self, path: Path, text: str) -> None:
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        for attempt in range(REPLACE_ATTEMPTS):
            try:
                tmp.replace(path)
            except PermissionError:
                if attempt == LAST_REPLACE_ATTEMPT:
                    raise
                time.sleep(0.001)
            else:
                return

    def write_room(self, blueprint: str) -> None:
        self._atomic_write(
            self.room_path, blueprint if blueprint.endswith("\n") else blueprint + "\n"
        )

    def write_snapshot(self, text: str | None) -> None:
        if text is None:
            with contextlib.suppress(OSError):
                self.snap_path.unlink(missing_ok=True)
            return
        self._atomic_write(self.snap_path, text if text.endswith("\n") else text + "\n")

    def read_snapshot(self) -> str | None:
        try:
            text = self.snap_path.read_text(encoding="utf-8")
        except OSError:
            return None
        return text.strip() or None

    def send(  # noqa: PLR0913
        self,
        mask: int,
        command: int = NO_COMMAND,
        repeat: int = 1,
        *,
        aim_bin: int = 0,
        aim_r: int = 0,
        shop: int = SHOP_NONE,
    ) -> int:
        self.seq += 1
        line = (
            f"{self.seq} {int(mask)} {int(command)} {max(1, int(repeat))} "
            f"{int(aim_bin)} {int(aim_r)} {int(shop)}\n"
        )
        tmp = self.act_path.with_name(ACT_FILE + ".tmp")
        tmp.write_text(line, encoding="ascii")
        for attempt in range(REPLACE_ATTEMPTS):
            try:
                tmp.replace(self.act_path)
            except PermissionError:
                if attempt == LAST_REPLACE_ATTEMPT:
                    raise
                time.sleep(0.001)
            else:
                break
        return self.seq

    def act(  # noqa: PLR0913
        self,
        mask: int,
        command: int = NO_COMMAND,
        repeat: int = 1,
        timeout_s: float = 30.0,
        alive: "Callable[[], bool] | None" = None,
        *,
        aim_bin: int = 0,
        aim_r: int = 0,
        shop: int = SHOP_NONE,
    ) -> AgentPacket:
        seq = self.send(mask, command, repeat, aim_bin=aim_bin, aim_r=aim_r, shop=shop)
        return self.read(seq, timeout_s, alive)[1]
