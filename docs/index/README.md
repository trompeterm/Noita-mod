# Paper index

What we keep from the papers that shaped this architecture, and why. No PDFs. Each page is the claims we would act on, mapped to this tree, not a literature survey.

Game laws stay in [agents.md](../../agents.md). Amounts stay in the Lua that file names.

## How to read this

| Page | Decides |
| --- | --- |
| [state.md](state.md) | What the agent sees: materials, grids, entities, loadout |
| [action.md](action.md) | What it presses, when the game waits, how aim and fire split |
| [critic.md](critic.md) | What the value head may know that the actor must not |
| [curriculum.md](curriculum.md) | Rooms, restarts, metrics, programmatic teachers |

A paper is in the index if a named change here would cite it. Broader HRL / world-model / exploration work (Craftax, OC-STORM, RePPO, ROVER, EPGA, Te-LAWM, and the rest of the daily queue) stays out until a named change needs it.

## This tree today

Compact structured state, not pixels. The game waits. One MLP policy + value. Default train is `course = skills`.

| Seam | Now |
| --- | --- |
| Packet | `AgentPacket` v5 in `src/noita_rl/spaces.py` / `game/mod/files/agent/agent.lua` |
| Obs | `sensor_vector`: body, wands/spells, live entities, ray materials, depth |
| Actions | `MultiDiscrete` 7-head combat + workshop atoms, `action_repeat = 4` |
| Timing | File lockstep: `FileChannel` ↔ `NoitaAgent.exchange` |
| Learner | REINFORCE + shared value MLP, `GamePool` of games that don't wait for each other (per-env RNG) |
| Rooms | PCG caves (`gap` `lava` `water` `enemies` `gold`); editor still 32×20 |

## Rules of use

- **Take the inductive bias, not the architecture.** A Set Transformer, JEPA encoder, or dual-system harness is a later named change. Player-relative slots, lockstep, and room-conditioned value are the claims that already fit.
- **Verify in the game.** `dump-obs` / `verify --headless` before changing the packet. One seed is a debug run ([experiment skill](../../.claude/skills/experiment/SKILL.md)).
- **Do not import the Windows 19k-byte grid stack.** That was a different tree. A local material grid here is a new Lua/Python shape, copied from `AgentPacket`, not a port.
