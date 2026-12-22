---
name: debug-run
description: >
  Names the room, episode reason, return, and length from the run log before
  any code change. Use when a training run, reward, episode, or headless game
  looks wrong, crashes, or is hard to debug. Read agents.md for what each
  event means.
---

# Debug a run

Read [agents.md](../../../agents.md) first. Match the log to an event in that
file before editing.

1. Open the run directory (`config.json` `kind` says train, play, dump-obs, dump-all, verify, evaluate, or record). Cluster jobs also have `job.out`. Read the last rows of `episodes.csv`: `room`, `reason`, `is_success`, `return`, `length`, `game_seconds`.
2. State which event fired (`none`, `success`, `died`, `left_room`, `timeout`) and whether that matches the room's objective.
3. If there is no episode row, run `uv run noita-rl mod-settings show`. The trace is `noita_rl.debug_trace`; the stages are listed in `agents.md`.
4. Change one cause. Do not edit a reward, a spawn, and a network in the same diff.
5. Re-read the same column after the change. A new return without a named event is not a fix.

`metrics.csv` is `step, key, value` from the agent's `update()`. The overlay
in agent mode draws the same sensors the packet sends; it does not cover the
telemetry strip.

Headless games wait in `NoitaAgent.exchange` (`game/mod/files/agent/agent.lua`,
`src/noita_rl/channel.py`). A hung game is a missing action file, not a slow policy.
