"""The training loop. Any Agent, any env, one place for the bookkeeping.

The Trainer handles what an algorithm should never have to think about:

* Noita is real time. While update() runs, the game keeps going, so after a slow update
  the Trainer cuts the episode (agent.end_episode_early()) and resets the room.
* Logging (episodes.csv, metrics.csv, console), periodic checkpoints, a final `latest`
  checkpoint, and Ctrl+C: stop, save, release Noita's controls.
"""

from __future__ import annotations

import time
from pathlib import Path

import gymnasium as gym

from noita_rl.agents.base import Agent, Transition
from noita_rl.envs import is_realtime
from noita_rl.training.logger import RunLogger


class Trainer:
    #: An update slower than this (seconds) lets a real-time game drift: reset afterwards.
    slow_update_s = 0.05

    def __init__(self, agent: Agent, env: gym.Env, output: Path, *, steps: int,
                 checkpoint_every: int = 5_000, quiet: bool = False) -> None:
        self.agent = agent
        self.env = env
        self.output = Path(output)
        self.steps = steps
        self.checkpoint_every = checkpoint_every
        self.realtime = is_realtime(env)
        self.logger = RunLogger(self.output, quiet=quiet)
        self.step = agent.steps_done
        self._next_checkpoint = self.step + checkpoint_every
        self.episode_resets = 0  # resets forced by slow updates (real-time envs only)

    # ----- hooks for agents and callbacks -------------------------------------------------

    def record_episode(self, info: dict, episode_return: float, length: int, step: int | None = None) -> None:
        self.logger.episode(info, episode_return, length, self.step if step is None else step)

    def log_metrics(self, step: int, values: dict) -> None:
        self.logger.metrics(step, values)

    def maybe_checkpoint(self, step: int) -> None:
        if step >= self._next_checkpoint:
            self.agent.steps_done = step
            self.agent.save(self.output / "checkpoints" / f"step_{step:09d}")
            self._next_checkpoint = step + self.checkpoint_every

    # ----- the loop -----------------------------------------------------------------------

    def run(self) -> int:
        """Train for self.steps more environment steps. Returns 0, or 130 after Ctrl+C."""
        status, ending = 0, "FAILED"
        try:
            if self.agent.owns_loop:
                try:
                    self.agent.learn(self.env, self.steps, self)
                finally:
                    self.step = self.agent.steps_done
            else:
                self._loop()
            ending = "FINISHED"
        except KeyboardInterrupt:
            print("Training interrupted; saving the current agent.", flush=True)
            status, ending = 130, "KILLED"
        finally:
            # Save the agent and release Noita's controls even if training failed; an
            # ordinary exception still propagates after this. Save first: a stopped Slurm
            # job is killed after 30 s, and closing many games can take longer.
            try:
                self.agent.steps_done = self.step
                self.agent.save(self.output / "latest")
                print(f"Saved {self.output / 'latest'}", flush=True)
                self.logger.close(ending)
            finally:
                self.env.close()
        return status

    def _loop(self) -> None:
        agent, env = self.agent, self.env
        obs, info = env.reset()
        episode_return, length = 0.0, 0
        end = self.step + self.steps
        while self.step < end:
            action = agent.act(obs, explore=True)
            next_obs, reward, terminated, truncated, info = env.step(action)
            self.step += 1
            episode_return += reward
            length += 1
            agent.observe(Transition(obs, action, float(reward), next_obs, bool(terminated), bool(truncated), info))
            done = terminated or truncated
            if done:
                self.record_episode(info, episode_return, length)
                episode_return, length = 0.0, 0
            obs = next_obs
            if agent.ready_to_update():
                started = time.monotonic()
                metrics = agent.update()
                if metrics:
                    self.log_metrics(self.step, metrics)
                if self.realtime and not done and time.monotonic() - started > self.slow_update_s:
                    # The game moved on during the update; the rest of this episode is stale.
                    agent.end_episode_early()
                    self.episode_resets += 1
                    done = True
                    episode_return, length = 0.0, 0
            self.agent.steps_done = self.step
            self.maybe_checkpoint(self.step)
            if done:
                obs, info = env.reset()
