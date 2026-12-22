from pathlib import Path
from typing import Any

import gymnasium as gym
import numpy as np
import torch
from torch import nn

from noita_rl.agents.base import Agent, Transition
from noita_rl.agents.params import PpoParams
from noita_rl.agents.prior import prior_logits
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
from noita_rl.spaces import (
    ENEMY_SLOTS,
    ENEMY_START,
    GOLD_SLOTS,
    GOLD_START,
    PREFIX_SIZE,
    RAY_START,
    RAYS,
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


class CombatEncoder(nn.Module):
    def __init__(self, hidden: int) -> None:
        super().__init__()
        self.body = mlp([PREFIX_SIZE, hidden, hidden])
        self.enemy = mlp([4, hidden, hidden])
        self.gold = mlp([3, hidden, hidden])
        self.terrain = mlp([RAYS * 3, hidden, hidden])
        self.fuse = mlp([hidden * 4, hidden, hidden])

    def forward(self, obs: torch.Tensor) -> torch.Tensor:
        squeezed = obs.ndim == 1
        if squeezed:
            obs = obs.unsqueeze(0)
        body = self.body(obs[:, :PREFIX_SIZE])
        enemies = obs[:, ENEMY_START:GOLD_START].reshape(obs.shape[0], ENEMY_SLOTS, 4)
        golds = obs[:, GOLD_START:RAY_START].reshape(obs.shape[0], GOLD_SLOTS, 3)
        rays = obs[:, RAY_START:]
        present_e = enemies[:, :, 2] > 0
        encoded_e = self.enemy(enemies) * present_e.unsqueeze(-1).to(enemies.dtype)
        denom_e = present_e.sum(dim=1, keepdim=True).clamp(min=1).to(encoded_e.dtype)
        encoded_e = encoded_e.sum(dim=1) / denom_e
        present_g = golds[:, :, 2] > 0
        encoded_g = self.gold(golds) * present_g.unsqueeze(-1).to(golds.dtype)
        denom_g = present_g.sum(dim=1, keepdim=True).clamp(min=1).to(encoded_g.dtype)
        encoded_g = encoded_g.sum(dim=1) / denom_g
        fused = self.fuse(torch.cat([body, encoded_e, encoded_g, self.terrain(rays)], dim=-1))
        return fused[0] if squeezed else fused


@register_agent("ppo")
class PpoAgent(Agent):
    Params = PpoParams

    def __init__(
        self,
        observation_space: "gym.Space",
        action_space: "gym.Space",
        config: dict[str, Any] | None = None,
        seed: int = 0,
    ) -> None:
        super().__init__(observation_space, action_space, config, seed)
        if not isinstance(action_space, gym.spaces.MultiDiscrete):
            msg = "PpoAgent requires MultiDiscrete combat actions"
            raise TypeError(msg)
        torch.manual_seed(seed)
        torch.set_num_threads(1)
        self.torch = torch
        n_obs = observation_space.shape[0]
        hidden = self.config["hidden"]
        self.encoder = CombatEncoder(hidden)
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

    def _head_logits(self, hidden: torch.Tensor, obs: np.ndarray) -> list[torch.Tensor]:
        logits = [head(hidden) for head in self.heads]
        if hidden.ndim == 1:
            prior = prior_logits(obs)
            return [
                logit + self.torch.as_tensor(p, dtype=logit.dtype)
                for logit, p in zip(logits, prior, strict=True)
            ]
        priors = [prior_logits(row) for row in np.asarray(obs)]
        mixed = []
        for index, logit in enumerate(logits):
            stacked = self.torch.as_tensor(
                np.stack([item[index] for item in priors]), dtype=logit.dtype
            )
            mixed.append(logit + stacked)
        return mixed

    def _sample_heads(
        self, logits: list[torch.Tensor], *, explore: bool
    ) -> tuple[np.ndarray, torch.Tensor]:
        torch = self.torch
        action = np.zeros(len(ACTION_HEAD_SIZES), dtype=np.int64)
        log_prob = torch.zeros(())
        mask = self.head_mask
        active = (
            mask.move,
            mask.vertical,
            mask.aim_angle,
            mask.aim_radius,
            mask.fire,
            mask.alt,
            mask.wand,
            mask.shop,
        )
        for index, (logit, on) in enumerate(zip(logits, active, strict=True)):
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
        return action, log_prob

    def act(self, obs: np.ndarray, *, explore: bool = True) -> np.ndarray:
        self.head_mask = head_mask_for_obs(in_workshop=in_workshop_obs(obs))
        with self.torch.no_grad():
            hidden = self.encoder(self.torch.as_tensor(obs, dtype=self.torch.float32))
            logits = self._head_logits(hidden, obs)
        action, _ = self._sample_heads(logits, explore=explore)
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

    def _values(
        self, obs: torch.Tensor, extra: torch.Tensor, workshops: torch.Tensor
    ) -> torch.Tensor:
        critic_in = torch.cat([obs, extra], dim=-1)
        return torch.where(
            workshops,
            self.value_workshop(critic_in).squeeze(-1),
            self.value_combat(critic_in).squeeze(-1),
        )

    def _log_probs(
        self,
        hidden: torch.Tensor,
        obs_np: np.ndarray,
        act: torch.Tensor,
        workshops: torch.Tensor,
    ) -> tuple[torch.Tensor, torch.Tensor]:
        logits = self._head_logits(hidden, obs_np)
        log_probs = torch.zeros(act.shape[0])
        entropies = torch.zeros(act.shape[0])
        fire_on = act[:, 4] == 1
        for index, logit in enumerate(logits):
            dist = torch.distributions.Categorical(logits=logit)
            lp = dist.log_prob(act[:, index])
            ent = dist.entropy()
            if index < SHOP_HEAD_INDEX:
                active = torch.logical_not(workshops)
                if index in (_AIM_BIN_INDEX, _AIM_RADIUS_INDEX):
                    active = torch.logical_and(active, fire_on)
            else:
                active = workshops
            log_probs = log_probs + torch.where(active, lp, torch.zeros_like(lp))
            entropies = entropies + torch.where(active, ent, torch.zeros_like(ent))
        return log_probs, entropies

    def update(self) -> dict[str, float]:
        torch = self.torch
        lam = self.config["gae_lambda"]
        observations, actions, advantages, returns, workshops, critic_extra = (
            [],
            [],
            [],
            [],
            [],
            [],
        )
        for episode in self.finished:
            obs_e = torch.as_tensor(np.asarray([t.obs for t in episode]), dtype=torch.float32)
            extra_e = torch.as_tensor(
                [
                    (
                        float(t.info.get("depth", 0)) / 64.0,
                        float(t.info.get("room", 1)) / max(float(t.info.get("room_count", 1)), 1.0),
                    )
                    for t in episode
                ],
                dtype=torch.float32,
            )
            ws_e = torch.as_tensor([bool(t.info.get("in_workshop", False)) for t in episode])
            with torch.no_grad():
                values = self._values(obs_e, extra_e, ws_e)
            gae = 0.0
            next_v = 0.0
            episode_adv: list[float] = []
            episode_ret: list[float] = []
            for t in reversed(range(len(episode))):
                gamma = GAMMA_WORKSHOP if bool(ws_e[t]) else GAMMA_COMBAT
                delta = episode[t].reward + gamma * next_v - float(values[t])
                gae = delta + gamma * lam * gae
                episode_adv.insert(0, gae)
                episode_ret.insert(0, gae + float(values[t]))
                next_v = float(values[t])
            for t, step in enumerate(episode):
                observations.append(step.obs)
                actions.append(step.action)
                advantages.append(episode_adv[t])
                returns.append(episode_ret[t])
                workshops.append(bool(step.info.get("in_workshop", False)))
                critic_extra.append(
                    (
                        float(step.info.get("depth", 0)) / 64.0,
                        float(step.info.get("room", 1))
                        / max(float(step.info.get("room_count", 1)), 1.0),
                    )
                )
        self.finished = []

        obs = torch.as_tensor(np.asarray(observations), dtype=torch.float32)
        obs_np = np.asarray(observations)
        act = torch.as_tensor(np.asarray(actions), dtype=torch.int64)
        adv = torch.as_tensor(advantages, dtype=torch.float32)
        ret = torch.as_tensor(returns, dtype=torch.float32)
        extra = torch.as_tensor(critic_extra, dtype=torch.float32)
        ws = torch.as_tensor(workshops)
        if len(adv) > 1:
            adv = (adv - adv.mean()) / (adv.std() + _ADV_EPS)
        with torch.no_grad():
            old_log, _ = self._log_probs(self.encoder(obs), obs_np, act, ws)

        last_policy = last_value = last_entropy = torch.zeros(())
        for _ in range(int(self.config["epochs"])):
            hidden = self.encoder(obs)
            log_probs, entropies = self._log_probs(hidden, obs_np, act, ws)
            values = self._values(obs, extra, ws)
            ratio = torch.exp(log_probs - old_log)
            clipped = torch.clamp(ratio, 1.0 - self.config["clip"], 1.0 + self.config["clip"])
            policy_loss = -torch.min(ratio * adv, clipped * adv).mean()
            value_loss = ((ret - values) ** 2).mean()
            loss = (
                policy_loss
                + self.config["value_coef"] * value_loss
                - self.config["entropy_coef"] * entropies.mean()
            )
            self.optimizer.zero_grad()
            loss.backward()
            self.optimizer.step()
            last_policy, last_value, last_entropy = policy_loss, value_loss, entropies.mean()

        move = act[:, 0].float()
        return {
            "policy_loss": float(last_policy.item()),
            "value_loss": float(last_value.item()),
            "entropy": float(last_entropy.item()),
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
