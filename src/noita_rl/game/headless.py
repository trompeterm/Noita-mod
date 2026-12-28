from typing import TYPE_CHECKING

from noita_rl.game.channel import NO_COMMAND, RESTART, FileChannel
from noita_rl.game.step import StepCommand

if TYPE_CHECKING:
    from noita_rl.catalog.curriculum import Assignment
    from noita_rl.game.headless_instance import NoitaInstance
    from noita_rl.spaces import AgentPacket

ROOM_START_FRAMES = 40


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
        self._last_assignment: Assignment | None = None

    @property
    def workdir(self) -> str:
        return str(self._instance.workdir)

    @property
    def last_assignment(self) -> "Assignment | None":
        return self._last_assignment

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
                            f"Noita crashed {self.restarts} times in a row "
                            f"in {self._instance.workdir}; giving up"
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

    def reset(
        self,
        assignment: "Assignment | None" = None,
        *,
        room: int = 1,
        world_seed: int | None = None,
    ) -> "AgentPacket":
        self._instance.world_seed = world_seed
        self._last_assignment = assignment
        for _ in range(3):
            try:
                if (
                    self._instance.world == "mines"
                    and self.channel is not None
                    and self._alive()
                ):
                    self._connect(restart=True, count_crash=False)
                channel = self._ensure_channel()
                before = channel.read(channel.seq, self.step_timeout_s, alive=self._alive)[1]
                if assignment is not None:
                    channel.write_room(assignment.blueprint)
                    channel.write_snapshot(assignment.snap_text)
                    packet = self._act(StepCommand(repeat=1), RESTART)
                elif 1 <= room <= len(self._instance.rooms):
                    packet = self._act(StepCommand(repeat=1), room)
                else:
                    msg = (
                        f"room {room} out of range for {len(self._instance.rooms)} "
                        "provisioned room(s)"
                    )
                    raise ValueError(msg)
                for _ in range(ROOM_START_FRAMES):
                    ready = packet.episode != before.episode and not packet.terminal
                    if assignment is None:
                        ready = ready and packet.room_index == room
                    if ready:
                        break
                    packet = self._act(StepCommand(repeat=1))
                else:
                    msg = (
                        f"Noita did not start room {room} "
                        f"(last: room {packet.room_index}, ep {packet.episode})"
                    )
                    raise RuntimeError(msg)
            except TimeoutError as error:
                print(f"Noita stopped answering during reset: {error}", flush=True)
                self._connect(restart=True)
            else:
                return packet
        msg = f"Could not reset Noita in {self._instance.workdir}"
        raise RuntimeError(msg)

    def step(self, command: StepCommand) -> "AgentPacket":
        packet = self._act(command)
        if packet.terminal:
            self.restarts = 0
        return packet

    def start_drawing(self) -> None:
        self._instance.start_drawing()
        self.step_timeout_s = 60.0

    def close(self) -> None:
        self.channel = None
        self._instance.close()
