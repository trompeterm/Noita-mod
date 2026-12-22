# Sutton: how to reason

All chapter numbers are *Reinforcement Learning: An Introduction*, Sutton & Barto, 2nd ed. (2018), incomplete-ideas.net/book/the-book-2nd.html.

## Agent and environment (ch. 3)

The agent selects actions. Everything else is the environment: physics, other creatures, **and the reward function**. The interface is \(S_t, A_t, R_{t+1}, S_{t+1}\). If a number the policy should maximize is computed in Lua and arrives as `transition.reward`, that number *is* \(R\). Python re-scoring would be a second environment.

A state is Markov if \(P(S_{t+1}, R_{t+1} \mid S_t, A_t)\) does not need earlier history. If the observation omits a fact the dynamics or the return depend on (stain, wand cooldown, which room), the process the learner sees is a POMDP. Memory, recurrence, or putting the fact in the packet are the three ways to restore the Markov property. They are not interchangeable: memory has to be learned; a packet field is given.

## Reward hypothesis (ch. 3.2)

> That all of what we mean by goals and purposes can be well thought of as the maximization of the expected value of the cumulative sum of a received scalar signal (called reward).

The agent always maximizes that sum. The designer’s job is to make the sum correspond to the intended goal. Sutton’s chess example: rewarding piece captures can produce a policy that takes pieces and loses. Subgoal bonuses that can be farmed without the goal change the MDP. Techniques that *preserve* the optimal policy of the original MDP are listed in [reward.md](reward.md) (potential-based shaping). Techniques that *change* the MDP (per-step living cost, death-farmable depth, intrinsic bonuses) produce a different optimum; that is a fact about the math, not a verdict.

## Return, discount, episodes (ch. 3.3–3.4)

Episodic tasks break into episodes that end in a terminal state and then reset independently. Continuing tasks do not. Discount \(\gamma \in [0,1]\) defines

\[G_t = R_{t+1} + \gamma R_{t+2} + \gamma^2 R_{t+3} + \cdots\]

\(\gamma = 1\) is only well-defined if every episode terminates. A timeout that is treated as terminal with \(G = R\) (no bootstrap) makes the finite-horizon return the objective, even if the designer meant an indefinite-horizon task. See Pardo in [reward.md](reward.md).

Effective horizon is about \(1/(1-\gamma)\) steps. At \(\gamma = 0.995\) that is ~200 agent steps. With `action_repeat = 4` that is ~800 physics frames (~13 s at 60 Hz). Credit for events beyond that window is exponentially small unless \(\gamma\) is raised or the reward is moved closer (shaping, intermediate events).

## Value functions and GPI (ch. 3–4)

\(v_\pi(s) = \mathbb{E}_\pi[G_t \mid S_t = s]\), \(q_\pi(s,a) = \mathbb{E}_\pi[G_t \mid S_t = s, A_t = a]\). Bellman equations relate a state’s value to its successor. Optimal \(v_*\), \(q_*\) satisfy the optimality equations.

Generalized policy iteration (GPI): a value estimate is driven toward the value of the current policy; the policy is improved with respect to that estimate. Tabular DP, Monte Carlo control, TD control, and actor–critic are all GPI at different grain. If evaluation and improvement both stabilize, the policy is greedy w.r.t. its own value function and is optimal (tabular, sufficient exploration).

## Monte Carlo vs TD vs n-step vs λ (ch. 5–7, 12)

| Estimator | Target | Bias | Variance | Needs |
| --- | --- | --- | --- | --- |
| First-visit MC | complete \(G_t\) | unbiased (given \(\pi\)) | high | episode end |
| TD(0) | \(R + \gamma V(S')\) | biased by \(V\) | lower | one transition |
| n-step | n rewards then bootstrap | interpolates | interpolates | n steps |
| λ-return / GAE | exponential mix of n-step | interpolates | interpolates | a \(\lambda\) |

MC cannot learn from truncated rollouts without treating the truncation as the end of the return. TD and GAE can, if they bootstrap at truncation.

On-policy: data from \(\pi\), learn \(v_\pi\) or improve \(\pi\). Off-policy: data from \(\mu\), learn \(v_\pi\) or \(q_*\). Importance sampling is the tabular correction (ch. 5, 7). It has high variance when \(\pi\) and \(\mu\) diverge.

## Control families (ch. 6, 13)

Action-value methods (Sarsa, Q-learning) learn \(q\) and act by \(\arg\max_a q(s,a)\) plus exploration. Q-learning is off-policy (target is the greedy action, behavior is exploratory). Sarsa is on-policy.

Policy-gradient methods (ch. 13) parameterize \(\pi(a \mid s, \theta)\) directly. The policy gradient theorem:

\[\nabla J(\theta) \propto \sum_s \mu(s) \sum_a q_\pi(s,a) \nabla \pi(a \mid s, \theta)\]

REINFORCE substitutes a complete return for \(q_\pi\). A baseline \(b(s)\) that does not depend on \(a\) does not change the expectation and can cut variance; a learned \(V(s)\) is the usual baseline. Actor–critic bootstraps that baseline (TD), introducing bias for variance. Softmax-in-action-preferences can represent stochastic policies; \(\varepsilon\)-greedy over \(q\) cannot put mass on a dominated action except via \(\varepsilon\).

## Function approximation and the deadly triad (ch. 9–11)

Tabular methods assign a slot per state. Linear or neural FA generalizes. Semi-gradient TD with FA is stable *on-policy* under standard conditions (Tsitsiklis & Van Roy). Combining (1) FA, (2) bootstrapping, (3) off-policy updates can diverge — the deadly triad (ch. 11.3). Replay + a frozen target network (DQN) is an engineering mitigation, not a proof that the triad is gone. PPO stays on-policy (plus a clipped IS ratio over a few epochs on the same batch). IMPALA is off-policy because of lag and uses V-trace.

## Exploration (ch. 2)

Bandit chapter, still the vocabulary: \(\varepsilon\)-greedy, softmax/Boltzmann, UCB, gradient bandits. In MDPs the same tension is sequential: actions that look bad under the current \(V\) may be the only path to a better region. Intrinsic bonuses change \(R\) (see [exploration.md](exploration.md) and the reward hypothesis). Entropy regularization keeps \(\pi\) stochastic; it is an objective change, not a bandit trick.

## Planning with a model (ch. 8)

Dyna interleaves real updates with updates on simulated transitions from a model. Tabular Dyna-Q is well-defined. A learned neural model that is wrong in a region the policy visits produces planning on the wrong MDP (see Claws vs pixel world models in [state.md](state.md)).

## Temporal abstraction (ch. 17; Sutton, Precup, Singh 1999)

An option is \((\mathcal{I}, \pi, \beta)\): initiation set, intra-option policy, termination. Action repeat of \(k\) is a degenerate option: every state initiates, \(\pi\) is “hold this primitive,” \(\beta = 1\) after \(k\) steps. Option-critic (Bacon, Harb, Precup 2017) learns \(\pi\) and \(\beta\). Hierarchical methods that invent a second reward for the option are shaping; they need the same invariance test as any other extra \(R\).

## What the book does not contain

PPO, GAE-as-named, DQN, Rainbow, SAC, RND, HER, Procgen. Those are later algorithms. They still sit on GPI, the return, on/off-policy, and the triad. Map them to those four before adding a fifth moving part.
