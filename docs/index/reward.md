# Reward, discount, terminals

The policy maximizes expected return of whatever scalar arrives on the transition. Changing that scalar changes the MDP.

## Reward hypothesis

Source: Sutton 3.2 (Littman).

**Is.** Goals as maximization of expected cumulative scalar reward.

**Works when.** The scalar’s optimum is the desired behavior. Sutton: a chess agent rewarded for captures can take pieces and lose. “The reward signal is your way of communicating to the robot what you want it to achieve, not how you want it achieved.”

**Here.** `NoitaRules.agent_reward` in `game/mod/files/env/rules.lua`. Python logs `return`; it does not invent a second score. `episodes.csv` columns `reason`, `return`, `length` are how you see which MDP was actually optimized.

## Dense vs sparse

| Form | Example | Situation |
| --- | --- | --- |
| Sparse terminal | +1 win, −1 loss, 0 else | Chess, binary success; needs exploration or shaping or HER to get any learning signal |
| Dense progress | Δ distance, Δ depth | Shortens the TD chain (critic sees a change every step) |
| Per-step cost | constant \(c\) each step | Equivalent to a bonus for ending the episode; interacts with timeout-as-terminal |
| Event bonuses | kill, pickup, damage | Credit for that event; can be farmed if the event is cheaper than the goal |

