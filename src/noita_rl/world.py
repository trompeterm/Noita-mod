"""The world benchmark: score any agent on Noita's real game, not on our rooms.

    noita-rl benchmark runs/<run> --suite world_v1          # an agent
    noita-rl benchmark --scripted --suite world_v1          # the baselines (noop, random, ...)

Each episode is a new game of the real world (vanilla terrain, enemies and starting
loadout) from the normal start, with a frozen world seed, played until the player dies or
the time is up (mod/files/agent/world.lua). The headline score is the mean underground
depth: how far below the spawn point the player got, in world pixels, counting only
places outside the surface biome around the start (0 for a game that never left it).
Walking down the mountain outside is not progress; the Mines and everything after are.
Raw depth (surface included), survival time and gold are reported alongside, but they
don't score: standing still survives and keeps its gold (the noop baseline shows how much).

The agent sees the same observation and actions as in rooms, so any checkpoint can play.
What differs: there is no goal (objective "survive", no goal marker), x and y are relative
to the spawn point (clamped at about +-3276 px), and enemies and gold are the nearest ones
within 256 px. Every episode starts a new game (one game is one episode), which costs a
launch: games run in parallel with --jobs.

A suite is a list of seeds and a time limit, versioned like the room suites: changing
either makes a new suite (world_v2), never an edit, so scores stay comparable.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import gymnasium as gym
import numpy as np

from noita_rl.channel import NO_COMMAND, FileChannel, button_mask
from noita_rl.env import MOVEMENT_ACTIONS, HeadlessNoitaEnv
from noita_rl.telemetry.agent_packet import SENSOR_VECTOR_SIZE, sensor_vector

STATS_FILE = "noita_rl_world.txt"  # NoitaWorld.STATS_FILE
TRAIN_SEEDS = (1000, 2**31 - 1)  # random training worlds; benchmark seeds stay below 1000


@dataclass(frozen=True)
class WorldSuite:
    seeds: tuple[int, ...]
    seconds: int  # game time per episode
    games: int = 2  # per seed: games aren't deterministic, and two show how far apart they land


WORLD_SUITES = {
    "world_v1": WorldSuite(seeds=(11, 23, 37, 41, 59, 67, 71, 83, 97, 101, 113, 127, 131, 149, 157, 163),
                           seconds=180),
    # Not a benchmark: a quick check that world mode runs on a machine (two short games).
    "world_smoke": WorldSuite(seeds=(1, 2), seconds=30, games=1),
}


def world_suite(name: str) -> WorldSuite:
    try:
        return WORLD_SUITES[name]
    except KeyError:
        raise ValueError(f"Unknown world suite {name!r}. Available: {', '.join(sorted(WORLD_SUITES))}") from None


SCORE = "underground_depth"  # what the headline measures; part of a suite's fingerprint


def world_suite_hash(suite: WorldSuite) -> str:
    """Fingerprint of a world suite and its score (pinned in tests/test_world.py)."""
    text = f"{','.join(map(str, suite.seeds))}|{suite.seconds}|{suite.games}|{SCORE}"
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def parse_stats(text: str) -> dict[str, Any]:
    """The mod's stats file (NoitaWorld.write_stats): key=value lines; numbers become floats,
    `biomes` becomes {biome: first frame seen}."""
    stats: dict[str, Any] = {}
    for line in text.splitlines():
        key, sep, value = line.partition("=")
        if not sep:
            continue
        if key == "biomes":
            visited = {}
            for item in filter(None, value.split(",")):
                name, _, frame = item.rpartition("@")
                visited[name] = int(frame) if frame.isdigit() else 0
            stats[key] = visited
            continue
        try:
            stats[key] = float(value)
        except ValueError:
            stats[key] = value
    return stats


def attack_mask(packet) -> int:
    """Buttons that fire the wand toward the nearest sensed enemy: one of the 8 arrow-key aims
    (y down), or straight ahead (the way the player last moved) when none is sensed. The agent
    picks when to attack; aiming is left to this rule, so one action covers it."""
    buttons = ["fire"]
    if packet.enemies:
        dx, dy = packet.enemies[0].dx, packet.enemies[0].dy
        if abs(dx) >= 0.4 * abs(dy):
            buttons.append("aim_right" if dx > 0 else "aim_left")
        if abs(dy) >= 0.4 * abs(dx):
            buttons.append("aim_down" if dy > 0 else "aim_up")
    return button_mask(buttons)


class WorldNoitaEnv(HeadlessNoitaEnv):
    """Headless Noita in the real world (mode "world"): one game per episode.

    reset(options={"world_seed": N}) starts a new game with world seed N; without it, the
    next of `seeds` in turn, or with seeds=None a random seed from TRAIN_SEEDS (never a
    benchmark seed). The episode ends when the player dies (terminated) or after `seconds`
    of game time (truncated); info["world"] then holds the mod's stats (depth, biomes, ...).
    A crashed game ends the episode with reason "crash", like rooms.

    The reward (world.lua, W.reward) pays `reward_depth` per px of new underground depth and
    `reward_explore` per px of new ground covered sideways (west of the spawn: times
    `reward_west`; 0 = east only, where the Mines entrance is), and costs `reward_death` for dying.

    prelaunch: start the next game as soon as this one starts, so it loads while this one
    plays and a reset takes no time (in a VecEnv, one env's minute-long launch stalls all of
    them). It runs two games per env; the waiting one sits paused at its first frame. The
    game is started from this thread: games die with the thread that started them
    (instance.py), so a helper thread would take its game with it.
    """

    def __init__(self, *, game_dir: str | Path, workdir: str | Path, seeds: Sequence[int] | None = (1,),
                 seconds: int = 180, action_repeat: int = 4,
                 action_buttons: Sequence[Sequence[str]] = MOVEMENT_ACTIONS, render_threads: int = 2,
                 overlay: bool = False, gpu: str = "", step_timeout_s: float = 60.0,
                 launch_timeout_s: float = 240.0, max_restarts: int = 20, instance=None,
                 make_instance=None, prelaunch: bool = False, seed_rng: int | Sequence[int] = 0,
                 reward_depth: float = 0.01, reward_explore: float = 0.001, reward_death: float = 5.0,
                 reward_west: float = 1.0, attack: bool = False, history: int = 1, reward_cell: float = 0.0, dig: bool = False, progress: bool = False, drill: bool = False,
                 down: bool = False) -> None:
        if seeds is not None and not seeds:
            raise ValueError("seeds: give at least one world seed, or None for random training seeds")
        if seconds < 1:
            raise ValueError("seconds must be positive")
        if make_instance is None:
            if instance is not None:
                slots = [instance]
                make_instance = lambda slot: slots[slot]  # noqa: E731
            else:
                from noita_rl.platform.linux.instance import NoitaInstance

                def make_instance(slot: int):
                    # With prelaunch, each of the two games gets its own folder (and display).
                    folder = Path(workdir) / f"slot{slot}" if prelaunch else Path(workdir)
                    return NoitaInstance(Path(game_dir), folder, ["flat"], render_threads=render_threads,
                                         overlay=overlay, gpu=gpu)
        self._slots = [make_instance(0), make_instance(1) if prelaunch else None]
        # attack: one more action, "fire the wand at the nearest enemy" (see _attack_mask).
        # down: one more action, hold "down" (S: dive and swim down in liquids)
        if down:
            action_buttons = (*action_buttons, ("down",))
        self._attack = len(action_buttons) if attack else None
        if attack:
            action_buttons = (*action_buttons, ("fire",))
        # dig: one more action, throw a bomb down and ahead (agent.lua A.throw_bomb); it does
        # nothing until the player has been underground, or an agent bombs holes beside the
        # spawn (surface, scores nothing) and never finds the way into the Mines
        self._dig = len(action_buttons) if dig else None
        if dig:
            action_buttons = (*action_buttons, ("dig",))
        super().__init__(game_dir=game_dir, workdir=workdir, action_repeat=action_repeat,
                         action_buttons=action_buttons, step_timeout_s=step_timeout_s,
                         launch_timeout_s=launch_timeout_s, max_restarts=max_restarts,
                         instance=self._slots[0])
        # history > 1: the observation is the last `history` sensor vectors (oldest first) and
        # the last action (one-hot), a short memory for a feed-forward policy.
        self.history = int(history)
        if self.history < 1:
            raise ValueError("history must be at least 1")
        self._frames: list[np.ndarray] = []
        self._last_action = np.zeros(self.action_space.n, dtype=np.float32)
        # progress: PROGRESS_SIZE more values (see _progress): how long since the player last
        # got deeper and where that deepest point is, so a policy stuck in a dead-end pocket
        # can tell it is stuck and head back out.
        self.progress = bool(progress)
        self._best = (0.0, 0.0)  # x, y of the deepest point this episode
        self._since_best = 0
        if self.history > 1 or self.progress:
            size = SENSOR_VECTOR_SIZE * self.history + (self.action_space.n if self.history > 1 else 0)
            size += self.PROGRESS_SIZE if self.progress else 0
            self.observation_space = gym.spaces.Box(-np.inf, np.inf, shape=(size,), dtype=np.float32)
        self.seeds = None if seeds is None else [int(s) for s in seeds]
        self.seconds = int(seconds)
        # drill: the dig action shoots Luminous Drill (digs, can't hurt the player; agent.lua
        # A.shoot_drill) instead of throwing one of three bombs
        self.drill = bool(drill)
        self.rewards = {"depth": float(reward_depth), "explore": float(reward_explore), "death": float(reward_death),
                        "west": float(reward_west)}
        # reward_cell: paid in Python (not world.lua) for each CELL x CELL px cell of the world
        # entered for the first time this episode, in any direction, once the player has been
        # underground: a novelty bonus to find the way around a dead end, which the
        # sideways-extent bonus doesn't pay for.
        self.reward_cell = float(reward_cell)
        self._cells: set[tuple[int, int]] = set()
        self._underground = False
        self.prelaunch = prelaunch
        self._rng = np.random.default_rng(seed_rng)
        self._next = 0
        self._spare = None  # (thread, result dict) of the game starting in the background
        self.world_seed: int | None = None
        self.room_names = []

    def _settings(self, seed: int) -> dict[str, Any]:
        settings = {"noita_rl.mode": "world", "noita_rl.world_seed": float(seed),
                    "noita_rl.world_frames": float(self.seconds * 60)}
        settings.update({f"noita_rl.world_reward_{k}": v for k, v in self.rewards.items()})
        settings["noita_rl.dig"] = "drill" if self.drill else "bomb"
        return settings

    def _next_seed(self) -> int:
        if self.seeds is None:
            return int(self._rng.integers(*TRAIN_SEEDS))
        seed = self.seeds[self._next % len(self.seeds)]
        self._next += 1
        return seed

    def _launch(self, instance, seed: int) -> FileChannel:
        """Start a game of world `seed` on `instance` and attach to it, retrying a failed start."""
        instance.settings.update(self._settings(seed))
        for _ in range(3):
            instance.start()  # closes any game it was running
            channel = FileChannel(instance.channel_dir)
            try:
                channel.sync(self.launch_timeout_s, alive=instance.running)
                return channel
            except TimeoutError as error:
                print(f"Noita in {instance.workdir} did not start: {error}", flush=True)
        raise RuntimeError(f"Noita in {instance.workdir} did not start 3 times")

    def _start_spare(self) -> None:
        """Start the next game now (it loads while this one plays); attach to it at reset."""
        instance = self._slots[1] if self._slots[0] is self.instance else self._slots[0]
        seed = self._next_seed()
        instance.settings.update(self._settings(seed))
        instance.start()
        self._spare = (instance, seed, time.monotonic())

    def _take_spare(self) -> tuple[Any, FileChannel, int] | None:
        """The prelaunched game, once it is ready; None if it failed to start."""
        instance, seed, started = self._spare
        self._spare = None
        channel = FileChannel(instance.channel_dir)
        try:
            left = max(5.0, self.launch_timeout_s - (time.monotonic() - started))
            channel.sync(left, alive=instance.running)
        except TimeoutError as error:
            print(f"The next game in {instance.workdir} did not start ({error}); starting one now", flush=True)
            instance.close()
            return None
        return instance, channel, seed

    def stats(self) -> dict[str, Any]:
        try:
            return parse_stats((Path(self.instance.channel_dir) / STATS_FILE).read_text(encoding="utf-8"))
        except OSError:
            return {}

    def _info(self, packet, elapsed_frames: int = 0) -> dict[str, Any]:
        info = super()._info(packet, elapsed_frames)
        info["room_name"] = f"world_s{self.world_seed}"
        info["world_seed"] = self.world_seed
        return info

    def reset(self, *, seed: int | None = None, options: dict[str, Any] | None = None):
        gym.Env.reset(self, seed=seed)
        world_seed = (options or {}).get("world_seed")
        self._needs_reset = True
        channel = None
        if world_seed is None and self._spare is not None:
            spare = self._take_spare()
            if spare is not None:
                self.instance.close()
                self.instance, channel, world_seed = spare
        if channel is None:
            world_seed = self._next_seed() if world_seed is None else int(world_seed)
            channel = self._launch(self.instance, world_seed)
        self.channel, self.world_seed = channel, int(world_seed)
        packet = self.channel.read(self.channel.seq, self.step_timeout_s, alive=self._alive)[1]
        self._packet, self._needs_reset = packet, False
        self._cells, self._underground = {self._cell(packet)}, False
        if self.prelaunch:
            self._start_spare()
        return self._observe(sensor_vector(packet), None), self._info(packet)

    CELL = 32  # px, for reward_cell

    def _been_underground(self) -> bool:
        """Has the player been underground this episode (read from the stats file until so)?"""
        if not self._underground and self.stats().get("underground_depth", 0) > 0:
            self._underground = True
        return self._underground

    def _cell(self, packet) -> tuple[int, int]:
        return int(packet.x // self.CELL), int(packet.y // self.CELL)

    PROGRESS_SIZE = 4
    STALL_STEPS = 450  # steps (30 s at action_repeat 4) for the stall value to reach 1
    PROGRESS_PX = 8    # px deeper than the best so far that count as progress

    def _progress(self, obs: np.ndarray, new: bool) -> np.ndarray:
        """Stall (0 just got deeper .. 1 after STALL_STEPS without), the offset to the deepest
        point this episode (x, y; same scale as obs[0:2]) and that point's depth."""
        x, y = float(obs[0]) * 256, float(obs[1]) * 160
        if new or y > self._best[1] + self.PROGRESS_PX:
            self._best, self._since_best = (x, y), 0
        else:
            self._since_best += 1
        bx, by = self._best
        return np.asarray([min(self._since_best / self.STALL_STEPS, 1.0), (x - bx) / 256, (y - by) / 160,
                           by / 1000], dtype=np.float32)

    def _observe(self, obs: np.ndarray, action: int | None) -> np.ndarray:
        """The policy's observation: obs alone, or with history > 1 the stack (see __init__),
        followed by the progress values when progress is on."""
        if self.progress:
            extra = self._progress(obs, action is None)
            return np.concatenate([self._stack(obs, action), extra])
        return self._stack(obs, action)

    def _stack(self, obs: np.ndarray, action: int | None) -> np.ndarray:
        if self.history == 1:
            return obs
        if action is None:  # a new episode
            self._frames = [obs] * self.history
            self._last_action[:] = 0
        else:
            self._frames = [*self._frames[1:], obs]
            self._last_action[:] = 0
            self._last_action[action] = 1
        return np.concatenate([*self._frames, self._last_action])

    def step(self, action: int):
        if self._needs_reset:
            raise gym.error.ResetNeeded("Call reset() before stepping or after an episode ends/errors.")
        if not self.action_space.contains(action):
            raise ValueError(f"Action {action!r} is outside {self.action_space}")
        previous = self._packet
        if int(action) == self._attack:
            mask = attack_mask(previous)
        elif int(action) == self._dig and not self._been_underground():
            mask = 0
        else:
            mask = self._masks[int(action)]
        try:
            packet = self._act(mask, NO_COMMAND, self.settings.action_repeat)
        except TimeoutError as error:
            # A frozen or crashed game: end the episode as cut short and drop the game. Unlike
            # rooms, there is nothing to restart: the next reset starts (or takes) a new world.
            print(f"Noita in {self.instance.workdir} stopped answering: {error}; dropping that game", flush=True)
            self.instance.close()
            self.channel = None
            obs, reward, terminated, truncated, info = self._cut_short(previous, "crash")
            info["world"] = {}
            return self._observe(obs, int(action)), reward, terminated, truncated, info
        obs, reward, terminated, truncated, info = self._transition(previous, packet)
        cell = self._cell(packet)
        if self.reward_cell and cell not in self._cells:
            # Only once underground: on the surface (the mountain, the lake) new cells are
            # plentiful and lead nowhere, and an agent paid for them never goes down.
            self._cells.add(cell)
            if self._been_underground():
                reward += self.reward_cell
        if terminated or truncated:
            info["world"] = self.stats()
        return self._observe(obs, int(action)), reward, terminated, truncated, info

    def close(self) -> None:
        if self._spare is not None:
            self._spare[0].close()
            self._spare = None
        super().close()


