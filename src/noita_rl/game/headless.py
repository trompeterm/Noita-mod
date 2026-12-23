from typing import TYPE_CHECKING

from noita_rl.game.channel import NO_COMMAND, RESTART, FileChannel
from noita_rl.game.step import StepCommand

if TYPE_CHECKING:
    from noita_rl.game.headless_instance import NoitaInstance
    from noita_rl.spaces import AgentPacket

SPAWN_FRAMES = 40


class HeadlessGame:
    def __init__(
        self,
        instance: "NoitaInstance",
        *,
        step_timeout_s: float = 60.0,
        launch_timeout_s: float = 180.0,
        max_restarts: int = 20,
    ) -> None:
        self._instance = instance
        self.step_timeout_s = step_timeout_s
        self.launch_timeout_s = launch_timeout_s
        self.max_restarts = max_restarts
        self.restarts = 0
        self.channel: FileChannel | None = None

    @property
    def workdir(self) -> str:
        return str(self._instance.workdir)

    @property
    def capture(self) -> tuple[int, int, int]:
        display = self._instance.display
        if display is None:
            msg = "Noita display is not running"
            raise RuntimeError(msg)
        return display, self._instance.width, self._instance.height

    def _alive(self) -> bool:
        return self._instance.running()

    def reconnect(self) -> None:
        self._connect(restart=True)

    def _connect(self, *, restart: bool, count_crash: bool = True) -> None:
        self.channel = None
        while True:
            if restart:
                if count_crash:
                    self.restarts += 1
                    if self.restarts > self.max_restarts:
                        msg = (
                            f"Noita crashed {self.restarts} times in {self._instance.workdir}; "
                            "giving up"
                        )
                        raise RuntimeError(msg)
                self._instance.restart()
            else:
                self._instance.start()
            channel = FileChannel(self._instance.channel_dir)
            try:
                channel.sync(self.launch_timeout_s, alive=self._alive)
            except TimeoutError as error:
                print(f"Noita in {self._instance.workdir} did not start: {error}", flush=True)
                restart = True
                count_crash = True
                continue
            self.channel = channel
            return

    def _act(self, step: StepCommand, command: int = NO_COMMAND) -> "AgentPacket":
        channel = self._ensure_channel()
        return channel.act(step, command, self.step_timeout_s, alive=self._alive)

    def _ensure_channel(self) -> FileChannel:
        if self.channel is None:
            self._connect(restart=False)
        elif not self._alive():
            self._connect(restart=True)
        if self.channel is None:
            msg = "Noita channel is not available"
            raise RuntimeError(msg)
        return self.channel

    def reset(self, *, world_seed: int | None = None) -> "AgentPacket":
        self._instance.world_seed = world_seed
        for _ in range(3):
            try:
                if self.channel is not None and self._alive():
                    self._connect(restart=True, count_crash=False)
                channel = self._ensure_channel()
                before = channel.read(channel.seq, self.step_timeout_s, alive=self._alive)[1]
                packet = self._act(StepCommand(repeat=1), RESTART)
                for _ in range(SPAWN_FRAMES):
                    if packet.episode != before.episode and not packet.terminal:
                        return packet
                    packet = self._act(StepCommand(repeat=1))
                if not packet.terminal:
                    return packet
                msg = (
                    f"Noita did not spawn (last: ep {packet.episode}, reason {packet.reason.name})"
                )
                raise RuntimeError(msg)
            except TimeoutError as error:
                print(f"Noita stopped answering during reset: {error}", flush=True)
                self._connect(restart=True)
        msg = f"Could not reset Noita in {self._instance.workdir}"
        raise RuntimeError(msg)

    def step(self, command: StepCommand) -> "AgentPacket":
        return self._act(command)

    def close(self) -> None:
        self.channel = None
        self._instance.close()
