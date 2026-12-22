from pathlib import Path
from typing import Any

import gymnasium as gym
import numpy as np
import torch
from torch import nn

from noita_rl.agents.base import Agent, Transition
from noita_rl.agents.params import ReinforceParams
from noita_rl.agents.registry import register_agent
from noita_rl.combat import (
    ACTION_HEAD_SIZES,
    FIRE_OFF,
    GAMMA_COMBAT,
    GAMMA_WORKSHOP,
    MOVE_IDLE,
    MOVE_LEFT,
    MOVE_RIGHT,
    SHOP_HEAD_INDEX,
    head_mask_for_obs,
    in_workshop_obs,
)

WEIGHTS_FILE = "weights.pt"
_ADV_EPS = 1e-8
_AIM_BIN_INDEX = 2
_AIM_RADIUS_INDEX = 3


def mlp(sizes: list[int]) -> nn.Sequential:
    layers: list[nn.Module] = []
    for i in range(len(sizes) - 1):
        layers.append(nn.Linear(sizes[i], sizes[i + 1]))
        if i < len(sizes) - 2:
            layers.append(nn.Tanh())
    return nn.Sequential(*layers)


@register_agent("reinforce")
class ReinforceAgent(Agent):
    Params = ReinforceParams

    def __init__(
        self,
        observation_space: "gym.Space",
        action_space: "gym.Space",
        config: dict[str, Any] | None = None,
        seed: int = 0,
    ) -> None:
        super().__init__(observation_space, action_space, config, seed)
        if not isinstance(action_space, gym.spaces.MultiDiscrete):
            msg = "ReinforceAgent requires MultiDiscrete combat actions"
            raise TypeError(msg)
        torch.manual_seed(seed)
        torch.set_num_threads(1)
        self.torch = torch
        n_obs = observation_space.shape[0]
        hidden = self.config["hidden"]
        self.encoder = mlp([n_obs, hidden, hidden])
        self.heads = nn.ModuleList([nn.Linear(hidden, size) for size in ACTION_HEAD_SIZES])
        self.value_combat = mlp([n_obs + 2, hidden, hidden, 1])
        self.value_workshop = mlp([n_obs + 2, hidden, hidden, 1])
        params = [
            *self.encoder.parameters(),
            *self.heads.parameters(),
            *self.value_combat.parameters(),
            *self.value_workshop.parameters(),
        ]
        self.optimizer = torch.optim.Adam(params, lr=self.config["learning_rate"])
        self.generator = torch.Generator().manual_seed(seed)
        self._episodes: dict[int, list[Transition]] = {}
        self.finished: list[list[Transition]] = []
        self.head_mask = head_mask_for_obs(in_workshop=False)

    def _encode(self, obs: np.ndarray) -> torch.Tensor:
        return self.encoder(self.torch.as_tensor(obs, dtype=self.torch.float32))

    def _head_logits(self, hidden: torch.Tensor) -> list[torch.Tensor]:
        return [head(hidden) for head in self.heads]

    def _sample_heads(
        self,
        logits: list[torch.Tensor],
        *,
        explore: bool,
        fire_only_aim: bool,
    ) -> tuple[np.ndarray, torch.Tensor]:
        torch = self.torch
        action = np.zeros(len(ACTION_HEAD_SIZES), dtype=np.int64)
        log_prob = torch.zeros(())
        entropy = torch.zeros(())
        mask = self.head_mask
        active = (
            mask.move,
            mask.vertical,
            mask.aim_angle and (not fire_only_aim or explore),
            mask.aim_radius and (not fire_only_aim or explore),
            mask.fire,
            mask.alt,
            mask.wand,
            mask.shop,
        )
        for index, (logit, _size, on) in enumerate(
            zip(logits, ACTION_HEAD_SIZES, active, strict=True)
        ):
            if not on:
                continue
            dist = torch.distributions.Categorical(logits=logit)
            if explore:
                probs = torch.softmax(logit, dim=-1)
                choice = int(torch.multinomial(probs, 1, generator=self.generator))
            else:
                choice = int(torch.argmax(logit))
            action[index] = choice
            log_prob = log_prob + dist.log_prob(torch.tensor(choice))
            entropy = entropy + dist.entropy()
        fire_on = action[4] == 1
        if not fire_on and explore:
            pass
        return action, log_prob

    def act(self, obs: np.ndarray, *, explore: bool = True) -> np.ndarray:
        self.head_mask = head_mask_for_obs(in_workshop=in_workshop_obs(obs))
        with self.torch.no_grad():
            hidden = self._encode(obs)
            logits = self._head_logits(hidden)
        action, _ = self._sample_heads(logits, explore=explore, fire_only_aim=False)
        if not self.head_mask.shop and action[4] == FIRE_OFF:
            action[_AIM_BIN_INDEX] = 0
            action[_AIM_RADIUS_INDEX] = 0
        return action

    def observe(self, transition: Transition) -> None:
        episode = self._episodes.setdefault(transition.env_id, [])
        episode.append(transition)
        if transition.done:
            self.finished.append(episode)
            self._episodes[transition.env_id] = []

    def ready_to_update(self) -> bool:
        return len(self.finished) >= self.config["episodes_per_update"]

    def update(self) -> dict[str, float]:
        torch = self.torch
        gamma_combat, gamma_shop = GAMMA_COMBAT, GAMMA_WORKSHOP
        observations, actions, returns, workshops, critic_extra = [], [], [], [], []
        for episode in self.finished:
            future = 0.0
            gammas: list[float] = []
            for t in reversed(episode):
                ws = bool(t.info.get("in_workshop", False))
                gammas.insert(0, gamma_shop if ws else gamma_combat)
            for t, g in zip(reversed(episode), reversed(gammas), strict=True):
                future = t.reward + g * future
                returns.append(future)
            for t in reversed(episode):
                observations.append(t.obs)
                actions.append(t.action)
                workshops.append(bool(t.info.get("in_workshop", False)))
                depth = float(t.info.get("depth", 0)) / 64.0
                room = float(t.info.get("room", 1)) / max(float(t.info.get("room_count", 1)), 1.0)
                critic_extra.append((depth, room))
        self.finished = []

        obs = torch.as_tensor(np.asarray(observations), dtype=torch.float32)
        ret = torch.as_tensor(returns, dtype=torch.float32)
        act = torch.as_tensor(np.asarray(actions), dtype=torch.int64)
        extra = torch.as_tensor(critic_extra, dtype=torch.float32)
        critic_in = torch.cat([obs, extra], dim=-1)
        values = torch.where(
            torch.as_tensor(workshops),
            self.value_workshop(critic_in).squeeze(-1),
            self.value_combat(critic_in).squeeze(-1),
        )
        advantage = ret - values.detach()
        if len(advantage) > 1:
            advantage = (advantage - advantage.mean()) / (advantage.std() + _ADV_EPS)

        hidden = self.encoder(obs)
        log_probs = torch.zeros(len(obs))
        entropies = torch.zeros(len(obs))
        fire_on = act[:, 4] == 1
        ws = torch.as_tensor(workshops)
        for index, head in enumerate(self.heads):
            dist = torch.distributions.Categorical(logits=head(hidden))
            lp = dist.log_prob(act[:, index])
            ent = dist.entropy()
            if index < SHOP_HEAD_INDEX:
                active = torch.logical_not(ws)
                if index in (_AIM_BIN_INDEX, _AIM_RADIUS_INDEX):
                    active = torch.logical_and(active, fire_on)
            else:
                active = ws
            lp = torch.where(active, lp, torch.zeros_like(lp))
            ent = torch.where(active, ent, torch.zeros_like(ent))
            log_probs = log_probs + lp
            entropies = entropies + ent

        policy_loss = -(log_probs * advantage).mean()
        value_loss = ((ret - values) ** 2).mean()
        loss = (
            policy_loss
            + self.config["value_coef"] * value_loss
            - self.config["entropy_coef"] * entropies.mean()
        )
        self.optimizer.zero_grad()
        loss.backward()
        self.optimizer.step()
        move = act[:, 0]
        return {
            "policy_loss": policy_loss.item(),
            "value_loss": value_loss.item(),
            "entropy": entropies.mean().item(),
            "batch_steps": float(len(ret)),
            "action/move_idle": float((move == MOVE_IDLE).float().mean()),
            "action/move_left": float((move == MOVE_LEFT).float().mean()),
            "action/move_right": float((move == MOVE_RIGHT).float().mean()),
        }

    def save_weights(self, directory: Path) -> None:
        self.torch.save(
            {
                "encoder": self.encoder.state_dict(),
                "heads": self.heads.state_dict(),
                "value_combat": self.value_combat.state_dict(),
                "value_workshop": self.value_workshop.state_dict(),
                "optimizer": self.optimizer.state_dict(),
            },
            Path(directory) / WEIGHTS_FILE,
        )

    def load_weights(self, directory: Path) -> None:
        state = self.torch.load(Path(directory) / WEIGHTS_FILE, weights_only=True)
        self.encoder.load_state_dict(state["encoder"])
        self.heads.load_state_dict(state["heads"])
        self.value_combat.load_state_dict(state["value_combat"])
        self.value_workshop.load_state_dict(state["value_workshop"])
        self.optimizer.load_state_dict(state["optimizer"])