class RandomPolicy:
    """Uniformly random actions (a baseline), seeded per world so every world gets its own
    sequence and a replayed game gets the same one."""

    name = "random"

    def __init__(self, seed: int = 0) -> None:
        self.seed = seed
        self.reset()

    def reset(self, seed: int | None = None) -> None:
        self.rng = np.random.default_rng(self.seed if seed is None else seed)

    def act(self, obs, explore: bool = False) -> int:
        return int(self.rng.integers(len(MOVEMENT_ACTIONS)))


class DescendPolicy:
    """A hand-written player that heads down, reading only the agent's observation (so a
    network can learn to copy it). Rules, first match wins:

    1. In the air: no keys, so it drops straight down a shaft instead of drifting past it
       (Noita has no fall damage).
    2. On the ground, open below the next step (the 45-degree ray down and ahead is long):
       walk off the edge.
    3. A wall ahead: hop over it (the hop_right rhythm: 6 steps jump+side, 4 steps side).
       "Wall ahead" is the ray straight ahead hitting close, or walking without moving
       (|vx| tiny for `blocked_steps` steps in a row): a low step the ray passes over.
    4. Otherwise walk in the current direction. It starts right, toward the Mines.
    5. No new depth and no new ground in its direction for `patience` steps: turn around.

    Ray k points k * 22.5 degrees clockwise from +x, y down: 0 right, 2 down-right, 4 down,
    6 down-left, 8 left (mod/files/agent/agent.lua, A.ray_direction).
    """

    name = "descend"
    OPEN_BELOW = 40.0  # px: the down-ahead ray reaches this far -> an opening to drop into
    WALL = 16.0        # px: the ray straight ahead hits this close -> hop
    STILL = 5.0        # px/s: slower than this while walking counts as blocked
    HOP = [("jump",), ("jump",), ("jump",), ("jump",), ("jump",), ("jump",), (), (), (), ()]

    def __init__(self, patience: int = 60, blocked_steps: int = 3) -> None:
        self.patience = patience  # 60 steps of 4 frames = 4 s of game time
        self.blocked_steps = blocked_steps
        self.reset()

    def reset(self) -> None:
        self.direction = 1   # +1 right, -1 left
        self.hop_step = -1   # position in the hop rhythm, -1 when not hopping
        self.best_depth = self.best_reach = None
        self.idle_steps = 0
        self.still_steps = 0  # walking steps in a row without moving

    def act(self, obs, explore: bool = False) -> int:
        from noita_rl.env import MOVEMENT_ACTIONS
        from noita_rl.telemetry.agent_packet import RAY_RANGE, RAYS, SENSOR_VECTOR_SIZE

        rays = np.asarray(obs[SENSOR_VECTOR_SIZE - 2 * RAYS:SENSOR_VECTOR_SIZE - RAYS]) * RAY_RANGE
        x, y, on_ground = float(obs[0]) * 256, float(obs[1]) * 160, obs[5] > 0.5
        self._track_progress(x, y)
        side = "right" if self.direction > 0 else "left"
        ahead, down_ahead = (rays[0], rays[2]) if self.direction > 0 else (rays[8], rays[6])

        if self.hop_step >= 0:  # finish a hop once started
            extra = self.HOP[self.hop_step]
            self.hop_step = self.hop_step + 1 if self.hop_step + 1 < len(self.HOP) else -1
            return MOVEMENT_ACTIONS.index((side, *extra))
        if not on_ground:
            self.still_steps = 0
            return MOVEMENT_ACTIONS.index(())
        self.still_steps = self.still_steps + 1 if abs(float(obs[2]) * 200) < self.STILL else 0
        if down_ahead >= self.OPEN_BELOW and self.still_steps < self.blocked_steps:
            return MOVEMENT_ACTIONS.index((side,))
        if ahead <= self.WALL or self.still_steps >= self.blocked_steps:
            self.hop_step, self.still_steps = 1, 0
            return MOVEMENT_ACTIONS.index((side, *self.HOP[0]))
        return MOVEMENT_ACTIONS.index((side,))

    def _track_progress(self, x: float, y: float) -> None:
        reach = x * self.direction  # how far it got in the direction it is heading
        improved = self.best_depth is None or y > self.best_depth + 1 or reach > self.best_reach + 1
        if improved:
            self.best_depth = y if self.best_depth is None else max(self.best_depth, y)
            self.best_reach = reach if self.best_reach is None else max(self.best_reach, reach)
            self.idle_steps = 0
            return
        self.idle_steps += 1
        if self.idle_steps >= self.patience:  # stuck: try the other way
            self.direction = -self.direction
            self.best_reach, self.idle_steps, self.hop_step = x * self.direction, 0, -1


