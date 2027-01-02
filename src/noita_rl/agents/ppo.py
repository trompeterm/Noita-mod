from dataclasses import dataclass, replace
from itertools import pairwise
from pathlib import Path
from typing import TYPE_CHECKING, Any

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
    COMBAT_HEADS,
    FIRE_ON,
    GAMMA_WORKSHOP,
    MOVE_IDLE,
    MOVE_LEFT,
    MOVE_RIGHT,
    SHOP_HEAD_INDEX,
    in_workshop_obs,
)
from noita_rl.spaces import (
    ENEMY_FEATURES,
    ENEMY_SLOTS,
    ENEMY_START,
    GOLD_SLOTS,
    GOLD_START,
    ITEM_FEATURES,
    ITEM_SLOTS,
    ITEM_START,
    MAP_PATCH,
    MAP_START,
    PREFIX_SIZE,
    RAY_START,
    SHOT_FEATURES,
    SHOT_SLOTS,
    SHOT_START,
)

if TYPE_CHECKING:
    from collections.abc import Sequence

WEIGHTS_FILE = "weights.pt"
_MEMORY_SPAN = 32
_LEARN_THREADS = 4
_ADV_EPS = 1e-8
_VAR_EPS = 1e-8
_RMS_EPS = 1e-2
_OBS_CLIP = 10.0
_AIM_BIN_INDEX = 2
_AIM_RADIUS_INDEX = 3
_AIM_BINS = ACTION_HEAD_SIZES[_AIM_BIN_INDEX]
_BLOCKED = -1e8
_FIRE_INDEX = 4
_RARE_HEADS = (5, 6)
_KEEP_BIAS = 4.0
_SKILL_INDEX = {skill.value: index for index, skill in enumerate(SKILLS)}
_MAX_DIFFICULTY = 3.0
_TARGET_KL_MULT = 1.5
_COUNT_BIN = 64.0
_LIQUID = 0.5
_HEALTH_INDEX = 2
_DEPTH_INDEX = 14
_AHEAD_MOVES = (8, 32, 64)
_AHEAD_BIAS = -4.0
_AHEAD_SPREAD = 1e-3
_AHEAD_NAMES = [f"{name}_{n}" for name in ("lost", "dealt", "depth") for n in _AHEAD_MOVES]
_SLOT_KINDS = 4
_HEAD_NAMES = ("move", "vertical", "aim", "reach", "fire", "alt", "wand")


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
    chunks: list[np.ndarray]
    starts: torch.Tensor | None
    goals: torch.Tensor
    known: torch.Tensor
    route: torch.Tensor

    def recall(self, picked: np.ndarray) -> tuple[torch.Tensor, list[int]] | None:
        if self.starts is None:
            return None
        return self.starts[picked], [len(self.chunks[k]) for k in picked]


def outlook(steps: list[Transition]) -> tuple[np.ndarray, np.ndarray]:
    count = len(steps)
    start = np.arange(count)
    ends = np.empty(count, dtype=np.int64)
    died = np.zeros(count, dtype=bool)
    end, dead = count, False
    for t in reversed(range(count)):
        if steps[t].done:
            end, dead = t + 1, steps[t].terminated
        ends[t], died[t] = end, dead
    before = np.asarray([step.obs[[_HEALTH_INDEX, _DEPTH_INDEX]] for step in steps])
    after = np.asarray([step.next_obs[[_HEALTH_INDEX, _DEPTH_INDEX]] for step in steps])
    dealt = [
        0.0 if step.done else later.info["own_damage"] - step.info["own_damage"]
        for step, later in pairwise(steps)
    ]
    dealt.append(0.0)
    hurt = np.maximum(before[:, 0] - after[:, 0], 0.0)
    lost, hits = (np.concatenate([[0.0], np.cumsum(x)]) for x in (hurt, dealt))
    stops = [np.minimum(start + moves, ends) for moves in _AHEAD_MOVES]
    goals = [lost[stop] - lost[:-1] for stop in stops]
    goals += [hits[stop] - hits[:-1] for stop in stops]
    goals += [after[stop - 1, 1] - before[:, 1] for stop in stops]
    known = [died | (start + moves <= ends) for moves in _AHEAD_MOVES] * 3
    return np.clip(np.stack(goals, axis=1), 0.0, 1.0), np.stack(known, axis=1)


