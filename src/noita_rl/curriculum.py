"""The curriculum slot: which room each training episode plays.

Two halves, because envs run in their own processes (SubprocVecEnv):

* A **rule** (Curriculum) lives in the training process. It sees every finished episode
  (`observe`) and owns the sampling parameters (`params`): track, mean difficulty, spread,
  and a version number that goes up whenever they change. Rules differ only in how they
  update the parameters; `fixed` never does, which makes it the baseline.
* A **sampler** (CurriculumEnv) wraps each env. Every reset (including SB3's automatic
  ones) it draws a task (track, difficulty, seed) from the current parameters, generates
  the room (noita_rl.generator.make_room) and loads it into the running game. Every step's
  info carries the task, so the episode log knows what was played. The trainer pushes new
  parameters with `set_curriculum`.

Difficulty is drawn uniformly from [mean - spread, mean + spread], clipped to [0, 1]:
spread 0 is one fixed difficulty, mean 0.5 spread 0.5 is uniform over all of them. Each
env's random generator is seeded from (experiment seed, env index), so runs repeat their
task sequence.

Config (TOML):

    [curriculum]
    rule = "fixed"
    track = "movement"
    difficulty = 0.3
    spread = 0.0
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, ClassVar

import gymnasium as gym
import numpy as np

from noita_rl.generator import MAX_SEED, TRACKS, make_room

INFRA_REASONS = ("crash", "desync")  # the game failed, not the agent: not evidence for a rule
TASK_KEYS = ("track", "difficulty", "task_seed", "curriculum_version")


@dataclass(frozen=True)
class Task:
    track: str
    difficulty: float
    seed: int
    version: int = 0  # of the parameters it was drawn under (they may change mid-episode)


def sample_task(params: dict[str, Any], rng: np.random.Generator) -> Task:
    mean, spread = float(params["difficulty"]), float(params.get("spread", 0.0))
    difficulty = float(np.clip(rng.uniform(mean - spread, mean + spread) if spread > 0 else mean, 0.0, 1.0))
    return Task(params["track"], round(difficulty, 4), int(rng.integers(0, MAX_SEED + 1)),
                int(params.get("version", 0)))


_RULES: dict[str, type[Curriculum]] = {}


def register_rule(name: str):
    def decorator(cls):
        cls.name = name
        _RULES[name] = cls
        return cls

    return decorator


class Curriculum:
    """A rule: owns the sampling parameters and may change them as episodes finish."""

    name: ClassVar[str] = ""
    #: Every setting this rule takes, with defaults (config keys besides "rule").
    defaults: ClassVar[dict[str, Any]] = {"track": "movement", "difficulty": 0.0, "spread": 0.0}

    def __init__(self, **settings: Any) -> None:
        unknown = sorted(set(settings) - set(self.defaults))
        if unknown:
            raise ValueError(f"Unknown {self.name} curriculum setting(s) {unknown}. "
                             f"Valid: {', '.join(sorted(self.defaults))}")
        self.settings = {**self.defaults, **settings}
        if self.settings["track"] not in TRACKS:
            raise ValueError(f"Unknown track {self.settings['track']!r}. Available: {', '.join(sorted(TRACKS))}")
        if not 0.0 <= float(self.settings["difficulty"]) <= 1.0 or float(self.settings["spread"]) < 0:
            raise ValueError("curriculum difficulty must be in [0, 1] and spread >= 0")
        self.version = 0

    def params(self) -> dict[str, Any]:
        """What the samplers draw from now."""
        return {"track": self.settings["track"], "difficulty": float(self.settings["difficulty"]),
                "spread": float(self.settings["spread"]), "version": self.version}

    def observe(self, info: dict[str, Any]) -> bool:
        """A finished episode (its last info, task included). Return True if params changed."""
        return False

    def config(self) -> dict[str, Any]:
        return {"rule": self.name, **self.settings}


@register_rule("fixed")
class FixedCurriculum(Curriculum):
    """The baseline: always the same distribution (one difficulty, or a fixed range)."""


def available_rules() -> list[str]:
    return sorted(_RULES)


def make_curriculum(config: dict[str, Any] | None) -> Curriculum | None:
    """A rule from a [curriculum] table; None for an empty table (train on the course)."""
    if not config:
        return None
    settings = dict(config)
    rule = settings.pop("rule", "fixed")
    if rule not in _RULES:
        raise ValueError(f"Unknown curriculum rule {rule!r}. Available: {', '.join(available_rules())}")
    return _RULES[rule](**settings)


class CurriculumEnv(gym.Wrapper):
    """Plays a freshly generated room every episode (needs an env that loads rooms:
    noita-headless). See the module docstring."""

    def __init__(self, env: gym.Env, params: dict[str, Any], seed: int = 0, index: int = 0) -> None:
        super().__init__(env)
        if not hasattr(env.unwrapped, "room_names"):
            raise ValueError("A curriculum needs an env that can load new rooms (noita-headless)")
        self.rng = np.random.default_rng([seed, index])
        self.curriculum_params = dict(params)
        self.task: Task | None = None

    def set_curriculum(self, params: dict[str, Any]) -> None:
        """Called by the trainer (VecEnv.env_method) when the rule changes the parameters."""
        self.curriculum_params = dict(params)

    def _stamp(self, info: dict[str, Any]) -> dict[str, Any]:
        info.update(track=self.task.track, difficulty=self.task.difficulty, task_seed=self.task.seed,
                    curriculum_version=self.task.version)
        return info

    def reset(self, *, seed: int | None = None, options: dict[str, Any] | None = None):
        if options and ("blueprint" in options or "room" in options):
            self.task = None  # an explicit room (evaluation): no task
            return self.env.reset(seed=seed, options=options)
        self.task = sample_task(self.curriculum_params, self.rng)
        room = make_room(self.task.track, self.task.difficulty, self.task.seed)
        obs, info = self.env.reset(seed=seed, options={"room": 1, "blueprint": room})
        return obs, self._stamp(info)

    def step(self, action):
        obs, reward, terminated, truncated, info = self.env.step(action)
        return obs, reward, terminated, truncated, self._stamp(info) if self.task else info
