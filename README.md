# Noita Room Editor

An in-game visual room editor for Noita. Paint a room, place the player and enemies,
save a blueprint, and play-test it without editing JSON. Chain rooms into courses, then
let an RL agent train on them (see **Training agents**).

## Install and start

Requires Noita on Windows. For the installation CLI and development tools, use Python
3.12+ and uv:

```powershell
cd C:\git\ai_club\Noita-mod
uv sync
uv run noita-rl install-mod
```

For a different Steam library:

```powershell
uv run noita-rl install-mod --dest "D:\SteamLibrary\steamapps\common\Noita\mods\noita_rl"
```

Alternatively, copy the contents of `mod/` into Noita's `mods/noita_rl/` directory.
Keep that folder name: the scripts use it to locate their assets. No Python process
is needed while playing. The CLI installer replaces the destination mod folder.

1. Close and reopen Noita after installing this update.
2. In **Mods**, enable **Noita Room Editor**. Disable other world-generation mods.
   You don't need to allow unsafe mods.
3. Click **Restart with enabled mods active**.
4. In **New Game**, use the arrows to select **Room Editor**, then start a fresh run.
   An existing run still has its previously generated terrain.

## Editing

The canvas is a 32 x 20 grid of 8-pixel tiles (256 x 160 world pixels).
It starts with a steel enclosure and an air interior.

- Select a material on the left, then click or drag on the canvas to paint.
- Right-click or right-drag to erase terrain and objects.
- Select **Player spawn**, then click a cell to move the **P** marker. Leave air in
  that cell and the cell above it so the player can fit.
- Select **Slime shooter**, **Zombie**, or **Gold pickup**, then click to place a
  spawn. Markers are S and Z (red) and g (yellow, gold). **Remove spawn** removes an object without
  changing the terrain. Each cell holds at most one object.
- **Undo / Redo** restores changes, including New room and Load. A drag is one undo
  operation. Up to 50 undo operations are kept during a run.
- **New room** creates a fresh enclosure. Undo can recover the previous blueprint.
- **Slot 1/2/3** selects a slot; **Save** writes it and **Load** restores it.
  Saving replaces the selected slot. Slots and the autosaved working draft persist
  in Noita's mod settings across new games and mod reinstalls. A completed paint
  stroke, loading, undoing, and entering play-test save the working draft.
- **Delete blueprint slot** clears the selected blueprint slot after confirmation.

### Save room and course files in this repository

On Windows, Noita stores the draft, blueprint slots, and named rooms in
`%USERPROFILE%\AppData\LocalLow\Nolla_Games_Noita\save00\mod_settings.bin`.
From the repository root, leave this command running in a terminal and click
**Sync rooms to repo** in the editor:

```powershell
uv run noita-rl sync-rooms --on-request
```

The terminal reports completion after Noita writes its settings file. If the
request is still pending, exit Noita normally to let it finish writing. You can
also run `uv run noita-rl sync-rooms` for a one-time copy of existing saves, or
leave this command running for continuous sync:

```powershell
uv run noita-rl sync-rooms --watch
```

Sync copies named rooms to `rooms/room-<name>.json`, blueprint slots to
`rooms/editor/slot-<number>.json`, and the working draft to `rooms/editor/draft.json`.
Use **Save course** to save the current course into a slot. Sync writes each
occupied slot to `courses/slot-<number>.json`. The `room_order` list shows the
room names in play order, including repeats. The `rooms` list embeds the
blueprints in the same order so the file can be used for headless training.
Previously exported JSON files remain available after in-game deletion. Use
`--settings` for a different save file, `--out` for room files, and `--courses-out`
for course files. Course files go in `courses/` next to the room directory by default.

### The task: what the agent must learn

Each room is a lesson for the agent, so it carries a task, not just terrain:

- **Goal zone**: select it, then drag a rectangle on the canvas (cells marked **G**).
  Right-click with this tool to remove the zone.
- **Objective** (click to cycle): *Reach goal zone*, *Kill all enemies*,
  *Collect all gold*, or *Survive until time runs out*.
- **Time limit** (click to cycle): 10, 20, 30, 60, or 120 seconds. This becomes the
  episode's `max_steps` (60 steps per second).
- **Room name**: click the box and type it: lowercase letters, digits and `_`, starting
  with a letter, up to 24 characters (for example `jump_gap_2`). Courses refer to rooms by
  this name. **<** / **>** step through `lesson_01` to `lesson_99` instead.
  A name that isn't valid yet (such as an empty box) doesn't replace the room's current name.

Play test and **Save for courses** refuse rooms that can't be scored. For example, a goal
objective needs a goal zone that doesn't contain the spawn, and kill-all needs an enemy.

## Play testing

**Play test** reconstructs the terrain from your blueprint, spawns the objects,
places the player, and supplies a starting wand. Normal game controls work here.
The editor protects the player and disables their controls while the canvas is open.

A play test is scored the same way an agent episode is. The HUD shows the time left.
The test ends with **SUCCESS** when the objective is met, **TIMEOUT** when the limit
runs out, or **FAILED** if you die or leave the room. Use this to check that a lesson
is solvable before an agent trains on it.

Click **Return to editor** to edit again. Each new test rebuilds the room and removes
tracked spawns plus nearby enemies, projectiles and loose pickups. Terrain damage
and liquid movement during a test never change the blueprint.

The world generator uses a custom air-only biome across the biome map and removes
vanilla fixed pixel scenes. There are no procedural jungle rooms, terrain
vegetation, or biome enemy spawns around the room. This replaces the previous
approach of stamping a small cage into the regular game world.

## Courses: several rooms in a row

**Delete saved room** removes the selected named room from the library and from
every course that uses it. If that leaves a saved course slot empty, the slot is
cleared. **Delete course slot** clears the selected saved course and keeps its
rooms in the library. Click **Confirm delete** to complete either action.

