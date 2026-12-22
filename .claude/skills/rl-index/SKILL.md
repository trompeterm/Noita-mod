---
name: rl-index
description: >
  Grounds learner, reward, observation, action, exploration, and curriculum
  changes in the technique index: what exists, the situation it was shown in,
  and Sutton & Barto (2e) reasoning. Use when training, tuning PPO, changing
  rewards, shaping, discount, GAE, critics, observations, actions, exploration,
  curriculum, or when the user mentions Sutton, index, PPO, or a named method.
---

# RL index

Read [docs/index/README.md](../../../docs/index/README.md) and [docs/index/sutton.md](../../../docs/index/sutton.md). Then open only the page for the change:

| Change | Page |
| --- | --- |
| Algorithm, PPO knobs, Q vs PG | [methods.md](../../../docs/index/methods.md) |
| Reward, shaping, γ, timeout | [reward.md](../../../docs/index/reward.md) |
| Critic, GAE, privilege, aux | [critic.md](../../../docs/index/critic.md) |
| Packet, grids, entities, ids | [state.md](../../../docs/index/state.md) |
| Heads, lockstep, mask, repeat | [action.md](../../../docs/index/action.md) |
| Entropy, RND, HER, ε | [exploration.md](../../../docs/index/exploration.md) |
| Rooms, resets, evaluate | [curriculum.md](../../../docs/index/curriculum.md) |

Bibliography: [sources.md](../../../docs/index/sources.md). Event names: [agents.md](../../../agents.md). Amounts stay in the Lua that file names.

## What to write before a change

1. **Technique** — name + citation from the index (not a synonym invented here).
2. **Situation** — the setting it was measured in (Atari pixels, Procgen levels, MuJoCo, goal-conditioned Fetch, lockstep discrete, …) and whether this tree matches that setting.
3. **Sutton** — which of: reward hypothesis, GPI, MC vs TD vs λ, on- vs off-policy, deadly triad, Markov observation, exploring starts, options. One or two sentences.
4. **Here** — the current fact in this repo (`PpoAgent` clip/GAE, Lua `agent_reward`, lockstep, packet fields). Do not describe a future architecture as if it were present.

Then the experiment skill’s hypothesis is one sentence that predicts a named column of `episodes.csv`.

## Facts vs opinions

The index has no Take / Leave / should. Do not add them. If two techniques both fit the situation, name both and the measurement that would distinguish them. Do not filter the catalog down to a preferred paper.

If the situation does not match (HER without off-policy goal-conditioned replay; V-trace without actor lag; pixel JEPA on a structured packet), say that. The mismatch is the fact.

## Do not

- Change reward amounts in Python.
- Treat `return` as success when `reason` says the proxy was farmed ([reward.md](../../../docs/index/reward.md)).
- Call a timeout a terminal without checking truncation bootstrap ([reward.md](../../../docs/index/reward.md) § Terminal vs truncated).
- Put critic-only fields on the actor and call it a privileged critic ([critic.md](../../../docs/index/critic.md)).