HER (Andrychowicz et al. 2017, [arXiv:1707.01217](https://arxiv.org/abs/1707.01217)) measured *better* with binary success than with shaped distance on Fetch robotics, using goal relabeling. That is a fact about HER + off-policy + goal-conditioned MDPs, not a general ban on shaping.

## Potential-based shaping (PBRS)

Source: Ng, Harada, Russell, ICML 1999, [PDF](https://cseweb.ucsd.edu/~elkan/254spring02/rewardshaping.pdf).

**Is.** Add \(F(s,a,s') = \gamma \Phi(s') - \Phi(s)\) to \(R\). Φ is any real function of state. Sufficiency: every optimal policy of the original MDP remains optimal. Necessity: if \(F\) is not of this form, there exists an MDP whose optimal policy is not preserved.

**Works when.** You want the original optimum and a denser training signal. Distance-to-goal \(\Phi(s) = -d(s,\text{goal})\) is the textbook construction. Subgoal potentials work the same way if they are state functions.

Not PBRS (can create cycles or a new optimum):

- A bonus for taking an action, independent of \(s'\) (action-dependent \(F\)).
- A bonus for “getting closer” that does not subtract the old potential (one-sided progress).
- A death cost that does not match \(\gamma\Phi(\text{terminal}) - \Phi(s)\).
- An intrinsic bonus (RND, ICM) added to \(R\) — a different MDP by construction. Burda et al. combine it with a *separate* critic head so the policy can treat \(i_t\) as optional; that is still a changed objective unless the intrinsic term is annealed to 0.

**Sutton.** Shaping is not in the book as a named theorem. It is a transformation of \(R\), which is part of the environment (ch. 3). PBRS is the known condition under which \(v_*\) of the original problem is recovered (up to Φ).

**Here.** Mines: in the Forest (`biome_id` 0) `Φ` is minus the distance to the mine entrance (`mines_door`, x 885, y −25) over 512. In any other biome it is the depth below the entrance over 512, so both are about 0 at the entrance. The start is worth about −1.3. The entrance is in the same place in every world. Before, `Φ` was `y / 512` everywhere, which paid agents for going down the valley west of the start, where there is no mine. A deep biome that isn't in `biome_keys` also has `biome_id` 0 and would count as Forest; no agent has been that deep yet. `F = Φ(s′) − Φ(s)` (not `γΦ(s′) − Φ(s)`; Ng’s `γ` is missing). Death does not zero `Φ`. `mines_rewards.per_step` is 0. Packet `depth` is 0 above ground and `1 + floor(y / 512)` in the mines. Mines `won` is The Work (`ending_game_completed` or `$biome_boss_victoryroom`), not holy mountain and not `floor(y/512) ≥ 2`. Skills `reach_goal` uses `goal_progress_scale * Δdistance`. Amounts stay in Lua.

Episodic PBRS: Grzes 2017, [AAMAS](https://aamas.csc.liv.ac.uk/Proceedings/aamas2017/pdfs/p565.pdf) — in finite-horizon / episodic MDPs, `Φ` at the state where a trajectory stops must be 0 or policy ranking can change. This tree currently leaves `Φ` in place on death so a deeper death still ranks above a door death in \(G\). The live `F` still omits `γ`.

## Discount

Source: Sutton 3.3–3.4, ch. 10 (average reward).

**Is.** \(\gamma\) weights future rewards. Effective horizon \(\approx 1/(1-\gamma)\). Average-reward (ch. 10) is the continuing, undiscounted alternative.

**Works when.**

| \(\gamma\) | Horizon (agent steps) | Typical setting |
| --- | --- | --- |
| 0.99 | ~100 | Atari / Procgen PPO defaults |
| 0.995 | ~200 | longer rooms; this tree’s combat default |
| 0.997 | ~333 | DreamerV3 |
| 1.0 | episode | only if every episode terminates |

Andrychowicz 2020 used 0.99 on MuJoCo. A per-step living cost plus high \(\gamma\) plus timeout-as-terminal encourages ending the episode, not surviving.

**Here.** Combat `gamma = 0.995` (`configs/ppo_mines.toml`). Workshop uses `GAMMA_WORKSHOP`. Effective horizon at 0.995 is ~200 agent steps; the first holy mountain is farther than that on the e3 occupancy.

## Terminal vs truncated

Source: Pardo, Tavakoli, Levdik, Kormushev, ICML 2018, [arXiv:1712.00378](https://arxiv.org/abs/1712.00378). Gymnasium `terminated` vs `truncated`.

**Is.** Environmental termination (death, win, out of bounds): \(G\) stops, TD target is \(r\), no bootstrap. Time-limit truncation: the task did not end; TD target is \(r + \gamma V(s')\) (partial-episode bootstrapping). Treating timeouts as terminals aliases “state at the clock” with “true end” and learns a finite-horizon policy.

**Works when.** The real objective is indefinite-horizon or “keep playing until death/win,” and the clock exists only to recycle envs. Hopper-style continuing control is the paper’s example. If the *goal* is “finish before T seconds,” the timeout *is* environmental.

**Sutton.** Episodic vs continuing (3.3). A timeout is not a terminal state of the original MDP unless you define it to be.

**Here.** `episode.py` sets `truncated` on `reason=timeout` and `terminated` on death/win. `PpoAgent._gae` bootstraps `V(s′)` on truncation and zeros only on termination (Pardo 2018 Eq. 6). λ-recursion still cuts at both episode ends. Mines `mines_max_steps` is the clock (40 min in `model.lua`).

## Reward scaling and clipping

Source: Mnih DQN (clip \([-1,1]\)); van Hasselt et al. PopArt 2016, [arXiv:1602.07714](https://arxiv.org/abs/1602.07714); Engstrom 2020 (PPO running return std); DreamerV3 symlog.

**Is.** Value learning is not scale-invariant. Clip, running-std divide, PopArt (adaptive normalize of value targets), and symlog are four different responses.

**Works when.** Sharing hyperparameters across games with different raw scores (Atari). Clip changes the MDP (a 10-point event equals a 1-point event). PopArt was introduced to *drop* clip. Running-std scaling (baselines PPO) does not subtract the mean of rewards. Andrychowicz 2020 swept these; they are MuJoCo facts.

## Metrics that are not \(G\)

Return is the objective the optimizer sees. Success rate, depth, `reason` counts, and min(progress, competence) (NetHack+ `BAL_min`, [arXiv:2612.06161](https://arxiv.org/abs/2612.06161)) are *evaluations*. Optimizing a proxy (left-room speed, raw return when return is farmable) makes the proxy the goal. Sutton 3.2 again.

**Here.** `episodes.csv`: `reason`, `return`, `length`, plus mines depth in traces. `compare` reads those files.