def world_baselines() -> list:
    """Policies that show what the score means without any learning."""
    from noita_rl.benchmark import ScriptedPolicy

    return [
        ScriptedPolicy("noop", [((), 1)]),
        RandomPolicy(),
        ScriptedPolicy("hop_right", [(("right", "jump"), 6), (("right",), 4)]),
        ScriptedPolicy("hop_left", [(("left", "jump"), 6), (("left",), 4)]),
        DescendPolicy(),
    ]


def play_world(env, policy, world_seed: int, explore: bool, max_tries: int = 3) -> dict:
    """One scored episode in the world with `world_seed`; a crashed one is replayed."""
    infra = 0
    for _ in range(max_tries):
        if isinstance(policy, RandomPolicy):
            policy.reset(world_seed)
        elif hasattr(policy, "reset"):
            policy.reset()
        obs, _ = env.reset(options={"world_seed": world_seed})
        while True:
            obs, _, terminated, truncated, info = env.step(policy.act(obs, explore=explore))
            if terminated or truncated:
                break
        if info["reason"] not in ("crash", "desync"):
            stats = info.get("world", {})
            check_seed(stats, world_seed)
            return {"seed": world_seed, "reason": info["reason"], "seconds": info["steps"] / 60,
                    "depth": stats.get("underground_depth", 0.0), "surface_depth": stats.get("max_depth", 0.0),
                    "game_seed": stats.get("game_seed", ""), "gold": stats.get("gold", 0.0),
                    "hp": stats.get("hp", 0.0), "deepest_biome": stats.get("deepest_biome", "?"),
                    "biomes": sorted(stats.get("biomes", {})), "min_x": stats.get("min_x", 0.0),
                    "max_x": stats.get("max_x", 0.0), "last_damage": str(stats.get("last_damage", "")),
                    "kills": stats.get("enemies_killed", ""), "infra_failures": infra}
        infra += 1
    return {"seed": world_seed, "reason": "infra", "infra_failures": infra}