A course is an ordered list of saved rooms, up to 12, played one after another. Every
room is built in the same place, where the editor canvas is. (Rooms used to be laid out
512 pixels apart, but Noita hadn't finished building rooms that far out when the player
arrived: for the first second, walls could be missing.) You start in room 1. Each room
is scored like a play test:

- **Success** builds the next room in its place, with a fresh loadout, full HP and its own timer.
- **Failure** (death, timeout or leaving the room) rebuilds that room and restarts it.
  The HUD counts your attempts.
- After the last room you see **COURSE COMPLETE** with the total time. **Skip room**
  and **Return to editor** are always available.

To build one, use the **COURSE** row at the bottom of the editor:

1. **Save for courses** (top toolbar) makes the room available to courses under its
   **Room name**. Saving again under the same name updates it in every course that uses it.
2. Pick a saved room with **<** / **>** and click **Add to course**.
   **Remove last** removes the last room. The same room can appear more than once.
3. Click **Play course**.

**Clear** empties the course. To keep a course, use the row under it: **Course slot N**
selects one of 9 slots, **Save course** stores the current course there and **Load course**
brings it back for editing. The text next to the buttons shows what the slot holds.

### Playing a saved course (Human mode)

In **Mods > Noita Room Editor > Mod settings**:

- **Mode**: *Room editor*, *Human* (play a course without the editor) or *RL agent*.
- **Course to play**: click to step through saved course slots (right-click goes back).
  It shows each course's rooms and warns if a room is missing.

Both apply when you start a new game. In Human mode the course starts immediately;
finishing it starts it again from room 1, and **Restart course** and **Skip room** are always
available. Switch **Mode** back to **Room editor** to edit.

The course being edited is saved as the `noita_rl.course` mod setting, and saved
courses as `noita_rl.course_slot_<n>`. Each room's editable layout is
saved as `noita_rl.room_<id>`. All of these live in Noita's mod settings file,
`%USERPROFILE%\AppData\LocalLow\Nolla_Games_Noita\save00\mod_settings.bin`, so they survive
new games and mod reinstalls. `uv run noita-rl debug-status` lists everything the mod has saved.
Every room uses a 4 HP player with a starter wand and the objective's default rewards
(`EditorModel.rewards` in `mod/files/editor/model.lua`).

## RL agent mode

Set **Mode** to **RL agent** and **Course to play** to a saved course, then start a new game.
The course is laid out exactly as in Human mode, but an *episode* is one attempt at one
room, and Python drives the player with simulated key presses. Noita stays open for the
whole training session: rooms are reset in game, not by restarting Noita.

- **Episodes.** A room ends with success, death, leaving the room, or timeout, scored the same
  way as a play test. The result is held on screen for 30 frames with the player frozen. Then
  the next room starts after a success, or the same room after a failure.
- **Commands from Python** are numpad keys: `N` then **Enter** starts an episode in course
  room N, **Enter** or **.** restarts the current room, and **\*** toggles the overlay. You can
  press them yourself to test.
- **Telemetry strip.** The mod is sandboxed, so it can't write files or open sockets. Every
  frame it draws its state as a small strip of colored cells in the top-left corner
  (3 bytes per cell, with a checksum), and Python screenshots and decodes it
  (`src/noita_rl/telemetry/agent_packet.py`). The strip holds:
  - frame, episode, room number and count, attempt, objective, done flag and reason
  - steps and limit, this frame's reward and the episode return
  - position in the room, velocity, on-ground flag, HP, gold, wand mana
  - goal offset, distance and in-goal flag
  - the nearest 8 enemies (offset, HP) and 4 gold pickups
  - 16 raycasts for terrain distance, plus 16 that also stop at liquids
- **Rewards** use the objective's defaults (`EditorModel.rewards`):
  a per-step cost, damage, gold, kills, and a bonus on success.
- **Overlay** (Mod settings **Agent overlay**, or numpad \*): ray hits (yellow terrain,
  blue liquid), goal (green), enemies (red), gold, and a sensor readout under the strip.
  The strip is always drawn.

- **Controls.** The real keyboard and mouse never move the agent's player. Python posts
  action keys to Noita's window only, so they work in the background and never type into
  other apps: **A/D/W/S** to move, **W** or **Space** to jump or levitate, **J** to fire, **K** to kick,
  **E** to interact, and the **arrow keys** to aim in 8 directions (with no arrow held, the
  agent aims the way it last moved). The mod writes these into the player's ControlsComponent,
  and reports in the strip which keys it saw and where it aimed.

### Training in the background

Noita has to keep running and drawing while you use other apps:

```powershell
uv run noita-rl configure-noita         # with Noita closed: windowed, no pause when unfocused
uv run noita-rl configure-noita --undo  # restore your original config.xml
```

Don't minimize Noita: a minimized window draws nothing. Leave it behind your other
windows. Python reads Noita's own window contents (`PrintWindow`), so covered is fine.

To check the connection with Noita in the background:

```powershell
uv run noita-rl agent-probe                    # decode one frame
uv run noita-rl agent-probe --seconds 5        # keep printing; also reports frames per second
uv run noita-rl agent-probe --hold right,jump --seconds 2  # check the mod receives keys
uv run noita-rl agent-probe --room 2           # send "2 Enter": start course room 2
uv run noita-rl agent-probe --save shot.png    # keep the capture if decoding fails
uv run noita-rl agent-probe --focus            # old method: bring Noita to the front
```

The game runs in real time and doesn't wait for Python. Each reading carries the frame
number, so Python knows how many frames passed between two looks. If the PC is busy, an
action simply lasts a few frames longer.

The Gymnasium environment (`src/noita_rl/env.py`) uses this course protocol. With Noita
already running in RL agent mode, test the connection with:

```powershell
uv run noita-rl smoke-test --room 1
```

