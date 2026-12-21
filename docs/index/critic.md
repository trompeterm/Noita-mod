# Critic, memory, pretraining

The actor sees what a player could use to pick a button. The critic may see room identity, seed difficulty, and task-progress fields that would let the actor cheat. Parallel training on many rooms makes that split load-bearing.

## What we already do

`ReinforceAgent` has a policy MLP and a value MLP on the *same* `sensor_vector`. Parallel envs share those weights (`Trainer._loop_vector`). The packet already carries `room_index`, `objective`, `attempt`, hp, gold, goal distance — the value head does not get a separate view. Rewards are computed in Lua (`NoitaRules.agent_reward`) and arrive as a scalar; Python does not re-score.

## Next-step readout from recurrent state

**[PokéWorld](https://arxiv.org/abs/2612.07628)**

**What works.** Video world models trained on short clips learn button-to-pixels and forget facts from minutes earlier (which starter Pokémon, whether an NPC event already fired). Carrying recurrent state across a whole playthrough, plus an **auxiliary readout** of program-state registers from that hidden state (supervised only in training), is what makes partner recall and story events work. Storing a fact and *using* it are different; paired rollouts from two histories that share a screen teach the use.

**Why we care.** If we add a GRU/SSM, do not hope the policy loss will keep “was the slime alive last step” or “which room is this.” A cheap auxiliary head that predicts next packet fields (hp, enemies_alive, material at feet) from the hidden state, trained only as extra loss, is the PokéWorld readout. Program state for that loss already sits in `AgentPacket`. At act time the head is dropped.

**Take.** Auxiliary next-step / register readout from recurrent state; supervise with packet fields, not pixels.

**Leave.** Hours-long video generation, partner-Pokémon benchmarks.

## Shared actors, not shared critics

**[Shared Actors Need Not Share Critics](https://arxiv.org/abs/2608.26481)**

**What works.** One policy trained in parallel across Procgen-style levels is the goal. One *critic* that cannot see which level it is in must average values that are not the same, even at similar observations. That mismatch is unbiased in expectation and still wrecks sampled advantages: it reinforces the wrong arm in easy levels and damps the right arm in hard ones. Giving the critic only a logged environment index (multihead or conditional) raises unseen Procgen return ~40%. The actor stays shared.

**Why we care.** Rosie is this setting: `num_envs` games, course rooms `flat`/`step`/later lava, same `ReinforceAgent`. `room_index` and objective are in the packet and already in `sensor_vector` (objective one-hot). That is *not* the same as a critic-only room id: the actor can overfit room identity. Condition **only** `self.value` on room (and later seed / difficulty). Keep the policy on physics-facing features.

**Take.** Critic input = actor obs + room/seed index. Actor stays room-agnostic aside from objective if the task actually differs.

**Leave.** Bandit proofs, extra CartPole suites.

## Critic-only task progress

**[Semi-Privileged Critics (SPC)](https://arxiv.org/abs/2612.23433)**

**What works.** Off-policy RL from pixels struggles at long horizon because TD has to bootstrap through raw observations. SPC gives the *critic* two extra signals, never the actor: (i) binary subtask rewards, (ii) text/attributes of task progress. Intermediate rewards shorten the TD chain; progress features are things the critic would otherwise have to invent in latent space. The deployed policy still sees only observations.

**Why we care.** Lua already has dense terms (hp drop, gold, kills, goal progress). Two uses, only one of them safe:

- Keep those terms as **reward** (they already are).
- If we add richer progress (distance-to-lava, “flask is armed”, workshop stage), put it on the value net only. Do not append it to `sensor_vector` or the actor can degenerate to “if privileged_flag then jump.”

`overlay` / debug fields must not leak into the policy vector.

**Take.** Asymmetric critic: progress and future-looking counters critic-only.

**Leave.** Frontier VLMs labelling robot videos, flow-native robot finetuning.

## Frozen JEPA, then PPO

**[Multimodal JEPA on Pokémon Red](https://arxiv.org/abs/2612.24160)**

**What works.** Pretrain a JEPA on offline rollouts (pixels + RAM), **freeze** it, then PPO. Frozen beats DINOv3, random init, and *fine-tuning the encoder during PPO* by a wide margin; fine-tuning destroys linear-probe structure (event/map/HP). Diverse random-policy starts beat expert trajectories as pretraining data. Matches DreamerV3 mean with much lower seed variance.

**Why we care.** Optional later path, after we have `episodes.csv` and dump files, not a training default. If we pretrain an encoder on packet streams (and later grids): freeze it for REINFORCE/PPO; collect pretrain data from random + current policy across many rooms, not from one solved `flat` expert. Do not start a world-model learner to avoid writing a critic.

**Take.** Offline frozen encoder; diversity over expert data; freeze during online RL.

**Leave.** Pokémon Red OOD suites, DreamerV3, DINOv3 init.

## Order of adoption

1. Room-conditioned value head (index from `packet.room_index`). Check `value_loss` and per-room return in `episodes.csv`.
2. Keep Lua rewards as rewards. Any new progress feature is critic-only until an ablation says the actor needs it.
3. Recurrent actor only with an auxiliary packet-prediction loss.
4. Frozen JEPA/encoder pretraining only after we have diverse saved rollouts and a hypothesis that representation, not rooms or lockstep, is the bottleneck.
