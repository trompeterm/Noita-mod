from dataclasses import dataclass
from pathlib import Path
from typing import Any

import gymnasium as gym
import numpy as np
import torch
from torch import nn
from torch.nn import functional

from noita_rl.agents.base import Agent, Transition
from noita_rl.agents.params import DreamerParams
from noita_rl.agents.registry import register_agent
from noita_rl.combat import (
    ACTION_HEAD_SIZES,
    FIRE_ON,
    SHOP_HEAD_INDEX,
    in_workshop_obs,
)

WEIGHTS_FILE = "weights.pt"
_AIM_BIN_INDEX = 2
_AIM_RADIUS_INDEX = 3
_FIRE_INDEX = 4
_AGC_EPS = 1e-3
_SCALE_EPS = 1.0
_PERCENT_LO = 0.05
_PERCENT_HI = 0.95
_BIN_LO = -20.0
_BIN_HI = 20.0
_RETURN_EPS = 1e-8


def mlp(sizes: list[int]) -> nn.Sequential:
    layers: list[nn.Module] = []
    for i in range(len(sizes) - 1):
        layers.append(nn.Linear(sizes[i], sizes[i + 1]))
        if i < len(sizes) - 2:
            layers.append(nn.SiLU())
    return nn.Sequential(*layers)


def symlog(x: torch.Tensor) -> torch.Tensor:
    return torch.sign(x) * torch.log1p(x.abs())


def symexp(x: torch.Tensor) -> torch.Tensor:
    return torch.sign(x) * torch.expm1(x.abs())


def two_hot(x: torch.Tensor, bins: torch.Tensor) -> torch.Tensor:
    x = x.clamp(bins[0], bins[-1])
    below = (bins <= x.unsqueeze(-1)).sum(dim=-1) - 1
    below = below.clamp(0, bins.numel() - 2)
    above = below + 1
    span = (bins[above] - bins[below]).clamp(min=_RETURN_EPS)
    weight_above = (x - bins[below]) / span
    weight_below = 1.0 - weight_above
    target = x.new_zeros(*x.shape, bins.numel())
    target.scatter_(-1, below.unsqueeze(-1), weight_below.unsqueeze(-1))
    target.scatter_(-1, above.unsqueeze(-1), weight_above.unsqueeze(-1))
    return target


def two_hot_decode(logits: torch.Tensor, bins: torch.Tensor) -> torch.Tensor:
    return (functional.softmax(logits, dim=-1) * bins).sum(dim=-1)


def unimix_probs(logits: torch.Tensor, mix: float) -> torch.Tensor:
    probs = functional.softmax(logits, dim=-1)
    if mix <= 0:
        return probs
    classes = probs.shape[-1]
    return (1.0 - mix) * probs + mix / classes


def categorical_kl(post: torch.Tensor, prior: torch.Tensor) -> torch.Tensor:
    return (post * (post.clamp(min=_RETURN_EPS).log() - prior.clamp(min=_RETURN_EPS).log())).sum(
        dim=-1
    )


def action_one_hot(actions: torch.Tensor) -> torch.Tensor:
    parts = [
        functional.one_hot(actions[..., i], size).float()
        for i, size in enumerate(ACTION_HEAD_SIZES)
    ]
    return torch.cat(parts, dim=-1)


def lambda_return(
    reward: torch.Tensor,
    value: torch.Tensor,
    cont: torch.Tensor,
    gamma: float,
    lam: float,
) -> torch.Tensor:
    last = value[-1]
    outs = []
    for t in reversed(range(reward.shape[0])):
        nxt = value[t + 1] if t + 1 < value.shape[0] else last
        last = reward[t] + gamma * cont[t] * ((1.0 - lam) * nxt + lam * last)
        outs.append(last)
    outs.reverse()
    return torch.stack(outs, dim=0)


def adaptive_clip(params: list[nn.Parameter], clip: float) -> None:
    for param in params:
        if param.grad is None:
            continue
        p_norm = param.detach().norm()
        g_norm = param.grad.detach().norm()
        max_norm = clip * p_norm.clamp(min=_AGC_EPS)
        if float(g_norm) > float(max_norm):
            param.grad.mul_(max_norm / g_norm.clamp(min=_RETURN_EPS))