def check_seed(stats: dict, world_seed: int) -> None:
    """The game must have played the world asked for: init.lua falls back to seed 1 if it
    can't read the setting, which would quietly score every seed on the same world."""
    game_seed = stats.get("game_seed", "")
    if isinstance(game_seed, float) and int(game_seed) != int(world_seed):
        raise RuntimeError(f"Asked for world seed {world_seed}, but the game played seed {int(game_seed)}")


def repeat_spread(scored: list[dict]) -> float | None:
    """Mean absolute difference in depth between two games of the same seed (games aren't
    deterministic): how far apart two runs of the same policy can land."""
    by_seed: dict[int, list[float]] = {}
    for e in scored:
        by_seed.setdefault(e["seed"], []).append(e["depth"])
    gaps = [abs(d[0] - d[1]) for d in by_seed.values() if len(d) >= 2]
    return float(np.mean(gaps)) if gaps else None


def score_interval(scored: list[dict], level: float = 0.95, resamples: int = 10_000) -> tuple[float, float]:
    """Bootstrap confidence interval of the score (mean depth). Whole seeds are resampled, so
    the games of one world stay together: worlds differ far more than repeats of one world,
    and the interval has to cover a different draw of worlds, not only replaying these."""
    by_seed: dict[int, list[float]] = {}
    for e in scored:
        by_seed.setdefault(e["seed"], []).append(e["depth"])
    sums = np.array([sum(d) for d in by_seed.values()])
    counts = np.array([len(d) for d in by_seed.values()])
    picks = np.random.default_rng(0).integers(0, len(sums), size=(resamples, len(sums)))
    means = sums[picks].sum(axis=1) / counts[picks].sum(axis=1)
    tail = (1 - level) / 2
    return float(np.quantile(means, tail)), float(np.quantile(means, 1 - tail))


