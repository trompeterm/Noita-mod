# Control methods

Each row is a family that exists, the situation it was measured in, and the Sutton handle. Implementation knobs that were shown to move the number are listed as facts, not as a recipe to copy blindly into a different MDP.

## Policy gradient, tabular-to-deep

### REINFORCE

Source: Sutton 13.3; Williams 1992.

**Is.** On-policy Monte Carlo policy gradient: \(\theta \leftarrow \theta + \alpha G_t \nabla \log \pi(A_t \mid S_t, \theta)\). Optional baseline \(b(S_t)\).

**Works when.** Episodes terminate so \(G_t\) is defined; returns are not so long that variance swamps the signal. Classic control, short bandits, small MDPs. Does not learn from a truncation without treating it as terminal.

**Sutton.** Unbiased (given \(\pi\)) because the target is the actual return. No bootstrapping, so not in the deadly triad. High variance is the cost of that unbiasedness.

**Here.** Not a registered agent. The previous `ReinforceAgent` path is gone; `PpoAgent` is the learner.

### Actor–critic

Source: Sutton 13.5.

**Is.** Policy (actor) plus a learned \(V\) or \(Q\) (critic) used as the PG baseline / advantage. The critic bootstraps.

**Works when.** Partial episodes, continuing tasks, or long horizons where waiting for \(G_t\) is too slow. Introduces critic bias. A3C (Mnih et al. 2016, [arXiv:1602.01783](https://arxiv.org/abs/1602.01783)) is the async multi-actor version, measured on Atari and continuous control; it added an entropy bonus on the actor.

**Sutton.** GPI with a parameterized policy. Bias–variance sits on how the critic estimates \(q_\pi\) (TD(0) vs n-step vs λ).

### GAE

Source: Schulman, Moritz, Levine, Jordan, Abbeel, ICLR 2016, [arXiv:1506.02438](https://arxiv.org/abs/1506.02438).

**Is.** \(\hat{A}_t^{\text{GAE}(\gamma,\lambda)} = \sum_{l=0}^{\infty} (\gamma\lambda)^l \delta_{t+l}\) with \(\delta_t = r_t + \gamma V(s_{t+1}) - V(s_t)\). \(\lambda=0\) is TD(0) advantage; \(\lambda=1\) is the MC advantage (with a \(V\) baseline).

**Works when.** A critic exists. Schulman reported \(\lambda \in [0.9, 0.99]\) on MuJoCo. Andrychowicz et al. 2020 found GAE beat n-step returns on their MuJoCo suite. Huang 2022 notes `returns = advantages + values` is the TD(λ) value target used in `openai/baselines` `ppo2`.

**Sutton.** This is λ-return advantage estimation (ch. 12) with a learned baseline. Same interpolation as TD(λ).

**Here.** `PpoAgent._gae`, `gae_lambda = 0.95`, `gamma = 0.995`. Workshop steps use a separate \(\gamma\).

### TRPO

Source: Schulman et al. 2015, [arXiv:1502.05477](https://arxiv.org/abs/1502.05477).

**Is.** Policy update constrained by a KL trust region, solved with conjugate gradient / Fisher-vector products.

**Works when.** Continuous control where a large PG step collapses the policy. Heavier than PPO. Engstrom et al. 2020: once code-level optimizations are equalized, TRPO and PPO’s clip are close on the MuJoCo tasks they ran.

**Sutton.** A practical way to keep the new \(\pi\) near the sampling \(\pi\), i.e. to stay in the region where a first-order PG is valid.

### PPO

Source: Schulman et al. 2017, [arXiv:1707.06347](https://arxiv.org/abs/1707.06347).

**Is.** On-policy actor–critic. Collect a batch from the current \(\pi_{\text{old}}\), then several epochs of SGD on the clipped surrogate

\[L^{\text{CLIP}} = \mathbb{E}_t[\min(r_t(\theta)\hat{A}_t,\; \mathrm{clip}(r_t, 1-\varepsilon, 1+\varepsilon)\hat{A}_t)]\]

with \(r_t = \pi_\theta(a_t|s_t)/\pi_{\text{old}}(a_t|s_t)\), plus a value loss and usually an entropy bonus. \(\varepsilon\) is typically 0.1 or 0.2.

**Works when.**

- Discrete or continuous actions, parallel vectorized envs, structured or pixel obs. Measured on MuJoCo locomotion and Atari (Schulman 2017); Procgen (Cobbe 2020); Craftax (Matthews 2024 / SimBa 2025).
- Andrychowicz et al. 2020, [arXiv:2006.05990](https://arxiv.org/abs/2006.05990): on five MuJoCo tasks, PPO’s loss beat vanilla PG, V-trace, AWR, V-MPO in 4/5 environments. Clip \(\varepsilon\) around 0.2–0.3; they start at 0.25. Adam \(\beta_1=0.9\), lr \(3\times10^{-4}\) as a default. Separate studies: entropy bonus did **not** help those continuous tasks.
- Engstrom, Ilyas et al. 2020, [arXiv:2005.12729](https://arxiv.org/abs/2005.12729): much of published PPO-vs-TRPO gap on MuJoCo is code-level (value clip, reward scaling, obs norm, orthogonal init, grad clip 0.5, tanh, Adam anneal), not the clip operator alone.
- Huang et al. 2022, [37 implementation details](https://iclr-blog-track.github.io/2022/03/25/ppo-implementation-details/): the `openai/baselines` `ppo2` (ea25b9e) checklist. Core: vectorized N×M rollout (not episode-sized batches), GAE with bootstrap at non-terminals, minibatch shuffle, per-minibatch advantage norm, clip, optional value clip, entropy, global grad clip 0.5, orthogonal init, Adam \(\epsilon=10^{-5}\). Value clip: Engstrom found no gain; Andrychowicz found it hurt. Shared vs separate actor/critic MLPs: Huang measured separate nets better on classic control.
- MultiDiscrete: `ppo2` sums log-probs across heads (Huang detail). Independent heads ignore intra-action dependence; see [action.md](action.md).
- Sample efficiency: on-policy. A step is used for a few epochs then discarded. Off-policy Q methods reuse steps; world models reuse imagined steps.

**Sutton.** On-policy GPI with a parameterized softmax (or Gaussian) policy, λ-advantage critic, and a trust-region *incentive* (the clip is not a hard KL constraint; Engstrom measured ratios leaving the band). Avoids the deadly triad by staying (near) on-policy. Multiple epochs on one batch are mild off-policy; the clip is the attempted correction.

**Here.** `PpoAgent`: clip 0.2, 4 epochs, `num_steps` 128, minibatch 256, grad clip 0.5, entropy 0.01, tanh encoder, separate value MLPs (combat / workshop). Running obs RMS + clip, value-loss clip, epoch-mean `target_kl=0.015` early stop on **live** rows only (elite mix stays in the clipped loss), Adam LR anneal. PPO `logratio` is clamped to \(\pm 20\) before `exp`. No orthogonal init, no reward running-std.

## Action-value / off-policy discrete

### Q-learning, DQN

Source: Watkins 1989; Mnih et al. 2015, [Nature](https://www.nature.com/articles/nature14236), [arXiv:1312.5602](https://arxiv.org/abs/1312.5602).

**Is.** Off-policy TD on \(q\): target \(r + \gamma \max_{a'} Q(s',a')\). DQN: CNN on pixels, replay buffer, frozen target net, \(\varepsilon\)-greedy, Atari frame skip 4.

**Works when.** Discrete actions, a replayable MDP, pixel or compact state. Mnih: 49 Atari games, one architecture. Instability without replay+target is the triad showing up. Reward clipping to \([-1,1]\) was used to share hyperparameters across games (changes the MDP; PopArt is the alternative).

**Sutton.** Q-learning is ch. 6.5. FA + bootstrap + off-policy is ch. 11. Replay decorrelates; the target net slows the bootstrap target.

### Rainbow

Source: Hessel et al. 2018, [arXiv:1710.02298](https://arxiv.org/abs/1710.02298).

**Is.** DQN + double Q + prioritized replay + dueling + multi-step + distributional (C51) + noisy nets.

**Works when.** Discrete Atari-like. Ablations in the paper: distributional and prioritized replay were large pieces; noisy nets helped exploration. Not a continuous-action method.

### PQN (pure Q, parallel)

Source: Gallici et al., ICLR 2025, [Simplifying Deep Temporal Difference Learning](https://arxiv.org/abs/2407.04811).

**Is.** Online Q-learning with LayerNorm (and \(\ell_2\) as needed), n-step or λ-returns, vectorized parallel rollouts. No replay buffer, no target network.

**Works when.** They report competitiveness with Rainbow on Atari, PPO-RNN on Craftax, QMix on Smax, and large wall-time gains vs classical DQN. Theory: LayerNorm can yield convergent TD without target/replay even off-policy. Situation is *parallel vectorized* sampling, not a single slow env.

**Sutton.** An attempt to keep Q-learning (off-policy TD) while dropping two of DQN’s triad mitigations and replacing them with normalization + on-policy-like parallel data.

## Continuous off-policy

### SAC

Source: Haarnoja et al. 2018, [arXiv:1801.01290](https://arxiv.org/abs/1801.01290).

**Is.** Off-policy actor–critic that maximizes \( \mathbb{E}[R] + \alpha H(\pi) \). Stochastic actor, two Q nets, replay.

**Works when.** Continuous action spaces (MuJoCo, robotics). Not the usual tool for a 7-way MultiDiscrete button set. Max-ent is a different objective than the reward hypothesis’s plain \(\mathbb{E}[G]\) unless \(\alpha \to 0\).

**Sutton.** Off-policy actor–critic plus an entropy term in \(J\). Softmax policies already exist in ch. 13; SAC makes entropy part of the optimum.

## Distributed on-policy-ish

### IMPALA / V-trace

Source: Espeholt et al. 2018, [arXiv:1802.01561](https://arxiv.org/abs/1802.01561).

**Is.** Many actors, one learner. Actors send trajectories; the learner is several updates ahead. V-trace: truncated IS weights \(\rho_t = \min(\bar\rho, \pi/\mu)\), \(c_t = \min(\bar c, \pi/\mu)\) on the n-step value target. On-policy (\(\pi=\mu\), \(\bar c \ge 1\)) V-trace reduces to n-step TD.

**Works when.** Actor lag is real (distributed, GPU learner, slow env processes). DeepMind measured DMLab-30 and Atari at high throughput. Andrychowicz 2020: *on* fully on-policy MuJoCo with no lag, V-trace as a *loss* underperformed PPO clip.

**Sutton.** Off-policy TD with truncated IS (ch. 5, 7, 11). Truncation bounds variance at the cost of a biased fixed point (the paper states this).

**Here.** Lockstep vector env, shared weights, update when every env has `num_steps`. No actor lag, so V-trace is not the situation. If learners and games were split across Rosie nodes with stale weights, it would be.

## Planning and world models

### Dyna-Q

Source: Sutton ch. 8.

**Is.** Real transition updates plus extra updates on simulated transitions from a model.

**Works when.** The model is accurate in the region the policy visits (tabular Dyna on small grids). A wrong model plans the wrong MDP.

### DreamerV3

Source: Hafner et al. 2023/2025, [arXiv:2301.04104](https://arxiv.org/abs/2301.04104), Nature 2025.

**Is.** RSSM world model on replay; actor–critic trained on imagined latent rollouts of horizon \(T=16\) with λ-returns, \(\gamma=0.997\), symlog scaling. Acting is the actor, not tree search.

**Works when.** They report one hyperparameter set across 150+ tasks (Atari, Procgen, DMLab, continuous control, Crafter, Minecraft). Sample-efficient relative to PPO on many of those. Requires a learnable latent dynamics; cellular-automata / falling-sand next-cell prediction is a different inductive bias ([state.md](state.md)).

**Sutton.** Dyna with a neural model and actor–critic in imagined state. The critic still estimates \(v_\pi\); the model is extra environment.

### Model-predictive / search

MuZero (Schrittwieser et al. 2020), AlphaZero (Silver et al. 2018): planning with a learned or known model at decision time. Shown in board games and Atari (MuZero). Cost is search budget per action. Not used in this tree; lockstep would stall the game for the search.

## Situations, compressed

| Situation | Families that were shown there |
| --- | --- |
| Discrete buttons, parallel lockstep envs, on-policy | PPO, A2C/A3C, PQN |
| Discrete, off-policy replay, pixels | DQN, Rainbow |
| Continuous torque/velocity | PPO, TRPO, SAC, Dreamer |
| Actor lag / many machines | IMPALA + V-trace |
| Accurate tabular model | Dyna |
| Cheap latent imagination | DreamerV3 |
| Factored MultiDiscrete | PPO with independent or autoregressive heads |
| Need a stochastic optimum | SAC, entropy-regularized PG; softmax policies |
