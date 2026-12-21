from noita_rl.catalog.curriculum import Assignment
from noita_rl.game.channel import NO_COMMAND, RESTART, FileChannel
from noita_rl.game.headless_instance import NoitaInstance
from noita_rl.spaces import AgentPacket


class HeadlessGame:
    def __init__(
        self,
        instance: NoitaInstance,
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
    def last_assignment(self) -> Assignment | None:
        return self._last_assignment

    def _alive(self) -> bool:
        return self._instance.running()

    def reconnect(self) -> None:
        self._connect(restart=True)

    def _connect(self, restart: bool) -> None:
        self.channel = None
        while True:
            if restart:
                self.restarts += 1
                if self.restarts > self.max_restarts:
                    raise RuntimeError(
                        f"Noita crashed {self.restarts} times in {self._instance.workdir}; giving up"
                    )
                self._instance.restart()
            else:
                self._instance.start()
            channel = FileChannel(self._instance.channel_dir)
            try:
                channel.sync(self.launch_timeout_s, alive=self._alive)
            except TimeoutError as error:
                print(f"Noita in {self._instance.workdir} did not start: {error}", flush=True)
                restart = True
                continue
            self.channel = channel
            return

    def _act(self, mask: int, command: int, repeat: int) -> AgentPacket:
        assert self.channel is not None
        return self.channel.act(mask, command, repeat, self.step_timeout_s, alive=self._alive)

    def _ensure_channel(self) -> FileChannel:
        if self.channel is None:
            self._connect(restart=False)
        elif not self._alive():
            self._connect(restart=True)
        assert self.channel is not None
        return self.channel

    def reset(self, assignment: Assignment | None = None, *, room: int = 1) -> AgentPacket:
        self._last_assignment = assignment
        for _ in range(3):
            try:
                channel = self._ensure_channel()
                before = channel.read(channel.seq, self.step_timeout_s, alive=self._alive)[1]
                if assignment is not None:
                    channel.write_room(assignment.blueprint)
                    channel.write_snapshot(assignment.snap_text)
                command = RESTART if assignment is not None else room
                packet = self._act(0, command, 1)
                for _ in range(20):
                    if packet.episode != before.episode and not packet.terminal:
                        break
                    packet = self._act(0, NO_COMMAND, 1)
                else:
                    raise RuntimeError(
                        f"Noita did not reload room (last: room {packet.room_index}, ep {packet.episode})"
                    )
                return packet
            except TimeoutError as error:
                print(f"Noita stopped answering during reset: {error}", flush=True)
                self._connect(restart=True)
        raise RuntimeError(f"Could not reset Noita in {self._instance.workdir}")

    def step(self, mask: int, repeat: int) -> AgentPacket:
        return self._act(mask, NO_COMMAND, repeat)

    def close(self) -> None:
        self.channel = None
        self._instance.close()