def _seed_means(episodes: list[dict]) -> dict[int, float]:
    by_seed: dict[int, list[float]] = {}
    for e in episodes:
        if e["reason"] != "infra":
            by_seed.setdefault(e["seed"], []).append(e["depth"])
    return {seed: float(np.mean(d)) for seed, d in by_seed.items()}


def paired_difference(a: list[dict], b: list[dict], level: float = 0.95, resamples: int = 10_000) -> dict:
    """How much deeper policy a gets than b on the same worlds: the mean over seeds of (a's
    mean depth - b's), a bootstrap interval over seeds, and on how many seeds a is ahead.
    Pairing by world removes most of the world-to-world variation, so this separates two
    policies with far fewer games than comparing their two intervals."""
    ma, mb = _seed_means(a), _seed_means(b)
    seeds = sorted(set(ma) & set(mb))
    if not seeds:
        raise ValueError("The two results share no scored world seed")
    diff = np.array([ma[s] - mb[s] for s in seeds])
    means = diff[np.random.default_rng(0).integers(0, len(diff), size=(resamples, len(diff)))].mean(axis=1)
    tail = (1 - level) / 2
    return {"difference": float(diff.mean()), "ci": (float(np.quantile(means, tail)), float(np.quantile(means, 1 - tail))),
            "ahead": int((diff > 0).sum()), "behind": int((diff < 0).sum()), "seeds": len(seeds)}


