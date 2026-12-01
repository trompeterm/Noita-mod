"""The one interface every RL algorithm implements.

An agent only sees observations, actions and rewards. It never touches Noita, windows or
screenshots: the Trainer (noita_rl.training.trainer) runs the loop, talks to the
environment and handles the real-time quirks of a live game.

Two kinds of agents fit this interface:

* Step-by-step agents (your own algorithms): implement act / observe / ready_to_update /
  update. The Trainer calls them in this order every step:

      action = agent.act(obs, explore=True)
      ... env.step(action) ...
      agent.observe(Transition(obs, action, reward, next_obs, terminated, truncated, info))
      if agent.ready_to_update(): metrics = agent.update()

* Agents with their own training loop (library algorithms such as Stable-Baselines3):
  set ``owns_loop = True`` and implement ``learn(env, steps, trainer)``. They still use
  act() for evaluation, and the Trainer's logging and checkpoints through ``trainer``.
"""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar

import gymnasium as gym
import numpy as np

if TYPE_CHECKING:
    from noita_rl.training.trainer import Trainer

CHECKPOINT_FORMAT = 1
AGENT_FILE = "agent.json"


@dataclass(slots=True)
class Transition:
    """One environment step, as seen by the agent."""

    obs: np.ndarray
    action: int
    reward: float
    next_obs: np.ndarray
    terminated: bool  # the episode really ended (success, death, left the room)
    truncated: bool  # cut short (time limit, or the Trainer had to stop the episode)
    info: dict[str, Any] = field(default_factory=dict)

    @property
    def done(self) -> bool:
        return self.terminated or self.truncated


def grow_inputs(old_state: dict, new_state: dict) -> tuple[dict, list[str]]:
    """Fit weights saved for a smaller observation into a network built for a larger one.

    New sensors are only ever appended to the end of the observation. A layer that reads the
    observation then has the same outputs but more input columns: the old columns keep their
    trained weights and the new ones start at 0, so the network behaves exactly as before
    until training teaches it to use the new inputs. Returns the merged state and the names
    of the grown tensors. Anything else that doesn't fit raises ValueError.
    """
    merged, grown = {}, []
    for key, new in new_state.items():
        old = old_state.get(key)
        if old is None:
            raise ValueError(f"Checkpoint has no {key}")
        if old.shape == new.shape:
            merged[key] = old
        elif old.dim() == 2 and old.shape[0] == new.shape[0] and old.shape[1] < new.shape[1]:
            padded = new.new_zeros(new.shape)
            padded[:, : old.shape[1]] = old
            merged[key] = padded
            grown.append(key)
        else:
            raise ValueError(f"Checkpoint {key} has shape {tuple(old.shape)}, expected {tuple(new.shape)}")
    return merged, grown


class Agent(ABC):
    """Base class for all agents. Subclass it and decorate with @register_agent("name")."""

    #: Registry name, set by @register_agent.
    name: ClassVar[str] = ""
    #: Every hyperparameter and its default. Configs may only set keys listed here, so a
    #: typo like "learnig_rate" is an error instead of being silently ignored.
    defaults: ClassVar[dict[str, Any]] = {}
    #: Small, fast settings used by the shared tests (tests/test_agents.py).
    test_overrides: ClassVar[dict[str, Any]] = {}
    #: True for agents that run their own training loop (see learn()).
    owns_loop: ClassVar[bool] = False

    def __init__(
        self,
        observation_space: gym.Space,
        action_space: gym.Space,
        config: dict[str, Any] | None = None,
        seed: int = 0,
    ) -> None:
        self.observation_space = observation_space
        self.action_space = action_space
        self.config = self.resolve_config(config)
        self.seed = seed
        self.steps_done = 0  # environment steps trained so far (kept across resume)

    @classmethod
    def resolve_config(cls, config: dict[str, Any] | None) -> dict[str, Any]:
        config = dict(config or {})
        unknown = sorted(set(config) - set(cls.defaults))
        if unknown:
            valid = ", ".join(sorted(cls.defaults)) or "none"
            raise ValueError(f"Unknown {cls.name or cls.__name__} parameter(s) {unknown}. Valid: {valid}")
        return {**cls.defaults, **config}

    # ----- acting and learning ---------------------------------------------------------

    @abstractmethod
    def act(self, obs: np.ndarray, explore: bool = True) -> int:
        """Choose an action. explore=False means "best guess" (evaluation)."""

    def observe(self, transition: Transition) -> None:
        """Record what happened after the last act()."""

    def ready_to_update(self) -> bool:
        """Should the Trainer call update() now?"""
        return False

    def update(self) -> dict[str, float]:
        """Learn from what was observed. Return metrics to log, e.g. {"loss": 0.3}."""
        return {}

    def end_episode_early(self) -> None:
        """The Trainer is about to cut the current episode short.

        Noita runs in real time: while a slow update() runs, the game keeps going, so the
        Trainer resets the room afterwards. The last observed transition was not marked
        done; treat the episode as truncated here (e.g. close the trajectory).
        """

    def learn(self, env: gym.Env, steps: int, trainer: Trainer) -> None:
        """Only for owns_loop agents: train for `steps` environment steps."""
        raise NotImplementedError(f"{type(self).__name__} does not run its own training loop")

    # ----- saving and loading ----------------------------------------------------------

    def save(self, directory: Path) -> Path:
        """Write a checkpoint directory: agent.json (what to rebuild) + weights."""
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        meta = {
            "format": CHECKPOINT_FORMAT, "agent": self.name, "config": self.config,
            "seed": self.seed, "steps_done": self.steps_done,
        }
        self.save_weights(directory)
        (directory / AGENT_FILE).write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
        return directory

    def save_weights(self, directory: Path) -> None:
        """Save learned parameters into `directory` (override; default: nothing to save)."""

    def load_weights(self, directory: Path) -> None:
        """Restore what save_weights wrote (override; default: nothing to load)."""
