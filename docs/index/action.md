# Action: timing and lockstep

Noita is 60 Hz physics with held buttons, aim, and fire. The policy does not have to run at 60 Hz. The *game* must not run ahead of the policy.

## What we already do

`CourseEnv` maps a discrete index to a button *set* (`MOVEMENT_ACTIONS`: idle, left/right, jump combos, fire combos). `action_repeat` (default 4) holds that set. `FileChannel` / `NoitaAgent.exchange` write the observation and **wait** until the matching action seq arrives. A slow update or a busy Rosie node cannot make the world step without a decision. Aim is four buttons collapsed to a unit vector inside `NoitaAgent.aim`.

That lockstep is the load-bearing claim in this group. The papers below are mostly *why not to drop it*.

## Factored combat heads

**[Revisiting Action Factorization for Complex Action Spaces](https://arxiv.org/abs/2606.26574)**

**What works.** Hybrid spaces (move × aim × fire) explode if you enumerate the joint. Independent heads treat other heads as noise. Shared-encoder heads with a *branching* critic (VDN-PPO / PPO-MIX) assign credit per head and beat other PPO factorizations. Auto-regressive heads (fire *given* aim) win overall when sub-actions depend on each other. Native continuous SAC is strong and expensive. The running example is exactly “the value of strafing away from danger does not depend on where you look, but firing does.”

**Why we care.** `MOVEMENT_ACTIONS` already *hand*-factors a tiny joint: fire is bundled with left/right, and there is no independent aim. That is why the agent cannot look at a slime while walking the other way. Next action shape is not Discrete(2^n). It is:

- move / jump head (or the current small joint)
- aim head
- fire (and later kick / spray / throw) **conditioned on aim**

Credit for “did the shot land” belongs on the fire/aim heads, not on the walk head.

**Take.** Shared encoder, branched actor, branching or per-head critic; aim-conditioned fire.

**Leave.** QPLEX mixers, CoopPush, rewriting the env as hybrid-LunarLander.

## Latency collapse under naive real-time control

**[RoPlay](https://arxiv.org/abs/2612.29176)**

**What works.** A scene-graph (engine-state) imitation agent, not pixels. At 100 ms end-to-end latency, a protocol that pipelines prediction and **schedules each sub-action by timestamp** keeps win rate. The same model, same weights, acting when the inference returns, wins at most 12% of 1v1s against a copy that uses the protocol. Latency is not a quality-of-life issue; it *is* the policy.

**Why we care.** Two implications, in order. (1) While we train, keep lockstep: the game waits, so policy latency cannot change the physics. That is how Rosie parallel envs stay comparable. (2) If we ever drive a live, uncapped Noita, we need timestamped action chunks, not “step whenever torch returns.” Do not “just remove the wait” to go faster.

**Take.** Engine state over pixels (already). Timestamped chunks if real-time ever happens.

**Leave.** 1M-hour imitation, human-likeness raters, Roblox scene graphs.

## Uncoupled decision latency

**[AutoPILOT](https://arxiv.org/abs/2611.28202)**

**What works.** Foundation-model game harnesses that emit *one action per model call* fail in real time even when they succeed with the clock paused (VISTA 84% → 43% on GameWorld). AutoPILOT lets a call start a macro or a closed-loop controller that keeps acting from the screen until a wake event. The gap was the harness’s *timing*, not the model’s knowledge.

**Why we care.** Same lesson as RoPlay, from the other side: a deliberative loop cannot be the 60 Hz controller. Our `action_repeat` is the cheap macro. The file channel is the wake event. A VLM in the loop would need a inner controller — we do not have that problem until someone proposes one.

**Take.** Inner loop that keeps buttons down; outer loop that thinks.

**Leave.** AFK-Bench, model-written Lua controllers, GPT gameplay.

## Acting while thinking

**[JoyTwin](https://arxiv.org/abs/2612.07498)**

**What works.** An async dual system: a slow planner writes subgoals while a fast executor keeps acting. The game does not pause. Planner may also act when needed. Beats a single deliberative VISTA-style loop on 20 real-time 3D games, and *cuts* inference cost because the expensive model is not on the control tick.

**Why we care.** Confirms the split. We only need the dual system if we add a slow module (search, VLM, world-model CEM). Until then, lockstep + action repeat *is* the executor, and REINFORCE *is* the (offline) thinker.

**Take.** Never stall physics for a forward pass unless lockstep is on.

**Leave.** Planner/executor VLMs, matchup tables vs VISTA.

## Order of adoption

1. Keep lockstep. Measure steps in agent decisions, not wall time.
2. Split aim out of `MOVEMENT_ACTIONS`; condition fire on the current aim vector (already in the packet).
3. Add kick / spray / throw as extra *heads* with a legal mask, not extra joint combos.
4. Timestamped real-time protocol only if we play against a running clock (human overlay, not Rosie train).