def load_world_result(spec: str) -> tuple[str, list[dict]]:
    """'path.json' or 'path.json:policy' (a benchmark results file; default: its headline
    policy, else its only one) -> (label, episodes)."""
    path, colon, policy = spec.partition(".json:")
    if colon:
        path += ".json"
    results = json.loads(Path(path).read_text(encoding="utf-8"))
    policies = results["policies"]
    policy = policy or results.get("score_actions") or next(iter(policies))
    if policy not in policies:
        raise SystemExit(f"{path} has no policy {policy!r} (it has {', '.join(policies)})")
    return f"{path}:{policy}", policies[policy]["episodes"]


def compare_world(args) -> int:
    """`noita-rl world-compare BASE OTHER...`: each OTHER against BASE, paired by world."""
    base_label, base = load_world_result(args.base)
    for spec in args.others:
        label, episodes = load_world_result(spec)
        d = paired_difference(episodes, base)
        print(f"{label}\n  vs {base_label}: {d['difference']:+.0f} px (95% CI {d['ci'][0]:+.0f} to "
              f"{d['ci'][1]:+.0f}), deeper on {d['ahead']} of {d['seeds']} worlds, shallower on {d['behind']}")
    return 0


def summarize_world(episodes: list[dict]) -> dict:
    scored = [e for e in episodes if e["reason"] != "infra"]
    if not scored:
        return {"score": None, "episodes": episodes}
    depths = [e["depth"] for e in scored]
    return {
        "score": float(np.mean(depths)),  # mean underground depth, world px: the headline
        "score_ci95": score_interval(scored),
        "median_depth": float(np.median(depths)),
        "underground": sum(e["depth"] > 0 for e in scored) / len(scored),
        "mean_surface_depth": float(np.mean([e.get("surface_depth", 0.0) for e in scored])),
        "repeat_spread": repeat_spread(scored),
        "survived": sum(e["reason"] == "timeout" for e in scored) / len(scored),
        "mean_seconds": float(np.mean([e["seconds"] for e in scored])),
        "mean_gold": float(np.mean([e["gold"] for e in scored])),
        "mean_kills": float(np.mean([e.get("kills") or 0 for e in scored])),  # "" in older results
        "deepest_biomes": dict(Counter(e["deepest_biome"] for e in scored)),
        # what hurt the player last before each death (older results have no last_damage)
        "death_causes": dict(Counter(e.get("last_damage") or "?" for e in scored if e["reason"] == "died")),
        "infra_failures": sum(e["infra_failures"] for e in episodes),
        "episodes": episodes,
    }


