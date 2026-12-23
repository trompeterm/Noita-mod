# Action: space, timing, macros

Sutton: \(A_t\) is what the agent can issue. Temporally extended actions are options (Sutton, Precup, Singh 1999; book ch. 17). The physics clock and the decision clock need not match.

**Here.** `MultiDiscrete` combat heads (move, vertical, aim_bin, aim_r, fire, alt, wand, shop). `action_repeat = 4` holds the set. `FileChannel` / `NoitaAgent.exchange`: the game writes the observation and waits for the matching action seq. Aim is polar heads, not `aim_left`/`aim_right`. Agent play keeps `ControlsComponent.enabled` false (e28 `enabled=true` froze spawn: the engine ate the buttons). Fire on a loadout `LIGHT_BULLET` wand calls `GameShootProjectile` and subtracts `AbilityComponent.mana`. Both starter wands carry `LIGHT_BULLET`. e29 Lua `BOMB` casts killed untrained lives in ~25 s; CAST still has no bomb entry.

## Lockstep vs wall-clock

If the environment waits, policy latency is not part of the MDP. If it does not wait, latency *is* the policy.

### Timestamped chunks (RoPlay)

Source: [RoPlay](https://arxiv.org/abs/2612.29176) (2026).

**Is.** Scene-graph imitation, not pixels. At 100 ms end-to-end latency, scheduling each sub-action by timestamp kept win rate. The same weights, acting when inference returns, won at most 12% of 1v1s against the timestamped copy.

**Works when.** Uncapped real-time control. Not the training situation if the game is paused for the channel.

### One-call-per-action vs inner controller (AutoPILOT, JoyTwin)

Source: [AutoPILOT](https://arxiv.org/abs/2611.28202), [JoyTwin](https://arxiv.org/abs/2612.07498) (2026).

**Is.** Foundation-model harnesses that emit one action per call dropped in real time even when they succeeded with the clock paused (VISTA 84% → 43% on GameWorld). AutoPILOT: a call starts a macro or closed-loop controller until a wake event. JoyTwin: slow planner writes subgoals while a fast executor keeps acting; they report lower inference cost because the expensive model is off the control tick.

**Works when.** Decision latency ≫ physics tick. The inner loop is the 60 Hz controller; the outer loop is GPI / search / a VLM.

**Sutton.** Options: the executor is \(\pi\) of the option; the wake event is \(\beta\).

**Here.** Lockstep training. `action_repeat` is the inner hold. Steps in logs are agent decisions, not wall time.

## Frame skip / action repeat

Source: Mnih et al. 2015; Machado et al. 2018 (ALE); Huang 2022 `MaxAndSkipEnv`.

**Is.** Repeat the primitive for \(k\) frames, sum rewards, observe every \(k\). Atari \(k=4\) (sometimes 5). Speeds learning because env step is cheaper than a forward pass; also a degenerate option of length \(k\).

**Works when.** Holding a button is the right time scale (Atari, many platformers). Misses single-frame timing. Sticky actions (\(\varsigma=0.25\)) on top inject extra hold noise in ALE.

**Here.** `action_repeat = 4`. Physics is 60 Hz; decision rate is 15 Hz if the channel is 1:1 with repeats.

## Factored / MultiDiscrete heads

### Independent heads (PPO `ppo2`)

Source: Huang 2022, MultiDiscrete detail; OpenAI Five / AlphaStar style.

**Is.** One Categorical per component; log-prob is the sum. Shared encoder.

**Works when.** Components are approximately independent given the state (move vs jump). Huang reproduces `ppo2` this way. Credit for a joint success is smeared across heads.

### Branching / mixing critic; autoregressive heads

Source: [Revisiting Action Factorization for Complex Action Spaces](https://arxiv.org/abs/2606.26574) (2026).

**Is.** Enumerating the joint explodes. Independent heads treat other heads as noise. Shared-encoder heads with a branching critic (VDN-PPO / PPO-MIX) assign per-head credit and beat other PPO factorizations in their suite. Autoregressive (fire | aim) wins when sub-actions depend. Example they name: strafing value does not depend on look direction; firing does. Native continuous SAC is strong and expensive.

**Works when.** Hybrid move × aim × fire. Joint Discrete(\(2^n\)) is the explosion they start from.

**Sutton.** The action in the PG theorem is the issued tuple. Factoring is a parameterization of \(\pi(a|s)\). Autoregressive \(\pi(a_1|s)\pi(a_2|s,a_1)\) is still a policy over the joint.

**Here.** Independent heads except aim is sampled after fire and inactive when fire is off. Post-sample zeroing of aim when fire is off remains in `act()`. When fire is on and slot-0 enemy hp > 0, `aim_bin` logits are masked to the three bins nearest `atan2(dy, dx)` (Huang mask at sample and log-prob).

## Invalid-action masking

Source: Huang & Ontañón 2020, [arXiv:2006.14171](https://arxiv.org/abs/2006.14171).

**Is.** Set invalid logits to \(-\infty\) (or a large negative), then softmax. They prove this is a state-dependent differentiable redefinition of \(\pi\), so the PG theorem still applies. Gradient on invalid logits is zero. Penalty-for-invalid did not scale as the invalid set grew (MicroRTS map sizes); masking’s time-to-first-reward stayed flat.

**Works when.** Legal action set is state-dependent and large (RTS, card games, workshop-only atoms). Masking at sample *and* at log-prob time must match, or PPO’s ratio is wrong.

**Here.** Workshop vs combat heads. Shop logits masked from packet `shop_legal` at sample and log-prob. Shop head off in combat and vice versa. Combat `aim_bin` masked toward the nearest packed enemy while firing (`aim_legal_obs`).

## Continuous vs discrete

Source: Haarnoja SAC 2018; Schulman PPO 2017 (both); factorization paper above.

**Is.** Discrete: softmax Categorical, Q-learning legal. Continuous: Gaussian (PPO) or squashed Gaussian (SAC). Hybrid (move discrete × aim continuous) is the factorization setting.

**Works when.** Buttons and bins are discrete (this tree’s polar aim is binned). True analog stick / torque is continuous SAC/PPO.

## Macros and options

Source: Sutton, Precup, Singh 1999; Bacon, Harb, Precup 2017 option-critic, [AAAI](https://ojs.aaai.org/index.php/AAAI/article/view/10916).

**Is.** Option \((\mathcal{I}, \pi, \beta)\). Option-critic learns intra-option \(\pi\) and termination \(\beta\) with PG, no extra option-reward required in the paper’s derivation.

**Works when.** Temporal abstraction is in the *policy*, not a second reward table. Extra option-rewards are shaping ([reward.md](reward.md)). Action-repeat is a fixed-length option.

## Situation table

| Control problem | Techniques shown on it |
| --- | --- |
| Game can wait | lockstep; latency not in the MDP |
| Game cannot wait | timestamped chunks; inner executor + outer thinker |
| Hold-button physics | action repeat / frame skip \(k=4\) |
| Move × aim × fire | factored heads; AR fire\|aim; branching critic |
| Illegal atoms | logit mask, not a penalty |
| Variable-length skills | options / option-critic |
| Continuous aim/force | Gaussian policy or SAC |