@dataclass
class _Carry:
    deter: torch.Tensor
    stoch: torch.Tensor
    action: torch.Tensor
    first: bool


@dataclass
class _Step:
    obs: np.ndarray
    action: np.ndarray
    reward: float
    cont: float
    first: bool


class Replay:
    def __init__(self, capacity: int) -> None:
        self.capacity = capacity
        self.streams: dict[int, list[_Step]] = {}
        self.size = 0

    def add(self, env_id: int, step: _Step) -> None:
        stream = self.streams.setdefault(env_id, [])
        stream.append(step)
        self.size += 1
        while self.size > self.capacity:
            longest = max(self.streams, key=lambda key: len(self.streams[key]))
            self.streams[longest].pop(0)
            self.size -= 1
            if not self.streams[longest]:
                del self.streams[longest]

    def ready(self, length: int) -> bool:
        return any(len(stream) >= length for stream in self.streams.values())

    def sample(self, batch: int, length: int, rng: np.random.RandomState) -> list[list[_Step]]:
        eligible = [stream for stream in self.streams.values() if len(stream) >= length]
        windows = []
        for _ in range(batch):
            stream = eligible[int(rng.randint(0, len(eligible)))]
            start = int(rng.randint(0, len(stream) - length + 1))
            windows.append(stream[start : start + length])
        return windows


class Rssm(nn.Module):
    def __init__(self, deter: int, stoch: int, classes: int, action_dim: int, hidden: int) -> None:
        super().__init__()
        self.deter = deter
        self.stoch = stoch
        self.classes = classes
        self.cell = nn.GRUCell(stoch * classes + action_dim, deter)
        self.prior = mlp([deter, hidden, stoch * classes])
        self.post = mlp([deter + hidden, hidden, stoch * classes])

    def initial(self, batch: int, device: torch.device) -> tuple[torch.Tensor, torch.Tensor]:
        deter = torch.zeros(batch, self.deter, device=device)
        stoch = torch.zeros(batch, self.stoch, self.classes, device=device)
        return deter, stoch

    def img_step(
        self, deter: torch.Tensor, stoch: torch.Tensor, action: torch.Tensor
    ) -> torch.Tensor:
        flat = torch.cat([stoch.reshape(stoch.shape[0], -1), action], dim=-1)
        return self.cell(flat, deter)

    def prior_logits(self, deter: torch.Tensor) -> torch.Tensor:
        return self.prior(deter).reshape(deter.shape[0], self.stoch, self.classes)

    def post_logits(self, deter: torch.Tensor, embed: torch.Tensor) -> torch.Tensor:
        return self.post(torch.cat([deter, embed], dim=-1)).reshape(
            deter.shape[0], self.stoch, self.classes
        )


class DreamerNets(nn.Module):
    def __init__(self, obs_dim: int, params: DreamerParams) -> None:
        super().__init__()
        hidden = params.hidden
        action_dim = int(sum(ACTION_HEAD_SIZES))
        feat = params.deter + params.stoch * params.classes
        self.encoder = mlp([obs_dim, hidden, hidden])
        self.rssm = Rssm(params.deter, params.stoch, params.classes, action_dim, hidden)
        self.decoder = mlp([feat, hidden, obs_dim])
        self.reward = mlp([feat, hidden, params.bins])
        self.cont = mlp([feat, hidden, 1])
        self.actor = nn.ModuleList([mlp([feat, hidden, size]) for size in ACTION_HEAD_SIZES])
        self.critic = mlp([feat, hidden, params.bins])
        self.register_buffer("bins", torch.linspace(_BIN_LO, _BIN_HI, params.bins))

    def feat(self, deter: torch.Tensor, stoch: torch.Tensor) -> torch.Tensor:
        return torch.cat([deter, stoch.reshape(stoch.shape[0], -1)], dim=-1)

    def actor_logits(self, feat: torch.Tensor) -> list[torch.Tensor]:
        return [head(feat) for head in self.actor]


