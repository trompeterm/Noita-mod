# Prediction: critics, GAE, privilege, auxiliary losses

The critic estimates \(v_\pi\) (or \(q_\pi\)) for GPI. The actor selects actions. They need not share inputs.

**Here.** `PpoAgent`: combat encoder → policy heads; value nets take `obs` plus extra `(depth, room_index or difficulty)`. Optional `skill_critic` multihead. Workshop has its own value MLP. GAE λ=0.95. Truncation bootstraps `V(s′)` from `next_obs` and `next_info`; termination does not.

## GAE and the value target

Covered as a method in [methods.md](methods.md). Facts that hit the critic specifically:

- Bootstrap at non-terminal next state; do not bootstrap at environmental terminal (Huang 2022; Sutton 6; Pardo 2018).
- `returns = advantages + values` is TD(λ).
- Per-minibatch advantage standardization is in `ppo2`; Andrychowicz 2020 measured little effect on MuJoCo.
- Value-loss clipping (PPO-style clip on \(V\)): Engstrom 2020 no gain; Andrychowicz 2020 a loss on their suite.
- PopArt (van Hasselt 2016) / RewClipped vs raw: scale of \(V\) moves with \(\pi\); Atari used clip, PopArt removes the need.

## Asymmetric / privileged critic

The policy gradient theorem needs \(q_\pi(s,a)\) or an advantage at the *state the actor conditions on*. A richer critic input is a lower-variance estimate of that return, not extra buttons for the actor.

### Simulator state for the critic, image for the actor

Source: Pinto, Andrychowicz, Welinder, Zaremba, Abbeel 2017, [arXiv:1710.06542](https://arxiv.org/abs/1710.06542).

**Is.** DDPG critic trained on full simulator state; actor trained on RGBD.

**Works when.** Training in sim with extra state that will not exist at deployment (robot camera-only). They report faster learning and sim-to-real with domain randomization, no real-world data. If the privileged bit is available at *act* time, putting it on the actor is just a richer obs, not this method.

### Shared actors, not shared critics

Source: [Shared Actors Need Not Share Critics](https://arxiv.org/abs/2608.26481) (2026).

**Is.** One policy across Procgen-style levels. A critic without a level index averages values that differ at similar observations. That average is unbiased in expectation and still produces sampled advantages that reinforce the wrong arm on easy levels and damp the right arm on hard ones. A critic-only environment index (multihead or conditional) raised unseen Procgen return ~40% in their experiments. The actor stayed shared.

**Works when.** Multi-level / multi-room parallel training, shared policy, different return scales or difficulties per identity. Identity on the *actor* lets it overfit the index (Cobbe overfitting facts, [curriculum.md](curriculum.md)).

**Sutton.** \(v_\pi(s)\) is a function of Markov state. If “which level” changes the return and is not in \(s\) for the critic, the critic approximates a mixture. GPI then improves \(\pi\) w.r.t. the mixture.

**Here.** Packet already has `room_index`, `objective`, `attempt`. `skill_critic` conditions value on skill; the encoder (actor) does not get a skill embedding. Extra critic inputs currently include depth and room fraction.

### Semi-privileged critics

Source: [SPC](https://arxiv.org/abs/2612.23433) (2026).

**Is.** Off-policy pixel RL. Critic (not actor) gets binary subtask rewards and text/attributes of task progress. Shortens the TD chain; progress features are quantities the critic would otherwise invent.

**Works when.** Long-horizon, critic bootstrapping through raw observations, extra progress that must not become a policy cheat code.

**Sutton.** Same as Pinto: critic estimates return; actor sees the deployed observation.

## Auxiliary losses on the representation

### UNREAL

Source: Jaderberg et al. 2016, [arXiv:1611.05397](https://arxiv.org/abs/1611.05397).

**Is.** A3C plus auxiliary RL: pixel control, feature control, reward prediction, value replay. Shared representation. They report large Atari and Labyrinth speedups.

**Works when.** A shared encoder, sparse or delayed extrinsic \(R\), extra signals that can be computed from the same stream (pixels, immediate reward). Auxiliar tasks are trained even when extrinsic reward is 0.

### Next-step register readout

Source: [PokéWorld](https://arxiv.org/abs/2612.07628) (2026).

**Is.** Recurrent hidden state plus a training-only head that predicts program-state registers. Storing a fact and using it are different; paired rollouts with the same screen and different history teach use.

**Works when.** Long-horizon memory (starter Pokémon, NPC flags) that the policy loss does not keep. Supervise with fields you already log. Drop the head at act time.

**Sutton.** If those registers are needed for the Markov property, they belong in \(S\) or in a sufficient memory of \(S\). An aux loss is a way to train that memory.

**Here.** `AgentPacket` already has hp, enemies_alive, materials, depth. No GRU/SSM.

## Pretraining then freeze

Source: [Multimodal JEPA on Pokémon Red](https://arxiv.org/abs/2612.24160) (2026).

**Is.** JEPA on offline rollouts (pixels + RAM), freeze, then PPO. Frozen beat DINOv3, random init, and *fine-tuning during PPO* (fine-tuning destroyed linear-probe structure). Random-policy diverse starts beat expert trajectories as pretrain data.

**Works when.** A pile of diverse saved observations exists; the bottleneck is representation, not the MDP definition. Expert-only pretrain overfit.

**Sutton.** Features (ch. 9) are part of FA. Updating them jointly with TD is allowed and can destroy them; freeze is a choice to keep the feature map in the on-policy GPI loop from moving.

## Architecture of \(V\) and \(\pi\)

### Separate vs shared trunks

Source: Huang 2022 `ppo2`; Andrychowicz 2020.

**Is.** Shared MLP then two heads, or two networks. Huang: separate outperformed shared on classic control (competing objectives). Atari CNNs usually share.

### SimBa

Source: Lee et al., ICLR 2025, [arXiv:2410.09754](https://arxiv.org/abs/2410.09754).

**Is.** Running-stat observation norm, residual FF blocks with pre-LN, post-LN, then linear actor/critic. Same architecture dropped into SAC, PPO, TD-MPC2.

**Works when.** Overparameterized MLPs on vector obs. PPO+SimBa vs MLP PPO on Craftax, 1024 envs, 1e9 steps: faster tool crafting and harder combat in their plots. RSNorm is observation whitening (Engstrom listed obs-norm as a PPO code-level). Residual+LN is the scaling piece.

**Sutton.** Linear FA wants well-scaled features (ch. 9). Running mean/var is a non-stationary feature transform; freeze the stats at eval if you need a fixed map.

**Here.** Tanh MLPs, hidden 128, no RSNorm, no residual, no LN. Combat encoder splits body / enemy / gold / terrain then fuses.

## Explained variance

A critic whose \(V\) tracks return will report high explained variance even if the return is a farmable proxy (depth-at-death, living cost). The metric does not certify that \(R\) is the intended goal ([reward.md](reward.md)).
