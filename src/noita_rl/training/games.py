import multiprocessing
import selectors
import signal
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from noita_rl.agents.base import Transition

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from multiprocessing.connection import Connection

    import gymnasium as gym
    import numpy as np

CLOSE_TIMEOUT_S = 30.0


@dataclass(slots=True)
class Turn:
    env_id: int
    obs: "np.ndarray"
    played: Transition | None = None
    result: dict[str, Any] | None = None


class GamePool:
    def __init__(self, factories: "Sequence[Callable[[], gym.Env]]") -> None:
        self.num_envs = len(factories)
        probe = factories[0]()
        self.observation_space = probe.observation_space
        self.action_space = probe.action_space
        probe.close()
        context = multiprocessing.get_context("fork")
        self._selector = selectors.DefaultSelector()
        self._connections: list[Connection] = []
        self._processes = []
        for env_id, factory in enumerate(factories):
            ours, theirs = context.Pipe()
            process = context.Process(target=_play, args=(env_id, factory, theirs), daemon=True)
            process.start()
            theirs.close()
            self._selector.register(ours, selectors.EVENT_READ, env_id)
            self._connections.append(ours)
            self._processes.append(process)

    def ready(self) -> list[Turn]:
        turns = []
        for key, _ in self._selector.select():
            try:
                turns.append(key.fileobj.recv())
            except (EOFError, ConnectionResetError) as error:
                msg = f"Game {key.data} stopped; its error is above"
                raise RuntimeError(msg) from error
        return turns

    def act(self, turns: list[Turn], actions: "np.ndarray") -> None:
        for turn, action in zip(turns, actions, strict=True):
            self._connections[turn.env_id].send(action)

    def close(self) -> None:
        self._selector.close()
        for connection, process in zip(self._connections, self._processes, strict=True):
            if process.is_alive():
                connection.send(None)
        for process in self._processes:
            process.join(CLOSE_TIMEOUT_S)
            if process.is_alive():
                process.terminate()


def _play(env_id: int, factory: "Callable[[], gym.Env]", connection: "Connection") -> None:
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    env = factory()
    try:
        obs, info = env.reset()
        turn = Turn(env_id, obs)
        while True:
            connection.send(turn)
            action = connection.recv()
            if action is None:
                return
            next_obs, reward, terminated, truncated, result = env.step(action)
            del info["telemetry"]
            next_info = {key: value for key, value in result.items() if key != "telemetry"}
            played = Transition(
                obs,
                action,
                float(reward),
                next_obs,
                terminated,
                truncated,
                info,
                env_id,
                next_info,
            )
            obs, info = env.reset() if played.done else (next_obs, result)
            turn = Turn(env_id, obs, played, result)
    finally:
        env.close()