For training, construct `NoitaRLEnv()` and use a numerical-observation policy
(for example an MLP policy). The environment starts at room 1, advances after success,
retries after failure, and loops after the final room. `reset()` during an unfinished
attempt retries the current room. `reset(options={"room": 2})` explicitly jumps to room 2,
then continues course progression from there. Observations are the
normalised sensor vector from `agent_packet.py`. The six default actions are idle, left,
right, levitate, left + levitate, and right + levitate. Pass `action_buttons` to define
additional button combinations for later lessons.

Rewards are differences in cumulative episode return so skipped screenshots do not lose
rewards. Success, death and leaving the room terminate an episode; timeout truncates it.
`info` includes the terminal reason, success flag, room, episode, and elapsed game frames.
Actions target `Settings.action_repeat` game frames (default 4); actual intervals vary
because Noita continues running during Python computation. Keys are released after each
step and on errors. If Python misses the 30-frame terminal display and sees a new episode,
the environment raises an error instead of returning a transition across two attempts.
Only one environment can control the game. Gym's `seed` does not reseed Noita, and
`close()` leaves the game open. Rooms come from the saved course selected in Mod settings.

## Training agents

Install the optional training dependencies once:

```powershell
uv sync --extra training
```

Training is built from three interchangeable parts:

- **Agent**: the algorithm (`src/noita_rl/agents/`). `uv run noita-rl agents` lists them with
  their parameters: `ppo`, `a2c` and `dqn` (Stable-Baselines3), `reinforce` (written from
  scratch, the template for your own), and `random` (the baseline to beat).
- **Environment**: `noita` (the live game, your saved course) or `toy` (a fast fake, below).
  Both have the same observations, actions, rewards and episode endings, so any agent
  runs on either.
- **Trainer** (`src/noita_rl/training/trainer.py`): the one training loop. It handles logging,
  checkpoints, Ctrl+C, and the live game's quirks, so algorithms never deal with them.

```powershell
uv run noita-rl train --agent ppo --env toy --steps 20000        # seconds to minutes, no game
uv run noita-rl train --agent ppo --steps 50000                  # the live game (RL agent mode)
uv run noita-rl train --config configs/dqn.toml                  # an experiment file
uv run noita-rl train --config configs/ppo.toml --set agent_params.learning_rate=1e-4
uv run noita-rl compare runs/*                                   # which run did best?
uv run noita-rl evaluate runs/<run> --episodes 20                # watch any saved agent
```

### The toy environment

`toy` is a crude, deterministic 2D platformer with Noita's room size, sensors, movement
actions and reach-goal rewards. It runs thousands of steps per second. It is not a Noita
simulator: it exists to answer "does my algorithm learn at all, and does it save and load?"
before you spend real time in the game. Its rooms, chosen with
`--set "env_params.layouts=['flat','step']"`, are `flat` (walk right), `step` (jump a block),
`gap` (jump a pit) and `wall` (jump, then levitate). Like a saved course, it advances on
success and retries on failure; `--room N` works for evaluation.

### Experiment configs

A config in `configs/` records exactly what was run: agent, env, steps, seed, and their
parameters (`agent_params`, `env_params`). Flags override the file, and `--set key=value`
overrides anything (values are TOML: `1e-3`, `true`, `[64, 64]`, `'text'`). Parameter names
are checked, so a typo like `learnig_rate` stops training before it starts.
`configs/toy_smoke.toml` is a seconds-long sanity check for a new algorithm.

### What a run writes

Each run gets a new `runs/<time>-<agent>-<env>/` directory:

- `config.json`: the resolved config, including every default.
- `episodes.csv`: one row per room attempt (room, result, return, length, game time), and
  what was played: `room_name`, plus with a curriculum `track`, `difficulty`, `task_seed`
  and `curriculum_version` (the parameters the task was drawn under).
- `metrics.csv`: whatever the agent's `update()` reported (loss, entropy, ...).
- `checkpoints/step_N/` and `latest/`: saved agents. `evaluate`, `--resume` and `compare`
  accept a run directory and use its latest checkpoint.

Ctrl+C or an error releases Noita's controls and still saves `latest/`. To continue
training, run `train --resume runs/<run> --steps 50000`: weights and optimizer are restored,
the step count continues, and output goes to a new directory. Old `latest.zip` files from
earlier versions still work with `--resume` and `evaluate`.

### On the live game

The course is selected in Noita's **Course to play** setting. Training starts in room 1,
advances on success, retries the same room on death or timeout, and loops after the final
room. Each room attempt is one episode. `--steps` counts action decisions, and each
decision lasts `action_repeat` game frames (default 4). Library agents (`ppo`, `a2c`,
`dqn`) round up to whole rollouts.

Noita doesn't pause while Python learns. After an update that takes longer than about
50 ms, the Trainer cuts the current room attempt short (the agent is told through
`end_episode_early()`) and restarts the room. PPO and A2C reset between rollouts for the
same reason. Only one controller can use Noita, so there is no simultaneous evaluation.

The trainer uses the mod's rewards. For **Reach goal**,
these are -0.001 each active game frame, -0.2 on each frame where HP decreases, and +5
on reaching the goal. Gold and kills add nothing for this objective. The Python step
reward is the change in cumulative room return between observations: four ordinary
frames give approximately -0.004 before progress shaping. In RL agent mode, reach-goal
rooms also add `0.01 * (previous_distance - current_distance)` each frame, using
straight-line distance to the nearest point of the goal rectangle (zero inside).
Moving 10 pixels closer earns +0.1; moving 10 pixels away costs -0.1. Standing still
earns no progress reward, and a round trip cancels its progress rewards before PPO
discounting. This is a local distance hint, not pathfinding around obstacles, and
does not guarantee the same optimal policy as the original rewards. Other objectives
are unchanged. There is no separate timeout penalty.
The distance baseline resets on each room attempt, so respawns and room teleports
earn no progress bonus. `EditorModel.goal_progress_scale` in `model.lua` controls
the strength (0 disables it). Existing checkpoints remain compatible, but returns
from before and after this change are not directly comparable. Close Noita, run
`uv run noita-rl install-mod`, and restart in RL agent mode to apply mod changes;
saved rooms and courses don't need to be saved again. Reward defaults live in
`mod/files/editor/model.lua`.

