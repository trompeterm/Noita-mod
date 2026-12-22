from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import gymnasium as gym
import numpy as np
import torch
from torch import nn

from noita_rl.agents.base import Agent, Transition
from noita_rl.agents.params import PpoParams
from noita_rl.agents.registry import register_agent
from noita_rl.catalog.cave import SKILLS
from noita_rl.combat import (
    ACTION_HEAD_SIZES,
    FIRE_ON,
    GAMMA_WORKSHOP,
    MOVE_IDLE,
    MOVE_LEFT,
    MOVE_RIGHT,
    SHOP_HEAD_INDEX,
    in_workshop_obs,
    shop_legal_obs,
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
_VAR_EPS = 1e-8
_RMS_EPS = 1e-8
_OBS_CLIP = 10.0
_AIM_BIN_INDEX = 2
_AIM_RADIUS_INDEX = 3
_FIRE_INDEX = 4
_SKILL_INDEX = {skill.value: index for index, skill in enumerate(SKILLS)}
_MAX_DIFFICULTY = 3.0
_COUNT_BIN = 64.0
_LOGIT_MASK = -1e9
_HEAD_ORDER = (0, 1, 4, 5, 6, 7, 2, 3)


class _Rms:
    def __init__(self, size: int) -> None:
        self.mean = np.zeros(size, dtype=np.float64)
        self.var = np.ones(size, dtype=np.float64)
        self.count = 1e-4

    def update(self, batch: np.ndarray) -> None:
        x = np.asarray(batch, dtype=np.float64)
        if x.ndim == 1:
            x = x[None, :]
        bmean = x.mean(axis=0)
        bvar = x.var(axis=0)
        bcount = x.shape[0]
        delta = bmean - self.mean
        total = self.count + bcount
        self.mean = self.mean + delta * bcount / total
        m_a = self.var * self.count
        m_b = bvar * bcount
        m2 = m_a + m_b + delta**2 * self.count * bcount / total
        self.var = m2 / total
        self.count = total

    def normalize(self, batch: np.ndarray) -> np.ndarray:
        x = np.asarray(batch, dtype=np.float32)
        scale = np.sqrt(self.var.astype(np.float32) + _RMS_EPS)
        return np.clip((x - self.mean.astype(np.float32)) / scale, -_OBS_CLIP, _OBS_CLIP)


@dataclass
class _Batch:
    obs: torch.Tensor
    act: torch.Tensor
    adv: torch.Tensor
    ret: torch.Tensor
    extra: torch.Tensor
    ws: torch.Tensor
    skills: torch.Tensor
    old_log: torch.Tensor
    old_val: torch.Tensor
    legal: torch.Tensor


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


def _count_key(info: dict[str, Any]) -> int:
    packet = info.get("telemetry")
    y = float(packet.y) if packet is not None else float(info.get("y", 0.0))
    return int(max(0.0, y) // _COUNT_BIN)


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
        self.skill_critic = bool(self.config["skill_critic"])
        if self.skill_critic:
            self.value_combat = mlp([n_obs + 2, hidden, hidden])
            self.skill_heads = nn.ModuleList([nn.Linear(hidden, 1) for _ in SKILLS])
        else:
            self.value_combat = mlp([n_obs + 2, hidden, hidden, 1])
            self.skill_heads = None
        self.value_workshop = mlp([n_obs + 2, hidden, hidden, 1])
        params = [
            *self.encoder.parameters(),
            *self.heads.parameters(),
            *self.value_combat.parameters(),
            *self.value_workshop.parameters(),
        ]
        if self.skill_heads is not None:
            params.extend(self.skill_heads.parameters())
        self._learnable = params
        self.optimizer = torch.optim.Adam(params, lr=self.config["learning_rate"])
        self.generator = torch.Generator().manual_seed(seed)
        self._np_rng = np.random.RandomState(seed)
        self._rollout: dict[int, list[Transition]] = {}
        self._visits: dict[int, int] = {}
        self._rms = _Rms(n_obs)

    def _head_logits(self, hidden: torch.Tensor) -> list[torch.Tensor]:
        return [head(hidden) for head in self.heads]

    def _normalize(self, obs: np.ndarray, *, update: bool) -> torch.Tensor:
        if update:
            self._rms.update(obs)
        return self.torch.as_tensor(self._rms.normalize(obs), dtype=self.torch.float32)

    def _mask_shop(
        self, logit: torch.Tensor, workshop: torch.Tensor, legal: torch.Tensor
    ) -> torch.Tensor:
        blocked = torch.logical_and(workshop.unsqueeze(-1), torch.logical_not(legal))
        return logit.masked_fill(blocked, _LOGIT_MASK)

    def _sample_heads(
        self,
        logits: list[torch.Tensor],
        workshop: torch.Tensor,
        legal: torch.Tensor,
        *,
        explore: bool,
    ) -> tuple[torch.Tensor, torch.Tensor]:
        torch = self.torch
        batch = logits[0].shape[0]
        actions = torch.zeros(batch, len(ACTION_HEAD_SIZES), dtype=torch.int64)
        log_prob = torch.zeros(batch)
        combat = torch.logical_not(workshop)
        fire_on = torch.zeros(batch, dtype=torch.bool)
        for index in _HEAD_ORDER:
            head = logits[index]
            if index == SHOP_HEAD_INDEX:
                head = self._mask_shop(head, workshop, legal)
            dist = torch.distributions.Categorical(logits=head)
            if explore:
                probs = torch.softmax(head, dim=-1)
                choice = torch.multinomial(probs, 1, generator=self.generator).squeeze(-1)
            else:
                choice = torch.argmax(head, dim=-1)
            if index < SHOP_HEAD_INDEX:
                active = combat
                if index in (_AIM_BIN_INDEX, _AIM_RADIUS_INDEX):
                    active = torch.logical_and(combat, fire_on)
            else:
                active = workshop
            actions[:, index] = torch.where(active, choice, torch.zeros_like(choice))
            lp = dist.log_prob(choice)
            log_prob = log_prob + torch.where(active, lp, torch.zeros_like(lp))
            if index == _FIRE_INDEX:
                fire_on = torch.logical_and(combat, actions[:, _FIRE_INDEX] == FIRE_ON)
        actions[:, _AIM_BIN_INDEX] = torch.where(
            fire_on, actions[:, _AIM_BIN_INDEX], torch.zeros_like(actions[:, _AIM_BIN_INDEX])
        )
        actions[:, _AIM_RADIUS_INDEX] = torch.where(
            fire_on, actions[:, _AIM_RADIUS_INDEX], torch.zeros_like(actions[:, _AIM_RADIUS_INDEX])
        )
        return actions, log_prob

    def act(self, obs: np.ndarray, *, explore: bool = True) -> np.ndarray:
        squeezed = obs.ndim == 1
        batch = obs[None, :] if squeezed else obs
        workshop = torch.as_tensor(in_workshop_obs(batch), dtype=torch.bool)
        legal = torch.as_tensor(shop_legal_obs(batch), dtype=torch.bool)
        with self.torch.no_grad():
            hidden = self.encoder(self._normalize(batch, update=explore))
            logits = self._head_logits(hidden)
            actions, _ = self._sample_heads(logits, workshop, legal, explore=explore)
        out = actions.numpy()
        return out[0] if squeezed else out

    def act_batch(self, observations: np.ndarray) -> np.ndarray:
        return np.asarray(self.act(observations, explore=True))

    def observe(self, transition: Transition) -> None:
        coef = float(self.config["count_coef"])
        if coef > 0:
            key = _count_key(transition.info)
            n = self._visits.get(key, 0)
            transition = replace(transition, reward=transition.reward + coef / (n + 1) ** 0.5)
            self._visits[key] = n + 1
        self._rollout.setdefault(transition.env_id, []).append(transition)

    def ready_to_update(self) -> bool:
        need = int(self.config["num_steps"]) * self.num_envs
        return sum(len(steps) for steps in self._rollout.values()) >= need

    def _extra_tuple(self, info: dict[str, Any]) -> tuple[float, float]:
        depth = float(info.get("depth", 0)) / 64.0
        if self.skill_critic:
            return (depth, float(info.get("difficulty", 0)) / _MAX_DIFFICULTY)
        room = float(info.get("room", 1))
        count = max(float(info.get("room_count", 1)), 1.0)
        return (depth, room / count)

    def _skill_ids(self, infos: list[dict[str, Any]]) -> torch.Tensor:
        ids = []
        for info in infos:
            raw = info.get("skill", "")
            name = raw if isinstance(raw, str) else getattr(raw, "value", str(raw))
            ids.append(_SKILL_INDEX.get(name, 0))
        return torch.as_tensor(ids, dtype=torch.int64)

    def _values(
        self,
        obs: torch.Tensor,
        extra: torch.Tensor,
        workshops: torch.Tensor,
        skill_index: torch.Tensor,
    ) -> torch.Tensor:
        critic_in = torch.cat([obs, extra], dim=-1)
        if self.skill_heads is None:
            combat = self.value_combat(critic_in).squeeze(-1)
        else:
            hidden = self.value_combat(critic_in)
            stacked = torch.stack([head(hidden).squeeze(-1) for head in self.skill_heads], dim=-1)
            combat = stacked.gather(-1, skill_index.view(-1, 1)).squeeze(-1)
        workshop = self.value_workshop(critic_in).squeeze(-1)
        return torch.where(workshops, workshop, combat)

    def _value_at(self, obs: np.ndarray, info: dict[str, Any]) -> float:
        torch = self.torch
        batch = self._normalize(obs[None, :], update=False)
        extra = torch.as_tensor([self._extra_tuple(info)], dtype=torch.float32)
        workshops = torch.as_tensor([bool(info.get("in_workshop", False))])
        skills = self._skill_ids([info])
        return float(self._values(batch, extra, workshops, skills)[0])

    def _log_probs(
        self,
        hidden: torch.Tensor,
        act: torch.Tensor,
        workshops: torch.Tensor,
        legal: torch.Tensor,
    ) -> tuple[torch.Tensor, torch.Tensor]:
        logits = self._head_logits(hidden)
        log_probs = torch.zeros(act.shape[0])
        entropies = torch.zeros(act.shape[0])
        fire_on = act[:, _FIRE_INDEX] == FIRE_ON
        for index, logit in enumerate(logits):
            head = self._mask_shop(logit, workshops, legal) if index == SHOP_HEAD_INDEX else logit
            dist = torch.distributions.Categorical(logits=head)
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

    def _gae(self, steps: list[Transition]) -> tuple[list[float], list[float]]:
        torch = self.torch
        lam = self.config["gae_lambda"]
        combat_gamma = float(self.config["gamma"])
        raw = np.asarray([t.obs for t in steps])
        obs = self._normalize(raw, update=False)
        extra = torch.as_tensor([self._extra_tuple(t.info) for t in steps], dtype=torch.float32)
        ws = torch.as_tensor([bool(t.info.get("in_workshop", False)) for t in steps])
        skills = self._skill_ids([t.info for t in steps])
        with torch.no_grad():
            values = self._values(obs, extra, ws, skills)
            last = steps[-1]
            boot_info = last.next_info or last.info
            bootstrap = 0.0 if last.terminated else self._value_at(last.next_obs, boot_info)
            trunc_boot = {
                t: self._value_at(step.next_obs, step.next_info or step.info)
                for t, step in enumerate(steps)
                if step.truncated
            }
        advantages: list[float] = []
        returns: list[float] = []
        gae = 0.0
        next_v = bootstrap
        for t in reversed(range(len(steps))):
            step = steps[t]
            gamma = GAMMA_WORKSHOP if bool(ws[t]) else combat_gamma
            if step.terminated:
                boot = 0.0
                mask = 0.0
            elif step.truncated:
                boot = trunc_boot[t]
                mask = 0.0
            else:
                boot = next_v
                mask = 1.0
            delta = step.reward + gamma * boot - float(values[t])
            gae = delta + gamma * lam * mask * gae
            advantages.insert(0, gae)
            returns.insert(0, gae + float(values[t]))
            next_v = float(values[t])
        return advantages, returns

    def _take_windows(self) -> list[list[Transition]]:
        windows = [self._rollout[env_id] for env_id in sorted(self._rollout)]
        self._rollout = {}
        return windows

    def _flatten(self, windows: list[list[Transition]]) -> _Batch:
        observations, actions, advantages, returns, workshops, extras, infos = (
            [],
            [],
            [],
            [],
            [],
            [],
            [],
        )
        for window in windows:
            adv, ret = self._gae(window)
            for t, step in enumerate(window):
                observations.append(step.obs)
                actions.append(step.action)
                advantages.append(adv[t])
                returns.append(ret[t])
                workshops.append(bool(step.info.get("in_workshop", False)))
                extras.append(self._extra_tuple(step.info))
                infos.append(step.info)
        adv_t = torch.as_tensor(advantages, dtype=torch.float32)
        if len(adv_t) > 1:
            adv_t = (adv_t - adv_t.mean()) / (adv_t.std() + _ADV_EPS)
        raw = np.asarray(observations)
        obs = self._normalize(raw, update=False)
        act = torch.as_tensor(np.asarray(actions), dtype=torch.int64)
        ws = torch.as_tensor(workshops)
        extra_t = torch.as_tensor(extras, dtype=torch.float32)
        skills = self._skill_ids(infos)
        legal = torch.as_tensor(shop_legal_obs(raw), dtype=torch.bool)
        with torch.no_grad():
            old_log, _ = self._log_probs(self.encoder(obs), act, ws, legal)
            old_val = self._values(obs, extra_t, ws, skills)
        return _Batch(
            obs=obs,
            act=act,
            adv=adv_t,
            ret=torch.as_tensor(returns, dtype=torch.float32),
            extra=extra_t,
            ws=ws,
            skills=skills,
            old_log=old_log,
            old_val=old_val,
            legal=legal,
        )

    def _set_lr(self) -> float:
        base = float(self.config["learning_rate"])
        if self.horizon <= 0:
            lr = base
        else:
            frac = max(0.0, 1.0 - self.steps_done / self.horizon)
            lr = base * frac
        for group in self.optimizer.param_groups:
            group["lr"] = lr
        return lr

    def _epoch(
        self, batch: _Batch
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor, list[float], list[float], bool]:
        clip = float(self.config["clip"])
        minibatch = min(int(self.config["minibatch_size"]), len(batch.ret))
        last_policy = last_value = last_entropy = torch.zeros(())
        clipfracs: list[float] = []
        approx_kls: list[float] = []
        order = np.arange(len(batch.ret))
        self._np_rng.shuffle(order)
        for start in range(0, len(batch.ret), minibatch):
            mb = order[start : start + minibatch]
            hidden = self.encoder(batch.obs[mb])
            log_probs, entropies = self._log_probs(
                hidden, batch.act[mb], batch.ws[mb], batch.legal[mb]
            )
            values = self._values(batch.obs[mb], batch.extra[mb], batch.ws[mb], batch.skills[mb])
            logratio = log_probs - batch.old_log[mb]
            ratio = torch.exp(logratio)
            clipped = torch.clamp(ratio, 1.0 - clip, 1.0 + clip)
            policy_loss = -torch.min(ratio * batch.adv[mb], clipped * batch.adv[mb]).mean()
            v_clip = batch.old_val[mb] + (values - batch.old_val[mb]).clamp(-clip, clip)
            unclipped = (values - batch.ret[mb]) ** 2
            clipped_v = (v_clip - batch.ret[mb]) ** 2
            value_loss = 0.5 * torch.max(unclipped, clipped_v).mean()
            loss = (
                policy_loss
                + self.config["value_coef"] * value_loss
                - self.config["entropy_coef"] * entropies.mean()
            )
            self.optimizer.zero_grad()
            loss.backward()
            nn.utils.clip_grad_norm_(self._learnable, float(self.config["max_grad_norm"]))
            self.optimizer.step()
            last_policy, last_value, last_entropy = policy_loss, value_loss, entropies.mean()
            clipfracs.append(float(((ratio - 1.0).abs() > clip).float().mean().item()))
            approx_kl = float(((ratio - 1.0) - logratio).mean().item())
            approx_kls.append(approx_kl)
        mean_kl = sum(approx_kls) / max(len(approx_kls), 1)
        halt = mean_kl > float(self.config["target_kl"])
        return last_policy, last_value, last_entropy, clipfracs, approx_kls, halt

    def update(self) -> dict[str, float]:
        lr = self._set_lr()
        batch = self._flatten(self._take_windows())
        last_policy = last_value = last_entropy = self.torch.zeros(())
        clipfracs: list[float] = []
        approx_kls: list[float] = []
        stopped = 0.0
        for _ in range(int(self.config["epochs"])):
            last_policy, last_value, last_entropy, epoch_clip, epoch_kl, halt = self._epoch(batch)
            clipfracs.extend(epoch_clip)
            approx_kls.extend(epoch_kl)
            if halt:
                stopped = 1.0
                break
        with self.torch.no_grad():
            pred = self._values(batch.obs, batch.extra, batch.ws, batch.skills)
            var_y = float(batch.ret.var().item())
            explained = 1.0 - float((batch.ret - pred).var().item()) / (var_y + _VAR_EPS)
        move = batch.act[:, 0].float()
        return {
            "policy_loss": float(last_policy.item()),
            "value_loss": float(last_value.item()),
            "entropy": float(last_entropy.item()),
            "approx_kl": float(sum(approx_kls) / max(len(approx_kls), 1)),
            "clipfrac": float(sum(clipfracs) / max(len(clipfracs), 1)),
            "explained_var": explained,
            "batch_steps": float(len(batch.ret)),
            "lr": lr,
            "kl_stop": stopped,
            "action/move_idle": float((move == MOVE_IDLE).float().mean()),
            "action/move_left": float((move == MOVE_LEFT).float().mean()),
            "action/move_right": float((move == MOVE_RIGHT).float().mean()),
        }

    def save_weights(self, directory: Path) -> None:
        state: dict[str, Any] = {
            "encoder": self.encoder.state_dict(),
            "heads": self.heads.state_dict(),
            "value_combat": self.value_combat.state_dict(),
            "value_workshop": self.value_workshop.state_dict(),
            "optimizer": self.optimizer.state_dict(),
        }
        if self.skill_heads is not None:
            state["skill_heads"] = self.skill_heads.state_dict()
        state["rms_mean"] = self.torch.as_tensor(self._rms.mean)
        state["rms_var"] = self.torch.as_tensor(self._rms.var)
        state["rms_count"] = self.torch.tensor(self._rms.count)
        self.torch.save(state, Path(directory) / WEIGHTS_FILE)

    def load_weights(self, directory: Path) -> None:
        state = self.torch.load(Path(directory) / WEIGHTS_FILE, weights_only=True)
        self.encoder.load_state_dict(state["encoder"])
        self.heads.load_state_dict(state["heads"])
        self.value_combat.load_state_dict(state["value_combat"])
        self.value_workshop.load_state_dict(state["value_workshop"])
        if self.skill_heads is not None:
            self.skill_heads.load_state_dict(state["skill_heads"])
        self.optimizer.load_state_dict(state["optimizer"])
        if "rms_mean" in state:
            self._rms.mean = state["rms_mean"].detach().cpu().numpy().astype(np.float64)
            self._rms.var = state["rms_var"].detach().cpu().numpy().astype(np.float64)
            self._rms.count = float(state["rms_count"].item())
