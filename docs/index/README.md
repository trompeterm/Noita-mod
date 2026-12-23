# Technique index

Facts: what exists, the situation it was shown in, and how Sutton & Barto (2e) frames it. Not a survey of taste. A named change cites a row here.

Game laws stay in [agents.md](../../agents.md). Amounts stay in the Lua that file names.

## How to reason

Read [sutton.md](sutton.md) before changing a learner, a reward, an observation, an action, or an episode rule. The book’s spine is:

1. The agent maximizes expected return of the scalar the environment emits. If the policy is doing the wrong thing, the signal is the wrong MDP ([reward.md](reward.md)).
2. Almost every algorithm is generalized policy iteration: evaluate, then improve ([methods.md](methods.md)).
3. Monte Carlo uses complete returns (unbiased, high variance, needs episode end). TD bootstraps (biased, lower variance, works online). n-step and λ interpolate. GAE is that interpolation with a learned baseline ([critic.md](critic.md)).
4. Function approximation + bootstrapping + off-policy together is the deadly triad. Drop one to stay stable, or use a method that was shown to survive it.
5. On-policy methods train on the current π. Off-policy methods train on another μ. Parallel lockstep actors that share weights after every update are on-policy. Actors that lag a central learner are not, unless a correction (V-trace, clipped IS) is in the update.
6. Timeouts are not deaths. Truncation bootstraps; termination does not ([reward.md](reward.md) § Terminal vs truncated).

A claim names the technique, the situation it was measured in, and the column of `episodes.csv` that would move. One seed is a debug run.

## How to read this

| Page | Holds |
| --- | --- |
| [sutton.md](sutton.md) | Definitions and reasoning rules from the book |
| [methods.md](methods.md) | Control algorithms (PG, PPO, Q, SAC, world models, planning) |
| [reward.md](reward.md) | Reward hypothesis, shaping, discount, terminals |
| [critic.md](critic.md) | Value estimation, GAE, privileged critics, auxiliary losses |
| [state.md](state.md) | Observations: grids, entities, ids, memory |
| [action.md](action.md) | Action spaces, lockstep, factoring, masking, macros |
| [exploration.md](exploration.md) | ε-greedy, entropy, bonuses, hindsight |
| [curriculum.md](curriculum.md) | Level pools, resets, checkpoints, metrics |
| [sources.md](sources.md) | Bibliography |

## This tree today

| Seam | Fact |
| --- | --- |
| Packet | `AgentPacket` v7, `src/noita_rl/spaces.py` / `game/mod/files/agent/agent.lua` |
| Obs | `sensor_vector`: body including `x/512` `y/512`, wallet gold, fly, air, wand/spells, entity slots, ray distances + materials, depth, `shop_legal`, mines 13×13 live occupancy |
| Actions | `MultiDiscrete` combat heads + workshop atoms, `action_repeat = 4` |
| Timing | File lockstep: `FileChannel` ↔ `NoitaAgent.exchange`. `GamePool` runs games that do not wait for each other. Fast mode skips draw / real-time waits. |
| Learner | `PpoAgent`: clipped PPO, GAE(λ), combat encoder, combat / workshop value MLPs |
| Rewards | Scalar from Lua `NoitaRules.agent_reward`. Python does not re-score. |
| Rooms | Mines only. Reset restarts Noita and waits for a live spawn. Editor overlay still 32×20 |

## Technique map

| Technique | Page | Shown in |
| --- | --- | --- |
| Reward as the goal | [sutton](sutton.md), [reward](reward.md) | Sutton 3.2; chess piece-taking counterexample |
| Potential-based shaping | [reward](reward.md) | Ng, Harada, Russell 1999; policy invariance iff Φ form |
| Truncation vs termination | [reward](reward.md) | Pardo et al. 2018; Gymnasium `terminated`/`truncated` |
| Discount γ | [reward](reward.md) | Sutton 3.3–3.4; continuing vs episodic |
| REINFORCE | [methods](methods.md) | Sutton 13.3; complete-return PG |
| Actor–critic / GAE | [methods](methods.md), [critic](critic.md) | Sutton 13.5; Schulman et al. 2016 |
| PPO clip | [methods](methods.md) | Schulman et al. 2017; Engstrom 2020; Huang 2022; Andrychowicz 2020 |
| TRPO | [methods](methods.md) | Schulman et al. 2015; KL-constrained PG |
| DQN / Rainbow | [methods](methods.md) | Mnih 2015; Hessel 2018; discrete off-policy pixels |
| PQN | [methods](methods.md) | Gallici et al. 2025; LayerNorm Q, vectorized, no target/replay |
| SAC | [methods](methods.md) | Haarnoja et al. 2018; continuous max-ent |
| IMPALA / V-trace | [methods](methods.md) | Espeholt et al. 2018; lagged actors |
| Dyna | [methods](methods.md) | Sutton 8; planning on a learned/tabular model |
| DreamerV3 | [methods](methods.md) | Hafner et al. 2023/2025; latent imagination |
| Privileged critic | [critic](critic.md) | Pinto et al. 2017; Raileanu 2026 shared-actors paper |
| Auxiliary readout | [critic](critic.md) | Jaderberg UNREAL 2016; PokéWorld 2026 |
| Frozen encoder then PPO | [critic](critic.md) | Multimodal JEPA Pokémon Red 2026 |
| SimBa MLP | [critic](critic.md) | Lee et al. 2025; RSNorm + residual + LN, Craftax PPO |
| Egocentric tiles | [state](state.md) | Mario WRAM reservoir 2026; ORCA 2026 |
| Discrete cell class | [state](state.md) | CA world-model failures 2026; Claws RAM 2026 |
| Content-table ids | [state](state.md) | AlphaDefect / SpireNet STS2 2026 |
| Action factorization | [action](action.md) | Tang et al. 2026; Huang MultiDiscrete |
| Invalid-action mask | [action](action.md) | Huang & Ontañón 2020 |
| Frame skip / action repeat | [action](action.md) | Mnih 2015; Machado 2018; Sutton options |
| Lockstep vs real-time | [action](action.md) | RoPlay, AutoPILOT, JoyTwin 2026 |
| ε-greedy / softmax / UCB | [exploration](exploration.md) | Sutton 2 |
| Entropy bonus | [exploration](exploration.md) | Mnih A3C; mixed evidence in Andrychowicz 2020 |
| RND | [exploration](exploration.md) | Burda et al. 2018; Montezuma |
| NGU / Agent57 | [exploration](exploration.md) | Badia 2020; Atari-57, Pitfall, UVFA over `β` |
| RE3 | [exploration](exploration.md) | Seo 2021; random-encoder k-NN entropy, A2C MiniGrid |
| Pseudo-counts | [exploration](exploration.md) | Bellemare 2016 CTS; Ostrovski 2017 PixelCNN |
| HER | [exploration](exploration.md) | Andrychowicz et al. 2017; goal-conditioned off-policy |
| Own elite trajectories | [exploration](exploration.md) | Oh et al. 2018 SIL situation; this tree mixes campaign-path lives into PPO |
| Hierarchical achievements | [exploration](exploration.md) | Hafner Crafter 2021; Moon et al. 2023 distillation (aux not in this tree) |
| Level-pool size | [curriculum](curriculum.md) | Cobbe Procgen 2019/2020; Stack More Levels 2026 |
| Failure-state reset | [curriculum](curriculum.md) | Zero-Search STS2; AlphaDefect; CoGrow |
| Options / macros | [action](action.md) | Sutton, Precup, Singh 1999; Bacon option-critic 2017 |
