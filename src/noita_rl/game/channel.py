import time
from pathlib import Path
from typing import TYPE_CHECKING

from noita_rl.spaces import BUTTONS, AgentPacket, parse_packet

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from noita_rl.game.step import StepCommand

OBS_FILE, ACT_FILE = "noita_rl_obs.bin", "noita_rl_act.txt"
MAGIC = b"NRCH"
HEADER_BYTES = 8
REPLACE_ATTEMPTS = 200
LAST_REPLACE_ATTEMPT = REPLACE_ATTEMPTS - 1
NO_COMMAND, RESTART = -1, 0


def button_mask(buttons: "Iterable[str]") -> int:
    by_name = {button.value: index for index, button in enumerate(BUTTONS)}
    return sum(1 << by_name[name] for name in buttons)


class FileChannel:
    def __init__(self, directory: Path, poll_s: float = 0.0005) -> None:
        self.directory = Path(directory)
        self.obs_path = self.directory / OBS_FILE
        self.act_path = self.directory / ACT_FILE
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

    def send(self, step: "StepCommand", command: int = NO_COMMAND) -> int:
        self.seq += 1
        line = (
            f"{self.seq} {int(step.mask)} {int(command)} {max(1, int(step.repeat))} "
            f"{int(step.aim_bin)} {int(step.aim_r)} {int(step.shop)}\n"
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

    def act(
        self,
        step: "StepCommand",
        command: int = NO_COMMAND,
        timeout_s: float = 30.0,
        alive: "Callable[[], bool] | None" = None,
    ) -> AgentPacket:
        seq = self.send(step, command)
        return self.read(seq, timeout_s, alive)[1]