def mlp(sizes: list[int]) -> nn.Sequential:
    layers: list[nn.Module] = []
    for i in range(len(sizes) - 1):
        layers.append(nn.Linear(sizes[i], sizes[i + 1]))
        if i < len(sizes) - 2:
            layers.append(nn.Tanh())
    return nn.Sequential(*layers)


def _mean_present(encoder: nn.Sequential, slots: torch.Tensor) -> torch.Tensor:
    present = slots[:, :, 2] > 0
    rows = present.nonzero()[:, 0]
    encoded = encoder(slots[present])
    total = encoded.new_zeros(len(slots), encoded.shape[1]).index_add(0, rows, encoded)
    return total / present.sum(dim=1, keepdim=True).clamp(min=1)


def _attend_present(
    encoder: nn.Sequential, query: torch.Tensor, slots: torch.Tensor
) -> torch.Tensor:
    present = slots[:, :, 2] > 0
    encoded = query.new_zeros(*present.shape, query.shape[1])
    encoded[present] = encoder(slots[present])
    scores = (encoded @ query[:, :, None])[:, :, 0] / query.shape[1] ** 0.5
    weights = torch.softmax(scores.masked_fill(~present, _BLOCKED), dim=1)
    return (weights[:, None] @ encoded)[:, 0]


def _slot_queries(hidden: int) -> nn.ModuleList:
    queries = nn.ModuleList([nn.Linear(hidden, hidden) for _ in range(_SLOT_KINDS)])
    for weights in queries.parameters():
        nn.init.zeros_(weights)
    return queries


def _enemies(obs: torch.Tensor) -> torch.Tensor:
    return obs[:, ENEMY_START:GOLD_START].reshape(-1, ENEMY_SLOTS, ENEMY_FEATURES)


def aim_blocked(obs: torch.Tensor) -> torch.Tensor:
    enemies = _enemies(obs)
    in_sight = enemies[:, :, 4] > 0
    nearest = (in_sight * torch.arange(ENEMY_SLOTS, 0, -1)).argmax(dim=1)
    target = enemies[torch.arange(len(enemies)), nearest]
    aim = torch.round(torch.atan2(target[:, 1], target[:, 0]) * _AIM_BINS / (2 * torch.pi))
    half = _AIM_BINS // 2
    turn = (torch.arange(_AIM_BINS) - aim[:, None] + half) % _AIM_BINS - half
    return in_sight.any(dim=1, keepdim=True) & (turn.abs() > 1)


def _map_planes(obs: torch.Tensor) -> torch.Tensor:
    cells = obs[:, MAP_START:].reshape(-1, 1, MAP_PATCH, MAP_PATCH)
    return torch.cat([cells == 1.0, cells == _LIQUID], dim=1).float()


def _map_net(hidden: int) -> nn.Sequential:
    net = nn.Sequential(
        nn.Conv2d(2, 16, 4, stride=4),
        nn.Tanh(),
        nn.Conv2d(16, 32, 3, stride=2),
        nn.Tanh(),
        nn.Flatten(),
        nn.Linear(288, hidden),
    )
    nn.init.zeros_(net[-1].weight)
    nn.init.zeros_(net[-1].bias)
    return net


