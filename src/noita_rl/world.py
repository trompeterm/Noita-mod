import hashlib
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, Protocol

import gymnasium as gym
import numpy as np

from noita_rl.combat import (
    MOVEMENT_ACTIONS,
    combat_action_space,
    combat_from_buttons,
    idle_combat_action,
)
from noita_rl.episode import CourseProgress, episode_info, step_from_packets
from noita_rl.game.step import StepCommand
from noita_rl.spaces import SENSOR_VECTOR_SIZE
from noita_rl.visits import Visits

if TYPE_CHECKING:
    from collections.abc import Sequence

    from noita_rl.game.headless import HeadlessGame

STATS_FILE = "noita_rl_world.txt"
TRAIN_SEEDS = (1000, 2**31 - 1)
SCORE = "underground_depth"
_MIN_REPEATS = 2
_WORLD_FPS = 60


class WorldPolicy(Protocol):
    def act(self, obs: np.ndarray, *, explore: bool = True) -> np.ndarray: ...


@dataclass(frozen=True)
class WorldSuite:
    seeds: tuple[int, ...]
    seconds: int
    games: int = 2


WORLD_SUITES = {
    "world_v1": WorldSuite(
        seeds=(11, 23, 37, 41, 59, 67, 71, 83, 97, 101, 113, 127, 131, 149, 157, 163),
        seconds=180,
    ),
    "world_smoke": WorldSuite(seeds=(1, 2), seconds=30, games=1),
}


def world_suite(name: str) -> WorldSuite:
    try:
        return WORLD_SUITES[name]
    except KeyError:
        msg = f"Unknown world suite {name!r}. Available: {', '.join(sorted(WORLD_SUITES))}"
        raise ValueError(msg) from None


def world_suite_hash(suite: WorldSuite) -> str:
    text = f"{','.join(map(str, suite.seeds))}|{suite.seconds}|{suite.games}|{SCORE}"
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def parse_stats(text: str) -> dict[str, Any]:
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


class WorldEnv(gym.Env):
    metadata: ClassVar[dict[str, list[str]]] = {"render_modes": []}

    def __init__(
        self,
        game: "HeadlessGame",
        *,
        seeds: "Sequence[int] | None" = (1,),
        seconds: int = 180,
        action_repeat: int = 4,
        seed_rng: "int | Sequence[int]" = 0,
    ) -> None:
        super().__init__()
        if seeds is not None and not seeds:
            msg = "seeds: give at least one world seed, or None for random training seeds"
            raise ValueError(msg)
        if seconds < 1:
            msg = "seconds must be positive"
            raise ValueError(msg)
        self.game = game
        self.seeds = None if seeds is None else [int(s) for s in seeds]
        self.seconds = int(seconds)
        self.action_repeat = action_repeat
        self._rng = np.random.default_rng(seed_rng)
        self._next = 0
        self.world_seed: int | None = None
        self.action_space = combat_action_space()
        self.observation_space = gym.spaces.Box(
            -np.inf, np.inf, shape=(SENSOR_VECTOR_SIZE,), dtype=np.float32
        )
        self._packet = None
        self._visits = Visits()
        self._needs_reset = True
        self._progress = CourseProgress(room=1)

    def _next_seed(self) -> int:
        if self.seeds is None:
            return int(self._rng.integers(*TRAIN_SEEDS))
        seed = self.seeds[self._next % len(self.seeds)]
        self._next += 1
        return seed

    def stats(self) -> dict[str, Any]:
        channel = self.game.channel
        if channel is None:
            return {}
        path = Path(channel.directory) / STATS_FILE
        try:
            return parse_stats(path.read_text(encoding="utf-8"))
        except OSError:
            return {}

    def reset(
        self, *, seed: int | None = None, options: dict[str, Any] | None = None
    ) -> tuple[np.ndarray, dict[str, Any]]:
        gym.Env.reset(self, seed=seed)
        world_seed = (options or {}).get("world_seed")
        world_seed = self._next_seed() if world_seed is None else int(world_seed)
        self.world_seed = world_seed
        self.game.world_frames = self.seconds * _WORLD_FPS
        packet = self.game.reset(world_seed=world_seed)
        self._packet = packet
        self._visits.begin(packet)
        self._needs_reset = False
        info = episode_info(packet, self._progress)
        info["room_name"] = f"world_s{world_seed}"
        info["world_seed"] = world_seed
        return self._visits.observation(packet), info

    def step(self, action: np.ndarray) -> tuple[np.ndarray, float, bool, bool, dict[str, Any]]:
        if self._needs_reset:
            msg = "Call reset() before stepping or after an episode ends/errors."
            raise gym.error.ResetNeeded(msg)
        previous = self._packet
        command = StepCommand.from_combat(action, self.action_repeat)
        try:
            packet = self.game.step(command)
        except TimeoutError as error:
            print(
                f"Noita in {self.game.workdir} stopped answering: {error}; dropping that game",
                flush=True,
            )
            self.game.reconnect()
            self._needs_reset = True
            info = episode_info(previous, self._progress)
            info.update(reason="crash", is_success=False, world={})
            return self._visits.observation(previous), 0.0, False, True, info
        result = step_from_packets(previous, packet, self._progress)
        self._packet = packet
        self._needs_reset = result.needs_reset
        if result.needs_reset:
            result.info["world"] = self.stats()
        result.info["world_seed"] = self.world_seed
        self._visits.add(packet)
        obs = self._visits.observation(packet)
        return obs, result.reward, result.terminated, result.truncated, result.info

    def close(self) -> None:
        self._needs_reset = True
        self.game.close()