### Watching or evaluating a saved agent

```powershell
uv run noita-rl evaluate runs/<run> --episodes 10            # the env it trained on
uv run noita-rl evaluate runs/<run> --room 2 --episodes 20   # one room, repeatedly
uv run noita-rl evaluate runs/<run> --env noita              # a toy-trained agent in the game
uv run noita-rl evaluate runs/<run> --no-record              # skip MP4 clips (default records when possible)
```

This never trains or saves weights. By default it picks the most likely action;
`--stochastic` samples as during training, and some agents only succeed that way.
`--output eval.csv` saves per-attempt results. On the live game or headless envs, evaluation
records MP4 clips under `outputs/evaluate/` (gitignored) with the agent overlay enabled.
Action timing comes from the run's config (fallback: 4 frames); `--action-repeat` overrides it.
Ctrl+C stops and releases controls.

### MLflow and inspection

Install tracking dependencies once:

```powershell
uv sync --extra training --extra tracking
```

Training, `evaluate`, and `benchmark` log to a local MLflow store at `mlruns/` unless you pass
`--no-mlflow`. Windowed metrics include success and return by difficulty bin, mean attempts on
finished rooms, damage taken, and highest difficulty completed. After a run:

```powershell
uv run mlflow ui --backend-store-uri mlruns
```

Unified debug commands (replacing loose `linux/*.py` helpers for day-to-day use):

```powershell
uv run noita-rl debug status
uv run noita-rl debug why runs/<run>
uv run noita-rl debug inspect runs/<run>
uv run noita-rl debug curve runs/baseline/*
```

`episodes.csv` now also logs `hp_start`, `hp_end`, `damage_taken`, and `gold` per episode.

### Adding your own algorithm

1. Copy `src/noita_rl/agents/reinforce.py` to `src/noita_rl/agents/my_algo.py`. Every file
   in that folder is loaded automatically.
2. Rename the class, and change the decorator to `@register_agent("my_algo")`.
3. List every hyperparameter with its default in `defaults`, and small fast values in
   `test_overrides`.
4. Implement:
   - `act(obs, explore)`: return an action index.
   - `observe(transition)`: store `obs, action, reward, next_obs, terminated, truncated`.
   - `ready_to_update()`: say when to learn.
   - `update()`: learn, and return metrics to log.
   - `save_weights` / `load_weights`.
   - `end_episode_early()`: optional; close the current trajectory.
5. Run `uv run pytest tests/test_agents.py`. Every registered agent is trained, saved,
   reloaded and checked automatically on the toy env.
6. Run `uv run noita-rl train --config configs/toy_smoke.toml --agent my_algo`, then compare
   it with `uv run noita-rl compare runs/*`, then try it in Noita.

To wrap another Stable-Baselines3 algorithm, subclass `SB3Agent` in
`src/noita_rl/agents/sb3.py`, as `PPOAgent`, `A2CAgent` and `DQNAgent` do.

These policies control the player in the mod's saved courses; they aren't NPCs that can
be placed in a vanilla Noita map.

## Headless training on Linux (Rosie)

`noita-headless` is a second way to run the game, for clusters. Python launches its own
Noita copies under Wine with a virtual display (`src/noita_rl/platform/linux/`), one per
environment, and trains one agent on all of them (`--num-envs`, Stable-Baselines3 agents).
Instead of the screen strip and key presses, the mod and Python exchange observations and
actions through files, and the game **waits for every action** (`src/noita_rl/channel.py`,
`NoitaAgent.exchange` in `agent.lua`). Updates can take as long as they like, and envs
never run ahead of the agent. This needs Noita's unrestricted mod API, which the launcher
grants only to its private copy of the mod; the installed Windows mod stays sandboxed.

```powershell
uv run noita-rl export-course --slot 1 --out course.json   # a course from your editor saves
```

Setup, the container image and the Slurm job are in `linux/rosie/README.md`.

### Benchmark: scoring on rooms the agent never trained on

Training rooms will change as the curriculum changes, so progress is measured on a
frozen **benchmark suite** instead (`src/noita_rl/benchmark.py`):

```bash
noita-rl benchmark runs/<run>                  # suite movement_v1, 3 attempts per room
noita-rl benchmark --scripted                  # check every room is solvable
```

It starts a headless Noita with only the suite's rooms and plays each one `--episodes`
times without learning. It prints a table and writes the details to
`runs/<run>/benchmarks/<suite>-<time>.json`. The **score** is the mean success rate over
the held-out rooms; `flat` and `step`, which early runs trained on, are shown as controls
(marked `*`) but don't count. A crashed attempt is replayed, not scored.

An agent is scored twice: **sampled**, picking actions at random from its policy as in
training (the headline score), and **greedy**, always taking its most likely action. Both
are printed and saved; `--actions sampled` or `--actions greedy` runs only one. The gap
matters: the first 16-game Rosie agent scored 67% sampled but 14% greedy, because its
most likely action is never "jump".

`movement_v1` has 9 reach-the-goal rooms:

| Room | Difficulty | Test |
|---|---|---|
| `flat` * | 0.0 | walk right |
| `mv_left` | 0.1 | walk left |
| `step` * | 0.2 | 2-tile step |
| `mv_tunnel` | 0.2 | walk under a low ceiling |
| `mv_wall3` | 0.3 | 3-tile wall |
| `mv_wall3_left` | 0.35 | 3-tile wall, going left |
| `mv_lava_gap` | 0.5 | jump a lava pit |
| `mv_ledge` | 0.55 | levitate onto a 6-tile ledge |
| `mv_wall7` | 0.7 | levitate over a 7-tile wall |

