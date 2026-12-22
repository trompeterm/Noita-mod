"""Collect experience from many games that don't wait for each other, on one or more nodes.

A Stable-Baselines3 VecEnv steps all games together, so every step takes as long as the
slowest game. Here each game runs in its own process with its own copy of the policy:

    trainer -> game   ("go", version, policy)   play with these weights
    game -> trainer   ("steps", version, chunk) every CHUNK steps
    trainer -> game   ("stop",)                 enough steps: finish the current one
    game -> trainer   ("end", version, chunk)   the rest; then wait for the next "go"

Games stand still while the trainer updates, so every step it learns from was played by the
current policy, as in ordinary PPO. A frozen game holds up nobody (FLUSH_S).
Games connect over TCP, also on the trainer's own node; `noita-rl games` adds another node's.
Messages are pickled, so the key (NOITA_GAMES_KEY) must stay private to the job.
"""

from __future__ import annotations

import multiprocessing as mp
import os
import pickle
import secrets
import signal
import threading
import time
from multiprocessing.connection import Client, Listener, wait
from typing import Any

import numpy as np

CHUNK = 16
FLUSH_S = 1.0  # how long an update waits for a game to finish its step
KEY_VARIABLE = "NOITA_GAMES_KEY"


class GamePool:
    """The trainer's side: starts the local games and hands out their experience."""

    def __init__(self, env: str, params: dict[str, Any], num_envs: int, *, seed: int = 0,
                 local: int | None = None, port: int = 0) -> None:
        self.num_envs = num_envs
        local = num_envs if local is None else local
        self._setup = (env, params, seed)
        key = os.environ.get(KEY_VARIABLE) or secrets.token_hex(32)
        self._listener = Listener(("127.0.0.1" if local == num_envs else "0.0.0.0", port), backlog=256,
                                  authkey=key.encode())
        self.address = ("127.0.0.1", self._listener.address[1])
        self._games: dict[Any, dict] = {}  # connection -> its state
        self._joined: list = []  # connections accepted by the thread, not in _games yet
        self._version, self._policy = 0, None
        self.missed = 0  # times an update didn't wait any longer for a game
        threading.Thread(target=self._accept, daemon=True).start()
        self._processes = start_games(self.address, key, local)
        if params.get("fast"):
            from noita_rl.envs import pin_to_core

            pin_to_core(-1)  # the last core: ours alone if the job has one more than games
        try:
            while not any(game["ready"] for game in self._games.values()):
                self._receive(1.0)
        except BaseException:
            self.close()
            raise

    def _accept(self) -> None:
        index = 0
        while True:
            try:
                connection = self._listener.accept()
                connection.send(("setup", index, *self._setup))
            except OSError:
                if self._listener is None:
                    return
                continue
            except Exception as error:  # wrong key, or not one of our games
                print(f"Refused a connection to the game pool: {type(error).__name__}", flush=True)
                continue
            index += 1  # unique over all nodes: it also seeds the order of rooms
            self._joined.append(connection)

    def _receive(self, timeout: float) -> None:
        """Take in whatever the games sent."""
        while self._joined:
            self._games[self._joined.pop()] = {"ready": False, "playing": None, "chunks": []}
        if not self._games:
            if self._processes and not any(process.is_alive() for process in self._processes):
                raise RuntimeError("Every game process has died; see the errors above")
            time.sleep(min(timeout, 0.05))
            return
        for connection in wait(list(self._games), timeout):
            game = self._games[connection]
            try:
                kind, *message = connection.recv()
                if kind == "ready":
                    game["ready"], spec = True, message[0]
                    self.observation_space, self.action_space = spec["observation_space"], spec["action_space"]
                    self._attributes = spec["attributes"]
                else:
                    version, chunk = message
                    if version == self._version and chunk["rewards"].size:
                        game["chunks"].append(chunk)
                    if kind == "end":
                        game["playing"] = None
                if self._policy is not None and game["playing"] is None and not self._stopping:
                    self._go(connection)
            except (EOFError, OSError):
                print(f"Lost a game; {len(self._games) - 1} left", flush=True)
                # What it already sent stays part of this rollout.
                self._lost.extend([game["chunks"]] if game["chunks"] else [])
                del self._games[connection]

    def _go(self, connection) -> None:
        connection.send(("go", self._version, self._policy))
        self._games[connection]["playing"] = self._version

    _stopping = False
    _lost: list = []

    def collect(self, policy: bytes, steps: int) -> list[list[dict]]:
        """Play at least `steps` steps with this policy. Returns each game's consecutive chunks."""
        self._version += 1
        self._policy, self._stopping, self._lost = policy, False, []
        for connection, game in list(self._games.items()):
            game["chunks"] = []
            if game["ready"] and game["playing"] is None:
                try:
                    self._go(connection)
                except OSError:
                    pass  # _receive notices and drops it
        while sum(chunk["rewards"].size for chunks in self._chunks() for chunk in chunks) < steps:
            self._receive(1.0)
        self._stopping = True
        # Only wait for games that are really playing: a frozen one costs FLUSH_S once.
        waiting = []
        for connection, game in self._games.items():
            if game["playing"] == self._version:
                try:
                    connection.send(("stop",))
                except OSError:
                    continue  # _receive notices and drops it
                if game["chunks"]:
                    waiting.append(connection)
        deadline = time.monotonic() + FLUSH_S
        while any(c in self._games and self._games[c]["playing"] is not None for c in waiting):
            left = deadline - time.monotonic()
            if left <= 0:
                self.missed += 1
                break
            self._receive(left)
        return self._chunks()

    def _chunks(self) -> list[list[dict]]:
        return self._lost + [game["chunks"] for game in self._games.values() if game["chunks"]]

    def get_attr(self, name: str) -> list:
        return [self._attributes[name]]

    def close(self) -> None:
        listener, self._listener = self._listener, None
        if listener is None:
            return
        listener.close()
        for connection in [*self._games, *self._joined]:
            connection.close()  # a game stops when its connection is gone
        deadline = time.monotonic() + 20
        for process in self._processes:
            process.join(max(0.0, deadline - time.monotonic()))
            if process.is_alive():
                process.terminate()