def format_world(label: str, summary: dict) -> str:
    lines = [label, f"  {'seed':>6}  {'depth':>7}  {'surface':>7}  {'time':>6}  {'gold':>5}  end       deepest biome"]
    for e in summary["episodes"]:
        if e["reason"] == "infra":
            lines.append(f"  {e['seed']:>6}  (the game crashed {e['infra_failures']} times: not scored)")
            continue
        lines.append(f"  {e['seed']:>6}  {e['depth']:>7.0f}  {e.get('surface_depth', 0):>7.0f}  "
                     f"{e['seconds']:>5.0f}s  {e['gold']:>5.0f}  "
                     f"{e['reason']:<9} {e['deepest_biome']}")
    if summary["score"] is None:
        lines.append("  score: - (no episode finished)")
    else:
        spread = summary["repeat_spread"]
        ci = summary.get("score_ci95")  # older results have none
        lines.append(f"  score (mean underground depth): {summary['score']:.0f} px"
                     + ("" if ci is None else f" (95% CI {ci[0]:.0f}-{ci[1]:.0f})") + "   median "
                     f"{summary['median_depth']:.0f} px   underground {summary['underground']:.0%}   "
                     f"survived {summary['survived']:.0%}   mean gold {summary['mean_gold']:.0f}   "
                     f"kills {summary.get('mean_kills', 0):.1f}"
                     + ("" if spread is None else f"   repeats differ by {spread:.0f} px"))
        causes = sorted(summary.get("death_causes", {}).items(), key=lambda kv: -kv[1])
        if causes:
            lines.append("  deaths, by what hurt the player last: "
                         + ", ".join(f"{cause} {n}" for cause, n in causes))
    return "\n".join(lines)