The difficulties are hand-assigned tiers (an ordering, not a measured scale). Every room
was solved in the real game by a scripted policy, so a 0% means the agent can't do it,
not that it can't be done. Noita isn't deterministic: the same inputs took 3.7 s one time
and 8 s the next, hence several attempts per room. A suite is frozen: its rooms are
pinned by a hash in `tests/test_benchmark.py`, and changing a room means adding a new
version (`movement_v2`), so scores stay comparable across runs. Once set
up, a run on Rosie is one command:

```bash
cd ~/noita/Noita-mod && NUM_ENVS=16 sbatch --cpus-per-task=36 --mem=48G linux/rosie/train.sbatch
```

On Rosie, 16 games trained PPO at about 58 agent steps/s and cleared both built-in rooms
within 16,384 steps (about 5 minutes, start-up included). Plan on 1.5-2 cores and 2 GB
per game.

### World benchmark: scoring on the real game

The room suites test one skill each. The **world benchmark** asks the question everyone
cares about: how does an agent do in Noita itself? (`src/noita_rl/world.py`,
`mod/files/agent/world.lua`)

```bash
noita-rl benchmark runs/<run> --suite world_v1 --jobs 8      # an agent: sampled and greedy
noita-rl benchmark --scripted --suite world_v1 --jobs 8      # the baselines
noita-rl benchmark --scripted noop --suite world_smoke       # does world mode run here? (2 short games)
```

Each episode is a **new game of the real world**: vanilla terrain, enemies, items and
starting wands, from the normal start, with a frozen world seed. The mod's own world and
rooms are switched off (mode `world`). The episode ends when the player dies or after
the suite's time limit; the death screen never opens. `world_v1` is 16 seeds × 2 games
× 180 s of game time, per action mode.

