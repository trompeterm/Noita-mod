# Exploration

Without exploration, GPI’s policy improvement only considers actions the current \(\pi\) already takes. Sutton ch. 2 is the vocabulary; sequential MDPs add delayed credit.

## Stochastic policies (on-policy)

### ε-greedy

Source: Sutton 2.2, 5–6.

**Is.** Probability \(\varepsilon\) uniform over actions, else greedy.

**Works when.** Action-value methods (Q, Sarsa). Discrete sets. Decaying \(\varepsilon\) is common on Atari (DQN). Machado et al. 2018 sticky actions (\(\varsigma=0.25\) repeat previous) are *environment* stochasticity, not \(\varepsilon\); they stop deterministic memorization of ALE.

### Softmax / entropy bonus

Source: Sutton 2.8, 13.1 (softmax-in-preferences); Mnih et al. A3C 2016; PPO entropy term.

**Is.** \(\pi(a|s) \propto \exp(h(s,a))\). An entropy bonus \(+\beta H(\pi)\) in the PPO/A3C loss keeps \(\pi\) away from one-hot.

**Works when.** Policy-gradient methods. A3C reported it helped Atari. Andrychowicz et al. 2020 found **no** evidence it helped their MuJoCo suite. Cobbe, Klimov et al. 2019 ([arXiv:1812.02341](https://arxiv.org/abs/1812.02341)): raising PPO entropy *or* injecting env \(\varepsilon\) improved Procgen *generalization* more than weight decay / dropout. Situation is “overfit to a small level set,” not “sparse reward.”

**Sutton.** Softmax can put arbitrary mass on actions; \(\varepsilon\)-greedy cannot (except via \(\varepsilon\)). Entropy in the *objective* is a different \(J\) than plain expected return (compare SAC).

**Here.** `entropy_coef = 0.01`. Sampling is `Categorical` over unmasked heads.

### UCB / counts

Source: Sutton 2.7; Bellemare et al. 2016 unvisiting (CTS, [arXiv:1606.01868](https://arxiv.org/abs/1606.01868)).

**Is.** Bonus \(\propto 1/\sqrt{n(s,a)}\) or density-model surprise.

**Works when.** Tabular or a hash/CTS that makes “visit” meaningful. Bellemare et al. 2016 ([arXiv:1606.01868](https://arxiv.org/abs/1606.01868)): CTS pseudo-counts on 42×42 Atari, bonus `β / √(N̂+ε)`, Montezuma. Ostrovski et al. 2017 ([arXiv:1703.01310](https://arxiv.org/abs/1703.01310)): PixelCNN density instead of CTS. A packet coordinate (`y`, `depth`) is already tabular — the CTS/PixelCNN apparatus was for pixels. RND replaced density models for high-dim obs; it is not required for a 1-D `y` bin.

**Here.** `PpoAgent.count_coef` default 0; `configs/ppo_mines.toml` sets `0.05`. When set, `observe` adds `count_coef / √(n+1)` on `floor(max(0, y) / 64)` and increments a life-long table shared across vector envs. GAE sees `e_t + i_t`; `episodes.csv` `return` stays Lua `e_t`.

## Intrinsic rewards (change \(R\))

These add \(i_t\) to the environmental \(e_t\). The optimum of \(e+i\) is not in general the optimum of \(e\). Dual value heads (RND paper) let the critic split the two; the actor still trains on the sum unless you freeze or anneal \(i\).

### Prediction-error / ICM

Source: Pathak et al. 2017, [arXiv:1705.05363](https://arxiv.org/abs/1705.05363); Schmidhuber 1991.

**Is.** \(i_t =\) error of a forward (or inverse) model.

**Works when.** Sparse \(e_t\), deterministic enough dynamics. Fails on the noisy-TV problem: stochastic pixels are a perpetual error source (Burda et al. 2018 list this as aleatoric error).

### RND

Source: Burda, Edwards, Storkey, Klimov 2018, [arXiv:1810.12894](https://arxiv.org/abs/1810.12894).

**Is.** Fixed random target net \(f(o)\); predictor \(\hat f\) trained by MSE; \(i_t = \|\hat f(o) - f(o)\|^2\). Deterministic target, so TV noise is not rewarded.

**Works when.** Hard-exploration Atari (Montezuma’s Revenge, Venture). Combined with PPO, observation norm, and dual value heads, first method they report above average-human on Montezuma without demos. \(i_t\) is a function of observation novelty in the predictor’s feature space, not of “progress toward the designer’s goal.”

**Sutton.** A learned exploration bonus is a non-stationary extra \(R\). Not PBRS unless rewritten as \(\gamma\Phi(s')-\Phi(s)\).

### Never Give Up / Agent57

Source: Badia et al. 2020 NGU, [arXiv:2002.06038](https://arxiv.org/abs/2002.06038); Badia et al. 2020 Agent57, [ICML](https://proceedings.mlr.press/v119/badia20a.html).

**Is.** NGU: episodic k-NN novelty (fast, within-episode) times a slow RND-like life-long novelty, embeddings from an inverse-dynamics model, UVFA over several `β` mixes of `r^e + β r^i` on R2D2. Agent57 adds a meta-controller over `(β, γ)` so some actors explore and some exploit. First reported above-human on all 57 Atari games; NGU was first non-zero on Pitfall without demos.

**Works when.** Pixel Atari, recurrent off-policy Q, distributed actors. Dual timescales of novelty (episode vs life). This tree is on-policy PPO, structured packet, no UVFA, no R2D2. The fact that is portable: a single life-long RND bonus can go to zero in a small occupancy (the mines door) while an episodic k-NN still pays for revisiting that occupancy *inside* the episode.

**Sutton.** Intrinsic `r^i` is a different MDP unless `β→0`. A family of `β` is a family of MDPs sharing a net.

### RE3

Source: Seo, Lee, Abbeel, Shin, ICML 2021, [arXiv:2102.09430](https://arxiv.org/abs/2102.09430).

**Is.** `r^i = log(\|y − y^{kNN}\|_2 + 1)` with `y` from a *fixed random* encoder. `β` decays. Off-policy (RAD, Dreamer) and on-policy (A2C + a 10k buffer used only for k-NN, not for the policy update). MiniGrid DoorKey: A2C+RE3 beat A2C+RND/ICM.

**Works when.** You want a state-entropy bonus without training a predictor. On-policy: the buffer is for distances, not off-policy GPI. Structured `sensor_vector` is already low-dim; a random MLP is the paper’s encoder, not a requirement. Mismatch for HER-style relabel: none, this is not goal-conditioned.

### Go-Explore

Source: Ecoffet et al. 2021, [Nature](https://www.nature.com/articles/s41586-020-03166-8).

**Is.** Archive of states, return and then explore. Not a PG bonus.

**Works when.** Deterministic-or-resettable hard exploration (Montezuma, Pitfall). Needs a reliable return-to-state. Opposite of “on-policy from the live start only.”

## Hindsight (relabel, not bonus)

### HER

Source: Andrychowicz et al. 2017, [arXiv:1707.01217](https://arxiv.org/abs/1707.01217).

**Is.** Off-policy. Replay each trajectory under the original goal *and* under goals that were actually achieved (e.g. final state). Implicit curriculum.

**Works when.** Goal-conditioned MDPs, binary success, off-policy algorithm (DDPG/DQN/…). Fetch robotics. Dynamics must not depend on the goal (only the reward does). On-policy PPO cannot replay the same buttons under a different goal without an IS correction it does not have.

### Own high-return trajectories

Source: Oh, Guo, Singh, Lee, ICML 2018, self-imitation learning, [arXiv:1806.05635](https://arxiv.org/abs/1806.05635).

**Is.** Store the agent’s own past `(s,a,G)` and update when `G > V(s)` (SIL’s extra actor–critic loss). Situation: rare good lives on A2C/PPO, Atari and MuJoCo.

**Works when.** On-policy batches forget a rare success (one of many parallel envs). Not HER: no goal relabel. Not DQN replay of every transition. Not restore/Go-Explore.

**Sutton.** The PG samples \(\mu(s)\). Mixing a few past elite steps tilts \(\mu\) toward states that already paid (ch. 9), still near on-policy. Full SIL is off-policy GPI on that buffer (ch. 5 / 11).

**Here.** `PpoParams.elite_mix` default 0; `configs/ppo_mines.toml` sets `1`. `PpoAgent` keeps the finished life with the best Crafter-style achievement key `(path rank, unlock count, y)` and, each update, concatenates `elite_mix × num_steps` sampled steps onto the live PPO batch with Monte Carlo \(G_t - V(s)\). `target_kl` halt is the mean k1 on **live** rows; elite actions stay in the clip loss and do not abort the epoch. Mix is off until `enter_mines`. Path rank beats desert/collapsed-mines max y; among mines lives, wand/gold/flask unlocks beat empty depth. This is Oh’s situation, not the SIL loss, not e21’s copy of another run. Graph: [achievements.md](../noita/achievements.md). Crafter: Hafner 2021.

## Count buffers and failure restarts

Restarting from under-visited or failed states (curriculum papers) is exploration of *start-state distribution*, not of \(\pi(\cdot|s)\). See [curriculum.md](curriculum.md). Sutton: exploring starts (ch. 5.3) are the tabular version — every \((s,a)\) as a start, which is how MC control gets coverage.

## Situation table

| Problem | Techniques that were shown on it |
| --- | --- |
| Local credit, dense \(R\) | entropy 0.01, \(\varepsilon\), softmax |
| Overfit to few levels | more levels (Procgen); extra entropy or sticky actions |
| Sparse binary goal, goal-conditioned, off-policy | HER |
| Sparse, first-person, det. enough | RND, ICM, density bonuses, NGU, Agent57 |
| On-policy + compact obs, entropy of occupancy | RE3 (A2C MiniGrid); tabular `1/√n` on a packet bin |
| Return-to-state possible | Go-Explore, checkpoint restarts |
| Noisy / stochastic obs as error | not forward-model ICM; RND’s point |
| On-policy PPO, no goal relabel | entropy, start-state mix, level pool, RE3 buffer-for-kNN — not HER |
| Rare own success drowned in the vector batch | Oh 2018 SIL; this tree: one elite life by path achievement then unlock count then `y`, subsampled into PPO |
