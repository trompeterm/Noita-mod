from typing import TYPE_CHECKING

import numpy as np

from noita_rl.agents.base import Agent, Transition
from noita_rl.training.evaluate_episodes import _info_at

if TYPE_CHECKING:
    import gymnasium as gym

    from noita_rl.journal.logger import RunLogger


class Trainer:
    def __init__(
        self,
        agent: Agent,
        env: "gym.Env",
        logger: "RunLogger",
        *,
        steps: int,
        checkpoint_every: int,
    ) -> None:
        self.agent = agent
        self.env = env
        self.logger = logger
        self.output = logger.output
        self.steps = steps
        self.checkpoint_every = checkpoint_every
        self.num_envs = int(getattr(env, "num_envs", 1) or 1)
        self.step = agent.steps_done
        self._next_checkpoint = self.step + checkpoint_every
        agent.horizon = self.step + steps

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
            next_obs, reward, terminated, truncated, next_info = env.step(action)
            self.step += 1
            episode_return += reward
            length += 1
            agent.observe(
                Transition(
                    obs,
                    action,
                    float(reward),
                    next_obs,
                    bool(terminated),
                    bool(truncated),
                    info,
                )
            )
            self.logger.trace(self.step, 0, next_info, action=action)
            done = terminated or truncated
            if done:
                self.record_episode(next_info, episode_return, length)
                episode_return, length = 0.0, 0
            obs, info = next_obs, next_info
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
        obs, reset_infos = env.reset()
        cur_info = [_info_at(reset_infos, i) for i in range(n)]
        episode_returns = np.zeros(n, dtype=np.float64)
        episode_lengths = np.zeros(n, dtype=np.int64)
        end = self.step + self.steps
        while self.step < end:
            acted = agent.act(obs, explore=True)
            actions = np.asarray(acted)
            if actions.ndim == 1:
                actions = np.stack([agent.act(obs[i], explore=True) for i in range(n)])
            next_obs, rewards, terminated, truncated, infos = env.step(actions)
            for i in range(n):
                done_info = _info_at(infos, i)
                agent.observe(
                    Transition(
                        obs[i],
                        actions[i].copy(),
                        float(rewards[i]),
                        next_obs[i],
                        bool(terminated[i]),
                        bool(truncated[i]),
                        cur_info[i],
                        env_id=i,
                    )
                )
                episode_returns[i] += rewards[i]
                episode_lengths[i] += 1
                self.logger.trace(self.step, i, done_info, action=actions[i])
                if terminated[i] or truncated[i]:
                    self.record_episode(
                        done_info, float(episode_returns[i]), int(episode_lengths[i])
                    )
                    episode_returns[i] = 0.0
                    episode_lengths[i] = 0
                cur_info[i] = {
                    key: values[i]
                    for key, values in infos.items()
                    if key != "final_info" and isinstance(values, (list, np.ndarray))
                }
            self.step += n
            obs = next_obs
            if agent.ready_to_update():
                metrics = agent.update()
                if metrics:
                    self.log_metrics(self.step, metrics)
            self.agent.steps_done = self.step
            self.maybe_checkpoint(self.step)
