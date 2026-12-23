from collections import defaultdict
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np

from noita_rl.journal.logger import RunLogger

if TYPE_CHECKING:
    from noita_rl.agents.base import Agent
    from noita_rl.training.games import GamePool


class Trainer:
    def __init__(  # noqa: PLR0913
        self,
        agent: "Agent",
        games: "GamePool",
        output: Path,
        *,
        steps: int,
        checkpoint_every: int = 5_000,
        quiet: bool = False,
        run_tags: dict[str, str] | None = None,
    ) -> None:
        self.agent = agent
        self.games = games
        self.output = Path(output)
        self.steps = steps
        self.checkpoint_every = checkpoint_every
        self.logger = RunLogger(self.output, quiet=quiet, tags=run_tags)
        self.step = agent.steps_done
        self._next_checkpoint = self.step + checkpoint_every
        agent.horizon = self.step + steps
        agent.num_envs = games.num_envs

    def record_episode(self, info: dict, episode_return: float, length: int) -> None:
        self.logger.episode(info, episode_return, length, self.step)

    def log_metrics(self, step: int, values: dict) -> None:
        self.logger.metrics(step, values)

    def maybe_checkpoint(self, step: int) -> None:
        if step >= self._next_checkpoint:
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
                self.games.close()
        return status

    def _loop(self) -> None:
        agent, games = self.agent, self.games
        episode_returns: defaultdict[int, float] = defaultdict(float)
        episode_lengths: defaultdict[int, int] = defaultdict(int)
        end = self.step + self.steps
        while self.step < end:
            turns = games.ready()
            for turn in turns:
                played = turn.played
                if played is None:
                    continue
                agent.observe(played)
                current = played.next_info or played.info
                if turn.result is not None and "achievements" in current:
                    turn.result["achievements"] = current["achievements"]
                self.step += 1
                self.logger.trace(self.step, played.env_id, turn.result, action=played.action)
                episode_returns[played.env_id] += played.reward
                episode_lengths[played.env_id] += 1
                if played.done:
                    self.record_episode(
                        turn.result,
                        episode_returns.pop(played.env_id),
                        episode_lengths.pop(played.env_id),
                    )
            agent.steps_done = self.step
            if agent.ready_to_update():
                metrics = agent.update()
                if metrics:
                    self.log_metrics(self.step, metrics)
            self.maybe_checkpoint(self.step)
            games.act(turns, agent.act_batch(np.stack([turn.obs for turn in turns])))