- **Score: mean underground depth**, in world pixels below the spawn point: the deepest
  point the player reached outside the surface biome around the start (`_EMPTY_` in
  Noita's biome map: the mountain, the slopes, the lake), or 0 if it never left it. Dying
  deep still counts. Depth is the plainest measure of progress in Noita: the Mines, the
  Holy Mountains and every later biome are further down. Walking down the mountain
  outside also gains depth (a few hundred px) without entering the game, which is why
  surface depth doesn't count.
- Reported alongside, not scored: median depth, the share of games that got underground,
  surface depth, the share survived to the time limit, seconds alive, gold, the deepest
  biome, and how far apart the two games of the same seed landed (`repeats differ by`:
  Noita isn't deterministic, so differences smaller than that are noise). Survival and
  gold aren't the score because standing still survives and keeps its gold.
- **Baselines** (`--scripted`): `noop` (do nothing), `random` (uniform random actions,
  seeded by the world), `hop_right` and `hop_left` (hop in one direction forever). An
  agent has learned something about the game when it beats them.
- The game reports the world seed it actually generated; a mismatch with the suite's seed
  stops the benchmark rather than scoring the wrong world.

The agent sees exactly the observation and actions it has in rooms, so any checkpoint can
play. What changes: there is no goal (objective "survive", no goal marker); x and y are
relative to the spawn point (clamped at about ±3,276 px; the real depth comes from a stats
file the mod writes, not from the observation); enemies and gold are the nearest ones
within 256 px; the reward is always 0 (world mode scores, it doesn't train yet). Being
polymorphed (the player entity is replaced) counts as dying.

One game per episode means a game launch per episode (about a minute), so `--jobs` plays
several at once, one process each. The real world is much heavier than a room: software
rendering managed about 15 game frames per second (a quarter of real time), so a 180 s
game takes about 12 minutes on a CPU. Use the GPUs on Rosie (`GPU=1`, see
`linux/rosie/README.md`). Results go to `runs/<run>/benchmarks/world_v1-<time>.json`.
Like the room suites, `world_v1`'s seeds, time limit, games per seed and score are pinned
by a hash (`tests/test_world.py`): changing any of them means `world_v2`.

Results on Rosie (16 games at once on 4 GPUs: about 40 game frames per second each, so a
180 s game takes about 5 minutes; the baselines took 35 minutes, an agent 20). 32 games
per policy:

| Policy | Score (underground depth) | Deepest | Got underground | Surface depth | Survived |
|---|---|---|---|---|---|
| `noop` | 0 px | 0 px | 0 / 32 | 7 px | 100% |
| `random` | 0 px | 0 px | 0 / 32 | 46 px | 100% |
| `hop_left` | 0 px | 0 px | 0 / 32 | 161 px | 91% |
| `hop_right` | **266 px** (repeats differ by 22 px) | 342 px | **32 / 32** | 280 px | 78% |
| `uniform-s0` (best room agent), sampled | 0 px | 0 px | 0 / 32 | 183 px | 84% |
| `uniform-s0`, greedy | 0 px | 0 px | 0 / 32 | 214 px | 69% |

The best room-trained agent (100% on `movement_v1`) never gets underground. It moves with
purpose (it levitates and covers 700-1,700 px) but always heads left, down the mountain
toward the lake, and never finds the Mines entrance. "Hop right forever" falls into the
Mines in every world. That is the gap this benchmark exists to show: the room agent
learned to reach a goal it is shown, and the real game shows no goal. The first number
to beat is `hop_right`'s 266 px.

Three of the 128 baseline games froze mid-game (the game stopped answering; `logger.txt`
showed nothing). Each was restarted and replayed, and every game was scored. Results:
`runs/world/baselines.json` and `runs/baseline/uniform-s0/benchmarks/world_v1-*.json`.

### Generated rooms and the curriculum

Instead of a fixed course, headless training can play a new room every episode, made by
`make_room(track, difficulty, seed)` (`src/noita_rl/generator.py`). Difficulty runs from 0
to 1; the seed picks the layout and whether the goal is left or right. The same three
values always give the same room, and a generated room is never a benchmark room.

```bash
noita-rl room movement 0.6 --count 6            # look at rooms as text (P spawn, G goal, = steel, # rock, ^ lava)
noita-rl room movement 0 --check --difficulties 0,0.5,1 --count 12 --jobs 8   # play them with scripted policies
```

The movement track unlocks obstacles as difficulty rises: walls from 0.1 (1 cell high, up
to 9 at 1.0; above about 3 you must levitate), low tunnels from 0.2, lava pits from 0.4,
the goal on a ledge from 0.5. The goal moves from near the spawn to the far end of the
room by 0.35, and the number of obstacles grows from 0 to 3. The numbers are design
choices, not a measured scale: `--check` and the training logs show how hard a level
really is.

Rooms reach a running game without a restart: `reset(options={"blueprint": room})` on a
`noita-headless` env sends the room's NRE2 blueprint with the reset command on the file
channel, and the mod swaps it into the course. A room the mod can't play starts nothing,
so the reset fails loudly.

The **curriculum** (`src/noita_rl/curriculum.py`) decides which room each episode plays.
A `[curriculum]` table in the config turns it on (see `configs/ppo_curriculum.toml`):

```toml
[curriculum]
rule = "fixed"       # the baseline: never changes
track = "movement"
difficulty = 0.3     # mean difficulty
spread = 0.0         # difficulty ~ uniform(mean - spread, mean + spread); 0.5 at mean 0.5 = all levels
```

Each env draws a task (track, difficulty, seed) at every reset from its own seeded
generator, so every game plays different rooms and a rerun plays the same ones. The rule
lives in the training process: it sees every finished episode (crashes excluded) and may
change the parameters, which are then sent to every env. `fixed` never changes them; an
adaptive rule (raise the difficulty when the agent succeeds, Caleb's learned
difficulty) only has to implement `observe()`.

**Baselines (Dec 2026).** PPO, 16 games, 500k steps, 2 seeds per arm, then the
benchmark (held-out rooms; sampled / greedy actions):

| Trained on | Seed 0 | Seed 1 |
|---|---|---|
| course `flat,step` (the old setup) | 62% / 57% | 57% / 57% |
| fixed difficulty 0.2 | 71% / 57% | 62% / 57% |
| fixed difficulty 0.5 | 52% / 43% | 10% / 14% |
| fixed difficulty 0.8 | 100% / 86% | 100% / 100% |
| uniform over 0..1 | 100% / 100% | 100% / 100% |

Generated rooms beat the old course once they're hard enough. `uniform` also succeeded
on 90% or more of its own rooms in every difficulty band, so the generated rooms are
learnable at every level (`noita-rl room --check` found a scripted solution for 257 of
264 sampled rooms; the scripts never pause to refuel levitation). Both `uniform` and
`fixed 0.8` max out `movement_v1` at 500k steps, so this benchmark can no longer tell
better rules apart at that budget: compare them earlier in training, or add a harder
`movement_v2`. Earlier in training they do differ (seed 0, sampled score of each 50k
checkpoint, from `linux/rosie/curve.sbatch`):

| Trained on | 50k | 100k | 150k | 200k | 300k | 350k | 500k |
|---|---|---|---|---|---|---|---|
| course `flat,step` | 38% | 67% | 71% | 67% | 71% | 57% | 62% |
| fixed 0.8 | 33% | 71% | 71% | 71% | 86% | 100% | 100% |
| uniform | 71% | 71% | 62% | 100% | 100% | 100% | 100% |

So the number for a new rule to beat is steps-to-100%: about 200k for uniform.

Difficulty 0.5 failed for reasons other than difficulty (found with
`python linux/rosie/why.py runs/<run>`): seed 0 only learned to go left (97% on left
rooms, 16% on right); seed 1 kept dying in lava. Damage costs -0.2 on every frame the
player loses HP, and every frame costs -0.001; in that run deaths averaged -5.7 and
timeouts -12.6, so dying was the cheaper way out of a room it couldn't solve.

```bash
GPU=1 CONFIG=configs/ppo_curriculum.toml NUM_ENVS=16 EXTRA='--set curriculum.difficulty=0.6' \
  sbatch --gres=gpu:t4:1 --cpus-per-task=32 --mem=48G linux/rosie/train.sbatch
sbatch linux/rosie/run.sbatch benchmark runs/<run>     # then score it on the held-out rooms
```

### Levels: any material, entity and size

Editor rooms (`NRE2`) hold 8 materials, 3 entities and one 32 x 20 grid. **Levels**
(`src/noita_rl/levels/`, played by `mod/files/level/level.lua`) are the general form:

- any Noita material by name (`lava`, `acid`, `templebrick_static`, `snow_sticky`, ...);
- any entity file as an enemy, gold or prop (`data/entities/animals/shotgunner_weak.xml`);
- any size up to 96 x 64 cells of 4 or 8 px;
- a time limit in seconds, starting HP and wands with chosen spells;
- a main objective plus required extras, e.g. reach the exit *and* collect every nugget.

A level is saved as JSON whose `rows` are ASCII art with a legend, so you can read and
edit it by hand:

```json
{"name": "lava_walk", "cols": 40, "rows": ["====...", "=..^^..="], "legend": {"=": "steel_static", ".": "air", "^": "lava"},
 "spawn": [28, 140], "goal": [280, 112, 312, 144], "objective": "reach_goal", "require": ["collect_gold"],
 "seconds": 45, "entities": [{"role": "gold", "path": "data/entities/items/pickup/goldnugget_50.xml", "x": 100, "y": 90, "gold": 50}]}
```

The game gets a level as one line of text (`NRL1`). Its terrain is stamped from strips of
one key colour, recoloured to each material at load time. The headless env writes the
line to `noita_rl_level.txt` in the channel directory and sends `@noita_rl_level.txt`
with the reset command. `noita-rl level convert` turns editor rooms into level files with
nothing lost; they play exactly as before.

`noita-rl catalog --game-dir <Noita>` reads the game's `data.wak` and lists every material
(what kind it is: solid, liquid, powder, gas, rigid body; whether it hurts), every enemy
(HP, and the first biome it appears in) and each biome's spawn tables and pixel scenes.
The repository ships the result in `src/noita_rl/levels/data/catalog.json`.

### Skills: generated levels that teach one thing, then combine

`make_level(LevelTask(skill, difficulty, seed, mix=, natural=))`
(`src/noita_rl/levels/compose.py`) builds a level from small pieces (motifs). Each skill
has its own pieces:

| Skill | Objective | Teaches |
|---|---|---|
| `jump` | reach the goal | steps, low walls, dips, low tunnels |
| `fly` | reach the goal | levitation: tall walls, ledges up, climbs |
| `hazard` | reach the goal | lava, then acid (0.5) and toxic sludge (0.8) pits and stepping stones |
| `descend` | reach the goal | drops and platforms down, with pools below from 0.6 |
| `collect` | collect the gold | nuggets placed higher and further away, plus an exit from 0.6 |
| `evade` | reach the goal | enemies from the Mines spawn table along the way (ranged ones more often as it gets harder) |
| `survive` | survive | an arena with enemies until the time runs out |
| `combat` | kill all | needs fire and aim actions, which the agent doesn't have yet |

- **Difficulty** (0..1) makes each piece bigger and adds more of them.
- **Mix** (0..1) adds pieces from other skills the agent already knows: terrain from the
  movement skills, gold to collect as an extra requirement, enemies on the way.
- **Naturalness** (0..1) turns steel boxes into rock caves: uneven floors, hanging
  ceilings, side pockets, veins of dense rock and buried coal and soil.

Every level is checked before use. `src/noita_rl/levels/reach.py` searches the level
with a 1 x 2 cell body that can jump and levitate (up to 11 cells before it must land),
and the level is redrawn unless the goal, every nugget and every enemy can be reached. The
check accepts every `make_room` room (all solved in the game by scripted policies) and
refuses sealed goals, walls of 12 cells or more and buried gold.

```bash
noita-rl level skills                                          # the table above
noita-rl level show hazard 0.7 --natural 0.6 --mix 0.5 --mix-skills jump=0.8,collect=0.6
noita-rl level save fly 0.5 --count 10 --out rooms/levels/generated
noita-rl level check rooms/levels/*.json
```

**Hand-built rooms join in** through `rooms/library.toml`, which tags rooms with the
skills they teach and a difficulty. With `library = 0.2` in the curriculum, a fifth of the
levels near that difficulty use one of them, either alone or as one piece of a longer
level. `noita-rl level library` checks the manifest. Rooms that make good segments have
the spawn on the left, the goal on the right and plain side walls.

**The `skill_ladder` curriculum** (`configs/ppo_skills.toml`; `configs/toy_skills.toml`
runs it on the toy env in about a minute):

1. It teaches the skills in `order`, two at a time (`max_active`), starting each at
   difficulty `start`.
2. It adapts after every room (`adapt = "attempts"`). A failed room is played again, up
   to `attempts` tries (5). Solved in 1 try, the skill's next room is `step` harder;
   solved in 2 (`easy`), half a step harder; solved later, the same; never solved,
   `step` easier. When a skill reaches `unlock_at`, the next one starts. `master` rooms
   in a row at 1.0, each solved within `easy` tries, master it.
   (`adapt = "window"` instead decides every `window` episodes from the success rate:
   `promote` or better raises the difficulty, `demote` or worse lowers it.)
3. As the share of all steps done grows past `mix_from` and `natural_from`, levels mix in
   the mastered skills and become more cave-like, up to `mix_max` and `natural_max`.
4. A share `replay` of episodes replays a mastered skill at a random difficulty, so the
   agent doesn't forget it.

The ladder's state is saved as `curriculum.json` with each checkpoint, and `--resume`
continues from it. Every episode row in `episodes.csv` records its `skill`, `difficulty`,
`mix`, `natural`, `replay`, which try of its room it was (`room_try`) and whether the room
is finished (`room_done`); `metrics.csv` tracks each skill's difficulty
(`curriculum/skills/<skill>`) and overall `curriculum/progress`.

The fixed rule works on the skills track too, for baselines:

```toml
[curriculum]
rule = "fixed"
track = "skills"
skills = ["jump", "hazard"]
difficulty = 0.5
mix = 0.3
natural = 0.3
```

**Playing the curriculum yourself.** With Noita closed:

```bash
uv run noita-rl level course --dry-run          # the 12 levels, as text
uv run noita-rl level course --human            # write them to course slot 9; Mode = Human
```

Start a new game and you play the levels as a course. The last three are pieces of the
real Mines at difficulty 0.9 to 1.0 (`--areas`): the HUD shows each level's name
(`c05_fly_d99`: skill and difficulty) and all of its objectives; failing restarts the
level and **Skip room** moves on. By default the course is a tour of the `skill_ladder`
curriculum: it runs the ladder with a learner that passes every level and takes one level
at each twelfth of its progress, so the first levels teach one skill in steel boxes and
the last ones mix skills in caves. Other courses:

```bash
uv run noita-rl level course --config configs/ppo_skills.toml --seed 3      # that config's ladder, other levels
uv run noita-rl level course --skills hazard,collect --difficulties 0.3,0.7,1 --mix 0.5 --natural 0.8
uv run noita-rl level course --files rooms/levels/generated/*.json --slot 8
```

It writes only the course slot and its rooms (and, with `--human`, Mode and Course to
play) into `mod_settings.bin`. It keeps a backup as `mod_settings.bin.bak` and removes
levels from earlier runs that no course uses any more. Switch Mode back to Room editor in
Mod settings to edit again. Under WSL, pass `--settings
/mnt/c/Users/<you>/AppData/LocalLow/Nolla_Games_Noita/save00/mod_settings.bin`.

**Difficulty 0.9 to 1.0: the real Mines.** From difficulty 0.9 a level is a piece of the
game's own Mines (`src/noita_rl/levels/biome.py`), built the way Noita builds it.
`data/wang_tiles/coalmine.png` is a herringbone wang tile template: a port of Sean
Barrett's public-domain `stb_herringbone_wang_tile` lays out its tiles, one template
pixel per 10 px cell. Each colour then becomes what the game makes of it:

- materials (wood beams, oil, water, toxic sludge);
- the biome's rock, mixed from soil, sand, coal and wet rock as `data/biome/coalmine.xml`
  says;
- small and big enemies from the Mines spawn tables at the template's spawn points, more
  of them deeper down as in `coalmine.lua`.

The player starts near the top and the goal is as deep below as the player can reach. The
area grows from 52 x 40 cells (520 x 400 px) at 0.9 to 96 x 72 (960 x 720 px) at 1.0, with
more enemies. Collect levels add gold, survive levels have no exit, evade levels have
more enemies. The templates are read from your Noita install at run time (`NOITA_DIR`,
or the default Steam folder; `noita-headless` sets it from its game directory), so no
game files are copied into this repository. Without an install, 0.9+ falls back to
generated caves. Not reproduced yet: pixel scenes (structures, oil tanks, altars), items,
lamps and props.

**Starting inventory.** Every generated level gives the player one of the inventories a
new game of Noita can start with (`src/noita_rl/levels/inventory.py`, from the game's
`starting_wand.lua`, `starting_bomb_wand.lua` and `potion_starting.lua`):

- a Bolt staff: 2 to 3 slots, 80 to 130 mana. Its spell is Spark bolt, 1 to 3 copies, or
  in 49% of games one of Spitter, Bouncing burst or Bouncy orb.
- a Bomb wand: 1 slot. Its spell is Bomb, or in 49% of games one of Bomb, Dynamite, Mine,
  Rocket or Grenade.
- a flask of water, mud, swamp water, salt water, swamp, snow, blood, acid, or one of the
  rarer liquids, with the game's odds.

The mod loads the vanilla wands, drops their own random rolls and applies the level's
(`mod/files/editor/loadout.lua`). Rooms are always at midday with a clear sky: the mod
stops Noita's day/night cycle, which used to make rooms go dark a few minutes into a run.

**Toward the real game.** Level sizes, enemies and materials are no longer tied to the
editor, so a level can be as large and natural as a piece of the Mines. Two steps
remain. First, stamping the game's own pixel scenes, listed in the catalog, into levels.
Second, an observation that sees beyond 256 px; until then, positions in large levels
exceed the sensors' usual range.

## Scope and limitations

This version is a bounded room editor, not an infinite-world paint tool. The in-game
editor offers eight materials, three entity types and one goal rectangle per room;
levels (above) have no such limit but are made in Python or as JSON, not in the editor. Editing happens
on a blueprint canvas; liquids and combat simulate when testing. There is no
in-game import of JSON, and no reward or loadout editor yet. The blueprint is
durable, but undo history is per run. Other mods that replace world generation or
player behavior may interfere.

## Implementation and verification

- `mod/init.lua`: world-generation overrides; picks editor or RL-agent mode.
- `mod/settings.lua`: the **Mode** setting.
- `mod/files/editor/model.lua`: blueprint operations, validated save format (`NRE2`,
  still reads `NRE1`), task validation, courses and rewards.
- `mod/files/level/level.lua`: levels (`NRL1`): decoding, scoring and building any material.
- `mod/files/editor/loadout.lua`: the starting wand and HP for each room attempt.
- `mod/files/editor/editor.lua`: GUI, persistence, controls, scored play tests, courses,
  Human and RL agent modes.
- `mod/files/agent/agent.lua`: agent sensors, telemetry strip, overlay and numpad commands.
- `mod/files/editor/biome_map.lua`, `biomes.xml`, `empty.xml`: isolated empty world.
- `mod/files/editor/terrain/`: native Noita material-color tile scenes.
- `mod/files/editor/ui/`: canvas swatches.
- `src/noita_rl/env.py`: the live-game environment (telemetry strip in, posted keys out).
- `src/noita_rl/envs/`: environment registry and the toy environment.
- `src/noita_rl/agents/`: the `Agent` interface, registry, and the algorithms.
- `src/noita_rl/training/`: experiment configs, the Trainer loop, run logging.
- `src/noita_rl/train.py`, `evaluate.py`, `compare.py`: the `train`, `evaluate`, `compare` commands.
- `src/noita_rl/platform/linux/instance.py`, `src/noita_rl/provision.py`,
  `src/noita_rl/channel.py`: headless Noita under Wine, its pre-written settings, and
  the lockstep file channel.
- `linux/Dockerfile`, `linux/rosie/`: the container image and the Rosie scripts.

```powershell
uv run pytest
uv run ruff check src tests
```

Editor tests run the Lua 5.1 code with mocked Noita APIs to verify blueprint
round-trips, invalid saves, painting, player spawn protection, play/reset, save/load,
fatal-damage recovery, goal zones, scored play tests, saving rooms for courses, courses,
Human and RL agent modes, and `install-mod`. They also check Lua syntax and terrain asset colors.
Agent tests train, checkpoint and reload every registered agent on the toy env, and
check that the from-scratch template learns. These tests do not replace an in-game check of rendering, biome generation,
physics, and input on your Noita build.