@register_agent("dreamer")
class DreamerAgent(Agent):
    Params = DreamerParams

    def __init__(
        self,
        observation_space: gym.Space,
        action_space: gym.Space,
        config: dict[str, Any] | None = None,
        seed: int = 0,
    ) -> None:
        super().__init__(observation_space, action_space, config, seed)
        if not isinstance(action_space, gym.spaces.MultiDiscrete):
            msg = "DreamerAgent requires MultiDiscrete combat actions"
            raise TypeError(msg)
        torch.manual_seed(seed)
        torch.set_num_threads(1)
        self.device = torch.device("cuda:0" if torch.cuda.is_available() else "cpu")
        n_obs = int(observation_space.shape[0])
        params = DreamerParams.from_mapping(self.config)
        hidden = params.hidden
        self.nets = DreamerNets(n_obs, params).to(self.device)
        feat = params.deter + params.stoch * params.classes
        self.slow_critic = mlp([feat, hidden, params.bins]).to(self.device)
        self.slow_critic.load_state_dict(self.nets.critic.state_dict())
        model_params = [
            *self.nets.encoder.parameters(),
            *self.nets.rssm.parameters(),
            *self.nets.decoder.parameters(),
            *self.nets.reward.parameters(),
            *self.nets.cont.parameters(),
        ]
        self.model_opt = torch.optim.Adam(model_params, lr=params.learning_rate)
        self.actor_opt = torch.optim.Adam(self.nets.actor.parameters(), lr=params.actor_lr)
        self.critic_opt = torch.optim.Adam(self.nets.critic.parameters(), lr=params.critic_lr)
        self._model_params = model_params
        self._actor_params = list(self.nets.actor.parameters())
        self._critic_params = list(self.nets.critic.parameters())
        gen_device = self.device.type
        self.generator = torch.Generator(device=gen_device).manual_seed(seed)
        self._rng = np.random.RandomState(seed)
        self.replay = Replay(int(self.config["replay_size"]))
        self._carry: dict[int, _Carry] = {}
        self._need_first: dict[int, bool] = {}
        self._since_train = 0
        self._seen = 0

    def reset_episode(self) -> None:
        self._carry = {}
        self._need_first = {}

    def _blank_carry(self) -> _Carry:
        deter, stoch = self.nets.rssm.initial(1, self.device)
        action = torch.zeros(1, int(sum(ACTION_HEAD_SIZES)), device=self.device)
        return _Carry(deter[0], stoch[0], action[0], first=True)

    def _carry_for(self, env_id: int) -> _Carry:
        if env_id not in self._carry:
            self._carry[env_id] = self._blank_carry()
        return self._carry[env_id]

    def _observe_latent(
        self, obs: torch.Tensor, carry: _Carry, *, explore: bool
    ) -> tuple[_Carry, torch.Tensor]:
        embed = self.nets.encoder(symlog(obs))
        deter0 = torch.zeros_like(carry.deter) if carry.first else carry.deter
        stoch0 = torch.zeros_like(carry.stoch) if carry.first else carry.stoch
        action0 = torch.zeros_like(carry.action) if carry.first else carry.action
        deter = self.nets.rssm.img_step(
            deter0.unsqueeze(0), stoch0.unsqueeze(0), action0.unsqueeze(0)
        )[0]
        logits = self.nets.rssm.post_logits(deter.unsqueeze(0), embed.unsqueeze(0))
        stoch = self._sample_stoch(logits, explore=explore)[0]
        feat = self.nets.feat(deter.unsqueeze(0), stoch.unsqueeze(0))[0]
        return _Carry(deter, stoch, carry.action, first=False), feat

    def _sample_stoch(self, logits: torch.Tensor, *, explore: bool) -> torch.Tensor:
        probs = unimix_probs(logits, float(self.config["unimix"]))
        if explore:
            flat = probs.reshape(-1, probs.shape[-1])
            index = torch.multinomial(flat, 1, generator=self.generator).reshape(probs.shape[:-1])
        else:
            index = probs.argmax(dim=-1)
        one = functional.one_hot(index, probs.shape[-1]).float()
        return one + probs - probs.detach()

    def _mask_action(self, action: np.ndarray, obs: np.ndarray) -> np.ndarray:
        masked = np.array(action, dtype=np.int64, copy=True)
        if bool(in_workshop_obs(obs)):
            masked[:SHOP_HEAD_INDEX] = 0
        else:
            masked[SHOP_HEAD_INDEX] = 0
        if masked[_FIRE_INDEX] != FIRE_ON:
            masked[_AIM_BIN_INDEX] = 0
            masked[_AIM_RADIUS_INDEX] = 0
        return masked

    def _sample_action(self, feat: torch.Tensor, *, explore: bool) -> torch.Tensor:
        logits = self.nets.actor_logits(feat)
        choices = []
        for logit in logits:
            if explore:
                choice = torch.multinomial(
                    functional.softmax(logit, dim=-1), 1, generator=self.generator
                )
            else:
                choice = logit.argmax(dim=-1, keepdim=True)
            choices.append(choice)
        return torch.cat(choices, dim=-1)

    def act(self, obs: np.ndarray, *, explore: bool = True) -> np.ndarray:
        return self.act_batch(obs[None, :], explore=explore)[0]

    def act_batch(
        self,
        observations: np.ndarray,
        env_ids: np.ndarray | None = None,
        *,
        explore: bool = True,
    ) -> np.ndarray:
        batch = observations[None, :] if observations.ndim == 1 else observations
        ids = (
            np.zeros(len(batch), dtype=np.int64)
            if env_ids is None
            else np.asarray(env_ids, dtype=np.int64)
        )
        actions = []
        with torch.no_grad():
            for row, env_id in enumerate(ids):
                obs = torch.as_tensor(batch[row], dtype=torch.float32, device=self.device)
                carry, feat = self._observe_latent(
                    obs, self._carry_for(int(env_id)), explore=explore
                )
                action = self._sample_action(feat.unsqueeze(0), explore=explore)[0]
                masked = self._mask_action(action.cpu().numpy(), batch[row])
                carry.action = action_one_hot(
                    torch.as_tensor(masked, dtype=torch.int64, device=self.device)
                )
                self._carry[int(env_id)] = carry
                actions.append(masked)
        return np.stack(actions)

    def observe(self, transition: Transition) -> None:
        env_id = transition.env_id
        first = self._need_first.get(env_id, True)
        action = np.asarray(transition.action, dtype=np.int64)
        self.replay.add(
            env_id,
            _Step(
                obs=np.asarray(transition.obs, dtype=np.float32),
                action=action,
                reward=float(transition.reward),
                cont=0.0 if transition.terminated else 1.0,
                first=first,
            ),
        )
        self._need_first[env_id] = bool(transition.done)
        self._since_train += 1
        self._seen += 1
        if transition.done:
            self._carry.pop(env_id, None)

    def ready_to_update(self) -> bool:
        return (
            self._seen >= int(self.config["prefill"])
            and self.replay.ready(int(self.config["batch_length"]))
            and self._since_train >= int(self.config["train_every"])
        )

    def _batch_tensors(
        self, windows: list[list[_Step]]
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor]:
        obs = torch.as_tensor(
            np.stack([[step.obs for step in window] for window in windows]),
            dtype=torch.float32,
            device=self.device,
        )
        act = torch.as_tensor(
            np.stack([[step.action for step in window] for window in windows]),
            dtype=torch.int64,
            device=self.device,
        )
        reward = torch.as_tensor(
            [[step.reward for step in window] for window in windows],
            dtype=torch.float32,
            device=self.device,
        )
        cont = torch.as_tensor(
            [[step.cont for step in window] for window in windows],
            dtype=torch.float32,
            device=self.device,
        )
        first = torch.as_tensor(
            [[step.first for step in window] for window in windows],
            dtype=torch.bool,
            device=self.device,
        )
        return obs, act, reward, cont, first

    def _world_roll(
        self,
        obs: torch.Tensor,
        act: torch.Tensor,
        first: torch.Tensor,
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor]:
        batch, length, _ = obs.shape
        deter, stoch = self.nets.rssm.initial(batch, obs.device)
        action = torch.zeros(batch, int(sum(ACTION_HEAD_SIZES)), device=obs.device)
        posts = []
        priors = []
        feats = []
        for t in range(length):
            reset = first[:, t]
            deter = torch.where(reset[:, None], torch.zeros_like(deter), deter)
            stoch = torch.where(reset[:, None, None], torch.zeros_like(stoch), stoch)
            action = torch.where(reset[:, None], torch.zeros_like(action), action)
            deter = self.nets.rssm.img_step(deter, stoch, action)
            embed = self.nets.encoder(symlog(obs[:, t]))
            prior_logits = self.nets.rssm.prior_logits(deter)
            post_logits = self.nets.rssm.post_logits(deter, embed)
            stoch = self._sample_stoch(post_logits, explore=True)
            action = action_one_hot(act[:, t])
            posts.append(unimix_probs(post_logits, float(self.config["unimix"])))
            priors.append(unimix_probs(prior_logits, float(self.config["unimix"])))
            feats.append(self.nets.feat(deter, stoch))
        return (
            torch.stack(feats, dim=1),
            torch.stack(posts, dim=1),
            torch.stack(priors, dim=1),
            deter,
        )

    def _model_loss(
        self,
        batch: tuple[torch.Tensor, torch.Tensor, torch.Tensor],
        rolled: tuple[torch.Tensor, torch.Tensor, torch.Tensor],
    ) -> tuple[torch.Tensor, dict[str, float]]:
        obs, reward, cont = batch
        feat, post, prior = rolled
        recon = self.nets.decoder(feat)
        obs_loss = (recon - symlog(obs)).pow(2).mean()
        reward_logits = self.nets.reward(feat)
        reward_target = two_hot(symlog(reward), self.nets.bins)
        reward_logp = functional.log_softmax(reward_logits, dim=-1)
        reward_loss = -(reward_target * reward_logp).sum(-1).mean()
        cont_logit = self.nets.cont(feat).squeeze(-1)
        cont_loss = functional.binary_cross_entropy_with_logits(cont_logit, cont)
        dyn = categorical_kl(post.detach(), prior).mean()
        rep = categorical_kl(post, prior.detach()).mean()
        free = float(self.config["free_nats"])
        dyn = dyn.clamp(min=free)
        rep = rep.clamp(min=free)
        kl = float(self.config["kl_dyn"]) * dyn + float(self.config["kl_rep"]) * rep
        loss = obs_loss + reward_loss + cont_loss + kl
        metrics = {
            "obs_loss": float(obs_loss.item()),
            "reward_loss": float(reward_loss.item()),
            "cont_loss": float(cont_loss.item()),
            "kl": float(kl.item()),
        }
        return loss, metrics

    def _imagine(
        self, deter: torch.Tensor, stoch: torch.Tensor
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor]:
        horizon = int(self.config["horizon"])
        feats = []
        actions = []
        log_probs = []
        entropies = []
        for _ in range(horizon):
            feat = self.nets.feat(deter, stoch)
            logits = self.nets.actor_logits(feat)
            sampled = []
            log_prob = feat.new_zeros(feat.shape[0])
            entropy = feat.new_zeros(feat.shape[0])
            for logit in logits:
                dist = torch.distributions.Categorical(logits=logit, validate_args=False)
                choice = dist.sample()
                sampled.append(choice)
                log_prob = log_prob + dist.log_prob(choice)
                entropy = entropy + dist.entropy()
            action = torch.stack(sampled, dim=-1)
            deter = self.nets.rssm.img_step(deter, stoch, action_one_hot(action))
            prior_logits = self.nets.rssm.prior_logits(deter)
            stoch = self._sample_stoch(prior_logits, explore=True)
            feats.append(self.nets.feat(deter, stoch))
            actions.append(action)
            log_probs.append(log_prob)
            entropies.append(entropy)
        return (
            torch.stack(feats, dim=0),
            torch.stack(actions, dim=0),
            torch.stack(log_probs, dim=0),
            torch.stack(entropies, dim=0),
            deter,
        )

    def _critic_value(self, feat: torch.Tensor, *, slow: bool) -> torch.Tensor:
        logits = self.slow_critic(feat) if slow else self.nets.critic(feat)
        return symexp(two_hot_decode(logits, self.nets.bins))

    def _actor_critic(
        self, start_feat: torch.Tensor
    ) -> tuple[torch.Tensor, torch.Tensor, dict[str, float]]:
        deter = start_feat[:, : self.nets.rssm.deter]
        stoch_flat = start_feat[:, self.nets.rssm.deter :]
        stoch = stoch_flat.reshape(
            start_feat.shape[0], self.nets.rssm.stoch, self.nets.rssm.classes
        )
        feat, _action, log_prob, entropy, _ = self._imagine(deter, stoch)
        with torch.no_grad():
            reward = symexp(two_hot_decode(self.nets.reward(feat), self.nets.bins))
            cont = torch.sigmoid(self.nets.cont(feat).squeeze(-1))
            value = self._critic_value(feat, slow=True)
            ret = lambda_return(
                reward,
                value,
                cont,
                float(self.config["gamma"]),
                float(self.config["gae_lambda"]),
            )
            flat = ret.reshape(-1)
            scale = torch.quantile(flat, _PERCENT_HI) - torch.quantile(flat, _PERCENT_LO)
            scale = scale.clamp(min=_SCALE_EPS)
            advantage = (ret - value) / scale
        weighted = log_prob * advantage.detach() + float(self.config["entropy"]) * entropy
        actor_loss = -weighted.mean()
        critic_logits = self.nets.critic(feat.detach())
        critic_target = two_hot(symlog(ret.detach()), self.nets.bins)
        critic_logp = functional.log_softmax(critic_logits, dim=-1)
        critic_loss = -(critic_target * critic_logp).sum(-1).mean()
        metrics = {
            "actor_loss": float(actor_loss.item()),
            "critic_loss": float(critic_loss.item()),
            "entropy": float(entropy.mean().item()),
            "imag_return": float(ret.mean().item()),
        }
        return actor_loss, critic_loss, metrics

    def _train_once(self) -> dict[str, float]:
        windows = self.replay.sample(
            int(self.config["batch_size"]), int(self.config["batch_length"]), self._rng
        )
        obs, act, reward, cont, first = self._batch_tensors(windows)
        feat, post, prior, _ = self._world_roll(obs, act, first)
        model_loss, metrics = self._model_loss((obs, reward, cont), (feat, post, prior))
        self.model_opt.zero_grad()
        model_loss.backward()
        adaptive_clip(self._model_params, float(self.config["agc"]))
        nn.utils.clip_grad_norm_(self._model_params, float(self.config["max_grad_norm"]))
        self.model_opt.step()
        start = feat.detach().reshape(-1, feat.shape[-1])
        actor_loss, critic_loss, ac_metrics = self._actor_critic(start)
        self.actor_opt.zero_grad()
        actor_loss.backward()
        adaptive_clip(self._actor_params, float(self.config["agc"]))
        nn.utils.clip_grad_norm_(self._actor_params, float(self.config["max_grad_norm"]))
        self.actor_opt.step()
        self.critic_opt.zero_grad()
        critic_loss.backward()
        adaptive_clip(self._critic_params, float(self.config["agc"]))
        nn.utils.clip_grad_norm_(self._critic_params, float(self.config["max_grad_norm"]))
        self.critic_opt.step()
        tau = float(self.config["slow_critic"])
        with torch.no_grad():
            for slow, fast in zip(
                self.slow_critic.parameters(), self.nets.critic.parameters(), strict=True
            ):
                slow.mul_(1.0 - tau).add_(fast, alpha=tau)
        metrics.update(ac_metrics)
        metrics["batch_steps"] = float(obs.shape[0] * obs.shape[1])
        return metrics

    def update(self) -> dict[str, float]:
        self._since_train = 0
        metrics: dict[str, float] = {}
        for _ in range(int(self.config["train_steps"])):
            metrics = self._train_once()
        metrics["replay"] = float(self.replay.size)
        metrics["lr"] = float(self.config["learning_rate"])
        metrics["device"] = float(self.device.type == "cuda")
        return metrics

    def save_weights(self, directory: Path) -> None:
        torch.save(
            {
                "nets": self.nets.state_dict(),
                "slow_critic": self.slow_critic.state_dict(),
                "model_opt": self.model_opt.state_dict(),
                "actor_opt": self.actor_opt.state_dict(),
                "critic_opt": self.critic_opt.state_dict(),
            },
            Path(directory) / WEIGHTS_FILE,
        )

    def load_weights(self, directory: Path) -> None:
        state = torch.load(
            Path(directory) / WEIGHTS_FILE, map_location=self.device, weights_only=True
        )
        self.nets.load_state_dict(state["nets"])
        self.slow_critic.load_state_dict(state["slow_critic"])
        self.model_opt.load_state_dict(state["model_opt"])
        self.actor_opt.load_state_dict(state["actor_opt"])
        self.critic_opt.load_state_dict(state["critic_opt"])