def _worker(job: tuple) -> tuple[str, dict]:
    """One episode in its own game (a process per job, so episodes run in parallel)."""
    label, policy_spec, explore, world_seed, index, env_params, checkpoint = job
    from noita_rl.envs import gpu_device

    env_params = {**env_params, "gpu": gpu_device(env_params["gpu"], index)}  # "auto": spread over GPUs
    # One directory per worker process: its Wine prefix and game copy are reused between games.
    env = WorldNoitaEnv(**{**env_params, "workdir": Path(env_params["workdir"]) / f"world{os.getpid()}"})
    try:
        if checkpoint is not None:
            import warnings

            from noita_rl.agents import load_agent

            # Loading a PPO run's settings with one env warns about its batch size, once per game.
            warnings.filterwarnings("ignore", message="You have specified a mini-batch size")

            policy = load_agent(Path(checkpoint), env.observation_space, env.action_space)
        else:
            policy = next(p for p in world_baselines() if p.name == policy_spec)
        return label, play_world(env, policy, world_seed, explore)
    finally:
        env.close()


AGENT_ENV_KEYS = ("attack", "history", "dig", "down", "progress", "drill")  # env_params a checkpoint needs to play


def run_world(args, results: dict, policies: list[tuple[str, str, bool]], checkpoint: Path | None,
              action_repeat: int, agent_env: dict | None = None) -> None:
    """Play every policy on every seed of the suite; fill results["policies"].
    agent_env: the trained agent's env settings that change its observation or actions
    (AGENT_ENV_KEYS), so it plays with what it was trained on."""
    import multiprocessing as mp

    suite = world_suite(args.suite)
    game_dir = args.game_dir or os.environ.get("NOITA_GAME_DIR", "")
    workdir = args.workdir or os.environ.get("NOITA_WORKDIR", "")
    if not game_dir or not workdir:
        raise SystemExit("The world benchmark needs --game-dir/--workdir (or NOITA_GAME_DIR/NOITA_WORKDIR)")
    env_params = {"game_dir": game_dir, "workdir": workdir, "seconds": suite.seconds,
                  "action_repeat": action_repeat, "gpu": os.environ.get("NOITA_GPU", ""),
                  **(agent_env or {})}
    results.update(suite_hash=world_suite_hash(suite), seeds=list(suite.seeds), seconds=suite.seconds,
                   episodes_per_seed=args.episodes)
    episodes = [(label, spec, explore, seed) for label, spec, explore in policies
                for seed in suite.seeds for _ in range(args.episodes)]
    jobs = [(*episode, i, env_params, str(checkpoint) if checkpoint else None) for i, episode in enumerate(episodes)]
    with mp.get_context("spawn").Pool(max(1, min(args.jobs, len(jobs)))) as pool:
        played = pool.map(_worker, jobs, chunksize=1)
    for label, _, _ in policies:
        summary = summarize_world([episode for name, episode in played if name == label])
        results["policies"][label] = summary
        print(format_world(f"{label} on {args.suite} ({suite.seconds} s per game)", summary), flush=True)