class CombatEncoder(nn.Module):
    def __init__(self, hidden: int) -> None:
        super().__init__()
        self.body = mlp([PREFIX_SIZE, hidden, hidden])
        self.enemy = mlp([ENEMY_FEATURES, hidden, hidden])
        self.gold = mlp([3, hidden, hidden])
        self.shot = mlp([SHOT_FEATURES, hidden, hidden])
        self.item = mlp([ITEM_FEATURES, hidden, hidden])
        self.terrain = mlp([MAP_START - RAY_START, hidden, hidden])
        self.fuse = mlp([hidden * 6, hidden, hidden])
        self.map: nn.Sequential | None = None
        self.queries: nn.ModuleList | None = None

    def forward(self, obs: torch.Tensor) -> torch.Tensor:
        squeezed = obs.ndim == 1
        if squeezed:
            obs = obs.unsqueeze(0)
        body = self.body(obs[:, :PREFIX_SIZE])
        enemies = _enemies(obs)
        golds = obs[:, GOLD_START:SHOT_START].reshape(obs.shape[0], GOLD_SLOTS, 3)
        shots = obs[:, SHOT_START:ITEM_START].reshape(obs.shape[0], SHOT_SLOTS, SHOT_FEATURES)
        items = obs[:, ITEM_START:RAY_START].reshape(obs.shape[0], ITEM_SLOTS, ITEM_FEATURES)
        rays = obs[:, RAY_START:MAP_START]
        encoders = (self.enemy, self.gold, self.shot, self.item)
        kinds = zip(encoders, (enemies, golds, shots, items), strict=True)
        if self.queries is None:
            pooled = [_mean_present(encoder, slots) for encoder, slots in kinds]
        else:
            pooled = [
                _attend_present(encoder, query(body), slots)
                for (encoder, slots), query in zip(kinds, self.queries, strict=True)
            ]
        parts = [body, *pooled, self.terrain(rays)]
        fused = self.fuse(torch.cat(parts, dim=-1)) + self.map(_map_planes(obs))
        return fused[0] if squeezed else fused