class RandomPolicy:
    name = "random"

    def __init__(self, seed: int = 0) -> None:
        self.seed = seed
        self.reset()

    def reset(self, seed: int | None = None) -> None:
        self.rng = np.random.default_rng(self.seed if seed is None else seed)

    def act(self, obs: np.ndarray, *, explore: bool = True) -> np.ndarray:
        del obs, explore
        buttons = MOVEMENT_ACTIONS[int(self.rng.integers(len(MOVEMENT_ACTIONS)))]
        return combat_from_buttons(buttons)


class HoldPolicy:
    def __init__(self, name: str, pattern: list[tuple[tuple[str, ...], int]]) -> None:
        self.name = name
        self.sequence = [
            combat_from_buttons(buttons) if buttons else idle_combat_action()
            for buttons, count in pattern
            for _ in range(count)
        ]
        self.reset()

    def reset(self) -> None:
        self.t = 0

    def act(self, obs: np.ndarray, *, explore: bool = True) -> np.ndarray:
        del obs, explore
        action = self.sequence[self.t % len(self.sequence)]
        self.t += 1
        return action


def world_baselines() -> list[RandomPolicy | HoldPolicy]:
    return [
        HoldPolicy("noop", [((), 1)]),
        RandomPolicy(),
        HoldPolicy("hop_right", [(("right", "jump"), 6), (("right",), 4)]),
        HoldPolicy("hop_left", [(("left", "jump"), 6), (("left",), 4)]),
    ]


def check_seed(stats: dict, world_seed: int) -> None:
    game_seed = stats.get("game_seed", "")
    if isinstance(game_seed, float) and int(game_seed) != int(world_seed):
        msg = f"Asked for world seed {world_seed}, but the game played seed {int(game_seed)}"
        raise RuntimeError(msg)


def play_world(
    env: WorldEnv,
    policy: WorldPolicy,
    world_seed: int,
    *,
    explore: bool,
    max_tries: int = 3,
) -> dict:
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
            return {
                "seed": world_seed,
                "reason": info["reason"],
                "seconds": info["steps"] / 60,
                "depth": stats.get("underground_depth", 0.0),
                "surface_depth": stats.get("max_depth", 0.0),
                "game_seed": stats.get("game_seed", ""),
                "gold": stats.get("gold", 0.0),
                "hp": stats.get("hp", 0.0),
                "deepest_biome": stats.get("deepest_biome", "?"),
                "biomes": sorted(stats.get("biomes", {})),
                "min_x": stats.get("min_x", 0.0),
                "max_x": stats.get("max_x", 0.0),
                "infra_failures": infra,
            }
        infra += 1
    return {"seed": world_seed, "reason": "infra", "infra_failures": infra}


def repeat_spread(scored: list[dict]) -> float | None:
    by_seed: dict[int, list[float]] = {}
    for e in scored:
        by_seed.setdefault(e["seed"], []).append(e["depth"])
    gaps = [abs(d[0] - d[1]) for d in by_seed.values() if len(d) >= _MIN_REPEATS]
    return float(np.mean(gaps)) if gaps else None


def summarize_world(episodes: list[dict]) -> dict:
    scored = [e for e in episodes if e["reason"] != "infra"]
    if not scored:
        return {"score": None, "episodes": episodes}
    depths = [e["depth"] for e in scored]
    return {
        "score": float(np.mean(depths)),
        "median_depth": float(np.median(depths)),
        "underground": sum(e["depth"] > 0 for e in scored) / len(scored),
        "mean_surface_depth": float(np.mean([e.get("surface_depth", 0.0) for e in scored])),
        "repeat_spread": repeat_spread(scored),
        "survived": sum(e["reason"] == "timeout" for e in scored) / len(scored),
        "mean_seconds": float(np.mean([e["seconds"] for e in scored])),
        "mean_gold": float(np.mean([e["gold"] for e in scored])),
        "deepest_biomes": dict(Counter(e["deepest_biome"] for e in scored)),
        "infra_failures": sum(e["infra_failures"] for e in episodes),
        "episodes": episodes,
    }


def format_world(label: str, summary: dict) -> str:
    header = (
        f"  {'seed':>6}  {'depth':>7}  {'surface':>7}  {'time':>6}  "
        f"{'gold':>5}  end       deepest biome"
    )
    lines = [label, header]
    for e in summary["episodes"]:
        if e["reason"] == "infra":
            lines.append(
                f"  {e['seed']:>6}  (the game crashed {e['infra_failures']} times: not scored)"
            )
            continue
        lines.append(
            f"  {e['seed']:>6}  {e['depth']:>7.0f}  {e.get('surface_depth', 0):>7.0f}  "
            f"{e['seconds']:>5.0f}s  {e['gold']:>5.0f}  "
            f"{e['reason']:<9} {e['deepest_biome']}"
        )
    if summary["score"] is None:
        lines.append("  score: - (no episode finished)")
    else:
        spread = summary["repeat_spread"]
        lines.append(
            f"  score (mean underground depth): {summary['score']:.0f} px   median "
            f"{summary['median_depth']:.0f} px   underground {summary['underground']:.0%}   "
            f"survived {summary['survived']:.0%}   mean gold {summary['mean_gold']:.0f}"
            + ("" if spread is None else f"   repeats differ by {spread:.0f} px")
        )
    return "\n".join(lines)