def start_games(address: tuple[str, int], key: str, count: int) -> list:
    context = mp.get_context("spawn")
    processes = [context.Process(target=play, args=(address, key, slot), daemon=True) for slot in range(count)]
    for process in processes:
        process.start()
    return processes


def join_pool(host: str, port: int, count: int) -> int:
    """`noita-rl games`: add this machine's games to a trainer elsewhere, until it is done."""
    for process in start_games((host, port), os.environ[KEY_VARIABLE], count):
        process.join()
    return 0


def play(address: tuple[str, int], key: str, slot: int) -> None:
    """One game: a process of its own."""
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # Ctrl+C stops the trainer, which stops us
    connection = _connect(address, key)
    try:
        _, index, name, params, seed = connection.recv()
        _play(connection, index, name, params, seed, slot)
    except (EOFError, ConnectionError):
        pass  # the trainer is done


def _connect(address: tuple[str, int], key: str, patience_s: float = 300.0):
    deadline = time.monotonic() + patience_s
    while True:
        try:
            return Client(address, authkey=key.encode())
        except ConnectionRefusedError:  # on another node we may be up before the trainer
            if time.monotonic() > deadline:
                raise
            time.sleep(1)


def _play(connection, index: int, name: str, params: dict, seed: int, slot: int) -> None:
    from noita_rl.agents.mlp import forward, log_softmax
    from noita_rl.envs import env_params, make_env, pin_to_core

    rng = np.random.default_rng((seed, index))
    if params.get("fast"):
        pin_to_core(slot)
    env = make_env(name, env_params(name, params, index))
    try:
        inner = env.unwrapped
        connection.send(("ready", {
            "observation_space": env.observation_space, "action_space": env.action_space,
            "attributes": {"action_buttons": getattr(inner, "action_buttons", ()),
                           "realtime": getattr(inner, "realtime", False)}}))
        obs, start = None, True
        episode_return, length = 0.0, 0
        while True:
            _, version, blob = connection.recv()
            policy = pickle.loads(blob)
            if obs is None:
                obs = env.reset()[0]
            rows, episodes, stopping = [], [], False
            while not stopping:
                logits = forward(policy["actor"], obs[None])[-1]
                action = sample(logits[0], rng)
                next_obs, reward, terminated, truncated, info = env.step(action)
                episode_return, length = episode_return + reward, length + 1
                done = terminated or truncated
                if done:
                    plain = {k: v for k, v in info.items() if isinstance(v, (bool, int, float, str))}
                    episodes.append((plain, episode_return, length))
                    episode_return, length = 0.0, 0
                    if truncated and not terminated:  # it could have gone on: as SB3 does
                        reward += policy["gamma"] * _value(policy, next_obs)
                    next_obs = env.reset()[0]
                rows.append((obs, logits[0], action, reward, start))
                obs, start = next_obs, done
                if connection.poll():
                    connection.recv()  # "stop" is all that can come now
                    stopping = True
                if stopping or len(rows) == CHUNK:
                    columns = [np.asarray(column, dtype=np.float32) for column in zip(*rows)]
                    chunk = dict(zip(("obs", "logits", "actions", "rewards", "starts"), columns))
                    chosen = chunk["actions"].astype(int)
                    chunk["log_probs"] = log_softmax(chunk.pop("logits"))[np.arange(len(rows)), chosen]
                    # The values of these steps, and what the game is worth from here on, if this
                    # turns out to be the last chunk.
                    values = forward(policy["critic"], np.concatenate([chunk["obs"], obs[None]]))[-1][:, 0]
                    chunk["values"], chunk["next_value"] = values[:-1], 0.0 if done else float(values[-1])
                    chunk["episodes"] = episodes
                    connection.send(("end" if stopping else "steps", version, chunk))
                    rows, episodes = [], []
    finally:
        env.close()