def _one_hot(expert: torch.Tensor, count: int) -> torch.Tensor:
    return nn.functional.one_hot(expert + 1, count + 1)[:, 1:].float()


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
        for index in _RARE_HEADS:
            nn.init.constant_(self.heads[index].bias[0], _KEEP_BIAS)
        self.memory = nn.GRU(hidden, hidden) if self.config["memory"] else None
        critic_size = n_obs + 2 + (hidden if self.memory is not None else 0)
        self.skill_critic = bool(self.config["skill_critic"])
        if self.skill_critic:
            self.value_combat = mlp([critic_size, hidden, hidden])
            self.skill_heads = nn.ModuleList([nn.Linear(hidden, 1) for _ in SKILLS])
        else:
            self.value_combat = mlp([critic_size, hidden, hidden, 1])
            self.skill_heads = None
        self.value_workshop = mlp([critic_size, hidden, hidden, 1])
        params = [
            *self.encoder.parameters(),
            *self.heads.parameters(),
            *self.value_combat.parameters(),
            *self.value_workshop.parameters(),
        ]
        if self.skill_heads is not None:
            params.extend(self.skill_heads.parameters())
        if self.memory is not None:
            params.extend(self.memory.parameters())
        self.foresight = (
            nn.Linear(hidden, len(_AHEAD_NAMES)) if self.config["foresight"] > 0 else None
        )
        if self.foresight is not None:
            nn.init.zeros_(self.foresight.weight)
            nn.init.constant_(self.foresight.bias, _AHEAD_BIAS)
            params.extend(self.foresight.parameters())
        self.encoder.map = _map_net(hidden)
        params.extend(self.encoder.map.parameters())
        if self.config["attention"]:
            self.encoder.queries = _slot_queries(hidden)
            params.extend(self.encoder.queries.parameters())
        params.extend(self._add_experts(hidden, seed))
        self._learnable = params
        self.optimizer = torch.optim.Adam(params, lr=self.config["learning_rate"])
        self.generator = torch.Generator().manual_seed(seed)
        self._np_rng = np.random.RandomState(seed)
        self._rollout: dict[int, list[Transition]] = {}
        self._visits: dict[int, int] = {}
        self._recalled: dict[int, tuple[torch.Tensor, torch.Tensor]] = {}
        self._rms = _Rms(n_obs)

    def _add_experts(self, hidden: int, seed: int) -> list[nn.Parameter]:
        params: list[nn.Parameter] = []
        self.experts = self.router = None
        count = int(self.config["experts"])
        if count > 0:
            sizes = [hidden, int(self.config["expert_width"]), hidden]
            self.experts = nn.ModuleList([mlp(sizes) for _ in range(count)])
            for expert in self.experts:
                nn.init.zeros_(expert[-1].weight)
                nn.init.zeros_(expert[-1].bias)
            params.extend(self.experts.parameters())
        if count > 1:
            self.router = nn.Linear(hidden + count, count)
            nn.init.zeros_(self.router.weight)
            nn.init.zeros_(self.router.bias)
            params.extend(self.router.parameters())
        self._router_rng = torch.Generator().manual_seed(seed + 1)
        self._routes: dict[int, tuple[int, int, bool]] = {}
        self._age: dict[int, int] = {}
        self._own: dict[int, list[int]] = {}
        self.controls: dict[int, int] = {}
        self.knocked: set[int] = set()
        self.shuffled = False
        return params

    def _remember(
        self, hidden: torch.Tensor, starts: torch.Tensor, lengths: list[int]
    ) -> torch.Tensor:
        padded = nn.utils.rnn.pad_sequence(torch.split(hidden, lengths))
        output, _ = self.memory(padded, starts[None])
        kept = torch.arange(len(padded))[:, None] < torch.as_tensor(lengths)
        return output.transpose(0, 1)[kept.T]

    def _hidden(
        self, obs: torch.Tensor, recall: tuple[torch.Tensor, list[int]] | None
    ) -> torch.Tensor:
        hidden = self.encoder(obs)
        if self.memory is not None:
            hidden = hidden + self._remember(hidden, *recall)
        return hidden

    def _foresight_loss(
        self, hidden: torch.Tensor, goals: torch.Tensor, known: torch.Tensor
    ) -> torch.Tensor:
        if self.foresight is None or not known.any():
            return torch.zeros(())
        guess = self.foresight(hidden)[known]
        return nn.functional.binary_cross_entropy_with_logits(guess, goals[known])

    def _logits(self, hidden: torch.Tensor, obs: torch.Tensor) -> list[torch.Tensor]:
        logits = [head(hidden) for head in self.heads]
        logits[_AIM_BIN_INDEX] = logits[_AIM_BIN_INDEX].masked_fill(aim_blocked(obs), _BLOCKED)
        return logits

    def _normalize(self, obs: np.ndarray, *, update: bool) -> torch.Tensor:
        if update:
            self._rms.update(obs)
        scaled = self._rms.normalize(obs)
        scaled[:, ENEMY_START:RAY_START] = obs[:, ENEMY_START:RAY_START]
        scaled[:, MAP_START:] = obs[:, MAP_START:]
        return self.torch.as_tensor(scaled, dtype=self.torch.float32)

    def _sample_heads(
        self,
        logits: list[torch.Tensor],
        workshop: np.ndarray,
        *,
        explore: bool,
    ) -> np.ndarray:
        torch = self.torch
        if explore:
            choices = [
                torch.multinomial(torch.softmax(logit, dim=-1), 1, generator=self.generator)
                for logit in logits
            ]
        else:
            choices = [torch.argmax(logit, dim=-1, keepdim=True) for logit in logits]
        actions = torch.cat(choices, dim=1).numpy()
        actions[workshop, :SHOP_HEAD_INDEX] = 0
        actions[~workshop, SHOP_HEAD_INDEX] = 0
        no_aim = actions[:, _FIRE_INDEX] != FIRE_ON
        actions[no_aim, _AIM_BIN_INDEX] = 0
        actions[no_aim, _AIM_RADIUS_INDEX] = 0
        return actions

    def _recall(self, hidden: torch.Tensor, env_ids: "Sequence[int]") -> torch.Tensor:
        blank = torch.zeros(hidden.shape[1])
        starts = torch.stack([self._recalled.get(e, (blank, blank))[1] for e in env_ids])
        recalled = self._remember(hidden, starts, [1] * len(starts))
        self._recalled.update(zip(env_ids, zip(starts, recalled, strict=True), strict=True))
        return recalled

    def _router_logits(self, hidden: torch.Tensor, previous: torch.Tensor) -> torch.Tensor:
        return self.router(torch.cat([hidden, _one_hot(previous, len(self.experts))], dim=1))

    def _with_expert(self, hidden: torch.Tensor, expert: torch.Tensor) -> torch.Tensor:
        out = torch.stack([net(hidden) for net in self.experts], dim=1)
        return out[torch.arange(len(hidden)), expert]

    def _stand_in(self, env_id: int, own: int) -> int:
        # test only: when the router switches, a draw from its own choices in this life so far
        past = self._own.setdefault(env_id, [])
        switched = not past or past[-1] != own
        past.append(own)
        if not switched:
            return self.controls[env_id]
        return past[int(torch.randint(len(past), (1,), generator=self._router_rng))]

    def _route(
        self, hidden: torch.Tensor, env_ids: "Sequence[int]", *, explore: bool
    ) -> torch.Tensor:
        hold = int(self.config["expert_hold"])
        last = torch.as_tensor([self._routes.get(e, (-1, -1, True))[1] for e in env_ids])
        picked = torch.zeros(len(last), dtype=torch.int64)
        if self.router is not None:
            logits = self._router_logits(hidden, last)
            if explore:
                shares = torch.softmax(logits, dim=-1)
                picked = torch.multinomial(shares, 1, generator=self._router_rng)[:, 0]
            else:
                picked = logits.argmax(dim=-1)
        for row, env_id in enumerate(env_ids):
            age = self._age.get(env_id, hold)
            chose = age >= hold
            own = int(picked[row]) if chose else int(last[row])
            self._age[env_id] = 1 if chose else age + 1
            self._routes[env_id] = (int(last[row]), own, chose)
            self.controls[env_id] = self._stand_in(env_id, own) if self.shuffled else own
            picked[row] = self.controls[env_id]
        return picked

    def _steer(
        self, hidden: torch.Tensor, env_ids: "Sequence[int]", *, explore: bool
    ) -> torch.Tensor:
        expert = self._route(hidden, env_ids, explore=explore)
        kept = torch.as_tensor([int(k) not in self.knocked for k in expert])
        return hidden + self._with_expert(hidden, expert) * kept[:, None]

    def _steered(
        self, hidden: torch.Tensor, route: torch.Tensor
    ) -> tuple[torch.Tensor, torch.Tensor | None]:
        if self.experts is None:
            return hidden, None
        steered = hidden + self._with_expert(hidden, route[:, 1])
        if self.router is None:
            return steered, None
        return steered, torch.log_softmax(self._router_logits(hidden, route[:, 0]), dim=-1)

    def _evaluate(
        self,
        hidden: torch.Tensor,
        obs: torch.Tensor,
        act: torch.Tensor,
        workshops: torch.Tensor,
        route: torch.Tensor,
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor | None]:
        steered, router = self._steered(hidden, route)
        log_probs, entropies = self._log_probs(self._logits(steered, obs), act, workshops)
        if router is not None:
            chose = route[:, 2].bool()
            picked = router.gather(1, route[:, 1:2])[:, 0]
            spread = -(router.exp() * router).sum(dim=-1)
            log_probs = log_probs + torch.where(chose, picked, torch.zeros_like(picked))
            entropies = entropies + torch.where(chose, spread, torch.zeros_like(spread))
        return log_probs, entropies, router

    def _router_loss(self, router: torch.Tensor, route: torch.Tensor) -> torch.Tensor:
        previous, chose = route[:, 0], route[:, 2].bool()
        if not chose.any():
            return torch.zeros(())
        shares = router.exp()
        stay = shares.gather(1, previous.clamp(min=0)[:, None])[:, 0]
        switch = torch.where(chose & (previous >= 0), 1.0 - stay, torch.zeros_like(stay)).mean()
        mean = shares[chose].mean(dim=0)
        uneven = (mean * (mean * len(mean)).clamp(min=_VAR_EPS).log()).sum()
        return self.config["switch_cost"] * switch + self.config["balance"] * uneven

    def _router_metrics(self, router: torch.Tensor, route: torch.Tensor) -> dict[str, float]:
        previous, expert = route[:, 0], route[:, 1]
        share = torch.bincount(expert, minlength=router.shape[1]).float() / len(expert)
        return {
            "router/entropy": float(-(router.exp() * router).sum(dim=-1).mean()),
            "router/switch": float(((expert != previous) & (previous >= 0)).float().mean()),
            "router/largest": float(share.max()),
            **{f"router/share_{index}": float(s) for index, s in enumerate(share)},
        }

    def _forget(self, env_id: int) -> None:
        for kept in (self._routes, self._age, self._own, self.controls):
            kept.pop(env_id, None)

    def start_episode(self) -> None:
        self._recalled.clear()
        for kept in (self._routes, self._age, self._own, self.controls):
            kept.clear()

    def act(
        self,
        obs: np.ndarray,
        *,
        explore: bool = True,
        env_ids: "Sequence[int] | None" = None,
        frozen: bool = False,
    ) -> np.ndarray:
        squeezed = obs.ndim == 1
        batch = obs[None, :] if squeezed else obs
        env_ids = env_ids or range(len(batch))
        with self.torch.no_grad():
            scaled = self._normalize(batch, update=explore and not frozen)
            hidden = self.encoder(scaled)
            if self.memory is not None:
                hidden = hidden + self._recall(hidden, env_ids)
            if self.experts is not None:
                hidden = self._steer(hidden, env_ids, explore=explore)
            logits = self._logits(hidden, scaled)
            actions = self._sample_heads(logits, in_workshop_obs(batch), explore=explore)
        return actions[0] if squeezed else actions

    def act_batch(self, observations: np.ndarray, env_ids: "Sequence[int]") -> np.ndarray:
        return np.asarray(self.act(observations, explore=True, env_ids=env_ids))

    def observe(self, transition: Transition) -> None:
        coef = float(self.config["count_coef"])
        if coef > 0:
            key = _count_key(transition.info)
            n = self._visits.get(key, 0)
            transition = replace(transition, reward=transition.reward + coef / (n + 1) ** 0.5)
            self._visits[key] = n + 1
        if self.memory is not None:
            transition.info["memory"] = self._recalled[transition.env_id]
            if transition.done:
                del self._recalled[transition.env_id]
        if self.experts is not None:
            transition.info["expert"] = self._routes[transition.env_id]
            if transition.done:
                self._forget(transition.env_id)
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

    def _extras(self, infos: list[dict[str, Any]]) -> torch.Tensor:
        extra = torch.as_tensor([self._extra_tuple(info) for info in infos], dtype=torch.float32)
        if self.memory is None:
            return extra
        return torch.cat([extra, torch.stack([info["memory"][1] for info in infos])], dim=1)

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

    def _recall_next(self, obs: torch.Tensor, before: torch.Tensor) -> torch.Tensor:
        with torch.no_grad():
            return self._remember(self.encoder(obs), before[None], [1])[0]

    def _value_at(self, obs: np.ndarray, info: dict[str, Any]) -> float:
        torch = self.torch
        batch = self._normalize(obs[None, :], update=False)
        if self.memory is not None:
            before = info["memory"][1]
            info = {**info, "memory": (before, self._recall_next(batch, before))}
        extra = self._extras([info])
        workshops = torch.as_tensor([bool(info.get("in_workshop", False))])
        skills = self._skill_ids([info])
        return float(self._values(batch, extra, workshops, skills)[0])

    def _log_probs(
        self, logits: list[torch.Tensor], act: torch.Tensor, workshops: torch.Tensor
    ) -> tuple[torch.Tensor, torch.Tensor]:
        log_probs = torch.zeros(act.shape[0])
        entropies = torch.zeros(act.shape[0])
        fire_on = act[:, 4] == 1
        for index, logit in enumerate(logits):
            dist = torch.distributions.Categorical(logits=logit, validate_args=False)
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
        extra = self._extras([t.info for t in steps])
        shopping = [bool(t.info.get("in_workshop", False)) for t in steps]
        ws = torch.as_tensor(shopping)
        skills = self._skill_ids([t.info for t in steps])
        with torch.no_grad():
            values = self._values(obs, extra, ws, skills).tolist()
            last = steps[-1]
            bootstrap = 0.0 if last.terminated else self._value_at(last.next_obs, last.info)
            trunc_boot = {
                t: self._value_at(step.next_obs, step.info)
                for t, step in enumerate(steps)
                if step.truncated
            }
        advantages: list[float] = []
        returns: list[float] = []
        gae = 0.0
        next_v = bootstrap
        for t in reversed(range(len(steps))):
            step = steps[t]
            gamma = GAMMA_WORKSHOP if shopping[t] else combat_gamma
            if step.terminated:
                boot = 0.0
                mask = 0.0
            elif step.truncated:
                boot = trunc_boot[t]
                mask = 0.0
            else:
                boot = next_v
                mask = 1.0
            delta = step.reward + gamma * boot - values[t]
            gae = delta + gamma * lam * mask * gae
            advantages.insert(0, gae)
            returns.insert(0, gae + values[t])
            next_v = values[t]
        return advantages, returns

    def _take_windows(self) -> list[list[Transition]]:
        windows = [self._rollout[env_id] for env_id in sorted(self._rollout)]
        self._rollout = {}
        return windows

    def _chunks(
        self, windows: list[list[Transition]]
    ) -> tuple[list[np.ndarray], torch.Tensor | None]:
        steps = [step for window in windows for step in window]
        if self.memory is None:
            return list(np.arange(len(steps))[:, None]), None
        chunks: list[list[int]] = []
        for index, step in enumerate(steps):
            previous = steps[index - 1]
            follows = index and previous.env_id == step.env_id and not previous.done
            if follows and len(chunks[-1]) < _MEMORY_SPAN:
                chunks[-1].append(index)
            else:
                chunks.append([index])
        starts = torch.stack([steps[chunk[0]].info["memory"][0] for chunk in chunks])
        return [np.asarray(chunk) for chunk in chunks], starts

    def _flatten(self, windows: list[list[Transition]]) -> _Batch:
        observations, actions, advantages, returns, workshops, infos = (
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
                infos.append(step.info)
        adv_t = torch.as_tensor(advantages, dtype=torch.float32)
        if len(adv_t) > 1:
            adv_t = (adv_t - adv_t.mean()) / (adv_t.std() + _ADV_EPS)
        raw = np.asarray(observations)
        obs = self._normalize(raw, update=False)
        act = torch.as_tensor(np.asarray(actions), dtype=torch.int64)
        ws = torch.as_tensor(workshops)
        extra_t = self._extras(infos)
        skills = self._skill_ids(infos)
        chunks, starts = self._chunks(windows)
        route = torch.zeros((len(infos), 3), dtype=torch.int64)
        if self.experts is not None:
            route = torch.as_tensor([info["expert"] for info in infos], dtype=torch.int64)
        ahead = [outlook(window) for window in windows] if self.foresight is not None else []
        blank = np.zeros((len(observations), 0))
        batch = _Batch(
            obs=obs,
            act=act,
            adv=adv_t,
            ret=torch.as_tensor(returns, dtype=torch.float32),
            extra=extra_t,
            ws=ws,
            skills=skills,
            old_log=torch.empty(0),
            old_val=torch.empty(0),
            chunks=chunks,
            starts=starts,
            goals=torch.as_tensor(
                np.concatenate([a[0] for a in ahead] or [blank]), dtype=torch.float32
            ),
            known=torch.as_tensor(np.concatenate([a[1] for a in ahead] or [blank]) > 0),
            route=route,
        )
        with torch.no_grad():
            hidden = self._hidden(obs, batch.recall(np.arange(len(chunks))))
            batch.old_log, _, _ = self._evaluate(hidden, obs, act, ws, route)
            batch.old_val = self._values(obs, extra_t, ws, skills)
        return batch

    def _set_lr(self) -> float:
        base = float(self.config["learning_rate"])
        if self.horizon <= 0:
            lr = base
        else:
            done = (self.steps_done - self.start_step) / (self.horizon - self.start_step)
            frac = max(0.0, 1.0 - done)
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
        order = np.arange(len(batch.chunks))
        self._np_rng.shuffle(order)
        if self.memory is not None:
            minibatch = max(1, minibatch // _MEMORY_SPAN)
        for start in range(0, len(order), minibatch):
            picked = order[start : start + minibatch]
            mb = np.concatenate([batch.chunks[k] for k in picked])
            hidden = self._hidden(batch.obs[mb], batch.recall(picked))
            log_probs, entropies, router = self._evaluate(
                hidden, batch.obs[mb], batch.act[mb], batch.ws[mb], batch.route[mb]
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
                + self.config["foresight"]
                * self._foresight_loss(hidden, batch.goals[mb], batch.known[mb])
            )
            if router is not None:
                loss = loss + self._router_loss(router, batch.route[mb])
            self.optimizer.zero_grad()
            loss.backward()
            nn.utils.clip_grad_norm_(self._learnable, float(self.config["max_grad_norm"]))
            self.optimizer.step()
            last_policy, last_value, last_entropy = policy_loss, value_loss, entropies.mean()
            clipfracs.append(float(((ratio - 1.0).abs() > clip).float().mean().item()))
            approx_kl = float(((ratio - 1.0) - logratio).mean().item())
            approx_kls.append(approx_kl)
            if approx_kl > _TARGET_KL_MULT * float(self.config["target_kl"]):
                return last_policy, last_value, last_entropy, clipfracs, approx_kls, True
        return last_policy, last_value, last_entropy, clipfracs, approx_kls, False

    def update(self) -> dict[str, float]:
        torch.set_num_threads(_LEARN_THREADS)
        try:
            return self._learn()
        finally:
            torch.set_num_threads(1)

    def _learn(self) -> dict[str, float]:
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
            recall = batch.recall(np.arange(len(batch.chunks)))
            hidden = self._hidden(batch.obs, recall)
            steered, router = self._steered(hidden, batch.route)
            logits = self._logits(steered, batch.obs)[:COMBAT_HEADS]
            routing = {} if router is None else self._router_metrics(router, batch.route)
            foresight = {}
            if self.foresight is not None:
                guesses = torch.sigmoid(self.foresight(hidden))
                for index, name in enumerate(_AHEAD_NAMES):
                    known = batch.known[:, index]
                    goal = batch.goals[known, index]
                    missed = ((guesses[known, index] - goal) ** 2).mean()
                    foresight[f"foresight/{name}"] = 1.0 - float(
                        missed / (goal.var(correction=0) + _AHEAD_SPREAD)
                    )
            spread = [
                float(self.torch.distributions.Categorical(logits=logit).entropy().mean())
                for logit in logits
            ]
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
            **foresight,
            **routing,
            **{f"entropy/{name}": e for name, e in zip(_HEAD_NAMES, spread, strict=True)},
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
        if self.memory is not None:
            state["memory"] = self.memory.state_dict()
        if self.foresight is not None:
            state["foresight"] = self.foresight.state_dict()
        if self.experts is not None:
            state["experts"] = self.experts.state_dict()
        if self.router is not None:
            state["router"] = self.router.state_dict()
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
        if self.memory is not None:
            self.memory.load_state_dict(state["memory"])
        if self.foresight is not None:
            self.foresight.load_state_dict(state["foresight"])
        if self.experts is not None and "experts" in state:
            self.experts.load_state_dict(state["experts"])
        if self.router is not None and "router" in state:
            self.router.load_state_dict(state["router"])
        if self.experts is None or "experts" in state:
            # a save without experts starts them at zero, with a new optimizer
            self.optimizer.load_state_dict(state["optimizer"])
        if "rms_mean" in state:
            self._rms.mean = state["rms_mean"].detach().cpu().numpy().astype(np.float64)
            self._rms.var = state["rms_var"].detach().cpu().numpy().astype(np.float64)
            self._rms.count = float(state["rms_count"].item())
