from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np

from noita_rl.agents.base import Agent, Transition
from noita_rl.journal.logger import RunLogger
from noita_rl.training.evaluate_episodes import _info_at

if TYPE_CHECKING:
    import gymnasium as gym


class Trainer:
    def __init__(  # noqa: PLR0913
        self,
        agent: Agent,
        env: "gym.Env",
        output: Path,
        *,
        steps: int,
        checkpoint_every: int = 5_000,
        quiet: bool = False,
        run_tags: dict[str, str] | None = None,
    ) -> None:
        self.agent = agent
        self.env = env
        self.output = Path(output)
        self.steps = steps
        self.checkpoint_every = checkpoint_every
        self.num_envs = int(getattr(env, "num_envs", 1) or 1)
        self.logger = RunLogger(self.output, quiet=quiet, tags=run_tags)
        self.step = agent.steps_done
        self._next_checkpoint = self.step + checkpoint_every

    def record_episode(
        self, info: dict, episode_return: float, length: int, step: int | None = None
    ) -> None:
        self.logger.episode(info, episode_return, length, self.step if step is None else step)

    def log_metrics(self, step: int, values: dict) -> None:
        self.logger.metrics(step, values)

    def maybe_checkpoint(self, step: int) -> None:
        if step >= self._next_checkpoint:
            self.agent.steps_done = step
            self.agent.save(self.output / "checkpoints" / f"step_{step:09d}")
            self._next_checkpoint = step + self.checkpoint_every

    def run(self) -> int:
        status, ending = 0, "FAILED"
        try:
            self._loop()
            ending = "FINISHED"
        except KeyboardInterrupt:
            print("Training interrupted; saving the current agent.", flush=True)
            status, ending = 130, "KILLED"
        finally:
            try:
                self.agent.steps_done = self.step
                self.agent.save(self.output / "latest")
                print(f"Saved {self.output / 'latest'}", flush=True)
                self.logger.close(ending)
            finally:
                self.env.close()
        return status

    def _loop(self) -> None:
        if self.num_envs > 1:
            self._loop_vector()
        else:
            self._loop_single()

    def _loop_single(self) -> None:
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
            agent.observe(
                Transition(
                    obs, action, float(reward), next_obs, bool(terminated), bool(truncated), info
                )
            )
            done = terminated or truncated
            if done:
                self.record_episode(info, episode_return, length)
                episode_return, length = 0.0, 0
            obs = next_obs
            if agent.ready_to_update():
                metrics = agent.update()
                if metrics:
                    self.log_metrics(self.step, metrics)
            self.agent.steps_done = self.step
            self.maybe_checkpoint(self.step)
            if done:
                obs, info = env.reset()

    def _loop_vector(self) -> None:
        agent, env = self.agent, self.env
        n = self.num_envs
        obs, _ = env.reset()
        episode_returns = np.zeros(n, dtype=np.float64)
        episode_lengths = np.zeros(n, dtype=np.int64)
        end = self.step + self.steps
        while self.step < end:
            actions = np.stack([agent.act(obs[i], explore=True) for i in range(n)])
            next_obs, rewards, terminated, truncated, infos = env.step(actions)
            for i in range(n):
                info = _info_at(infos, i)
                agent.observe(
                    Transition(
                        obs[i],
                        actions[i].copy(),
                        float(rewards[i]),
                        next_obs[i],
                        bool(terminated[i]),
                        bool(truncated[i]),
                        info,
                        env_id=i,
                    )
                )
                episode_returns[i] += rewards[i]
                episode_lengths[i] += 1
                if terminated[i] or truncated[i]:
                    self.record_episode(info, float(episode_returns[i]), int(episode_lengths[i]))
                    episode_returns[i] = 0.0
                    episode_lengths[i] = 0
            self.step += n
            obs = next_obs
            if agent.ready_to_update():
                metrics = agent.update()
                if metrics:
                    self.log_metrics(self.step, metrics)
            self.agent.steps_done = self.step
            self.maybe_checkpoint(self.step)