def sample(logits: np.ndarray, rng) -> int:
    """An action with the probabilities softmax(logits)."""
    logits = logits.astype(np.float64)
    cumulative = np.exp(logits - logits.max()).cumsum()
    return int(np.searchsorted(cumulative, rng.random() * cumulative[-1], side="right"))


def _value(policy: dict, obs: np.ndarray) -> float:
    from noita_rl.agents.mlp import forward

    return float(forward(policy["critic"], obs[None])[-1][0, 0])


def policy_blob(policy, gamma: float) -> bytes:
    from noita_rl.agents.mlp import actor_critic

    actor, critic = actor_critic(policy)
    return pickle.dumps({"actor": actor, "critic": critic, "gamma": gamma})


def fill_buffer(model, games: list[list[dict]]) -> int:
    """Put the games' steps behind each other in model.rollout_buffer, as if one env had
    played them. Returns the number of steps used: a multiple of the batch size."""
    from stable_baselines3.common.buffers import RolloutBuffer

    for chunks in games:
        # Cut the advantage estimate between games: count what follows a game's last step as
        # part of its reward, and start a new "episode" at the next game's first step.
        last = chunks[-1]
        last["rewards"][-1] += model.gamma * last["next_value"]
        chunks[0]["starts"][0] = 1.0
    rows = {name: np.concatenate([chunk[name] for chunks in games for chunk in chunks])
            for name in ("obs", "actions", "rewards", "starts", "values", "log_probs")}
    total = len(rows["rewards"])
    used = total - total % getattr(model, "batch_size", 1)  # a tiny last batch gives a noisy update
    buffer = RolloutBuffer(used, model.observation_space, model.action_space, device=model.device,
                           gamma=model.gamma, gae_lambda=model.gae_lambda, n_envs=1)
    buffer.observations[:] = rows["obs"][:used].reshape(buffer.observations.shape)
    for name, key in (("actions", "actions"), ("rewards", "rewards"), ("episode_starts", "starts"),
                      ("values", "values"), ("log_probs", "log_probs")):
        getattr(buffer, name)[:] = rows[key][:used].reshape(getattr(buffer, name).shape)
    buffer.pos, buffer.full = used, True
    # RolloutBuffer.compute_returns_and_advantage, without NumPy's overhead at every single step.
    values = rows["values"][:used].astype(float)
    cut = used < total
    following = np.append(values[1:], rows["values"][used] if cut else 0.0)
    goes_on = 1.0 - np.append(rows["starts"][1:used], rows["starts"][used] if cut else 1.0)
    deltas = rows["rewards"][:used] + model.gamma * following * goes_on - values
    advantages, advantage = [], 0.0
    for delta, decay in zip(deltas[::-1].tolist(), (model.gamma * model.gae_lambda * goes_on)[::-1].tolist()):
        advantage = delta + decay * advantage
        advantages.append(advantage)
    buffer.advantages[:, 0] = advantages[::-1]
    buffer.returns[:] = buffer.advantages + buffer.values
    model.rollout_buffer = buffer
    return used
