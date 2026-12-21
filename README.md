# Noita Room Editor

An in-game visual room editor for Noita. Paint a room, place the player and enemies,
save a blueprint, and play-test it without editing JSON. Chain rooms into courses, then
train an RL agent on Rosie (see **Develop and train on Rosie**).

## Develop and train on Rosie

Development and training run on [Rosie](https://hpc.msoe.edu/) (Slurm + Singularity). Python
launches headless Noita instances under Wine—one per parallel environment—and trains one
agent on all of them (`noita-headless`, Stable-Baselines3).

Instead of drawing a telemetry strip for screenshots, the mod and Python exchange
observations and actions through files, and the game **waits for every action**
(`src/noita_rl/channel.py`, `NoitaAgent.exchange` in `mod/files/agent/agent.lua`). Policy
updates can take as long as they need; envs never run ahead of the agent.

- **Setup, container image, Slurm job:** [`linux/rosie/README.md`](linux/rosie/README.md)
- **Default experiment config:** [`configs/ppo_headless.toml`](configs/ppo_headless.toml)
- **Launch a run** (after one-time setup in the Rosie README):

```bash
cd ~/noita/Noita-mod && NUM_ENVS=16 sbatch --cpus-per-task=36 --mem=48G linux/rosie/train.sbatch
```

Plan on about 1.5–2 cores and 2 GB RAM per game. Room and course JSON in `rooms/` and
`courses/` is what headless training uses; author them with the in-game editor (below)
and sync into the repo.

## Room authoring (Windows shim)

Interactive editing needs a normal Noita install with this mod. That step is done on
Windows today; commit the exported JSON and train on Rosie.

1. Python 3.12+ and uv on the authoring machine: `uv sync`, then
   `uv run noita-rl install-mod` (or copy `mod/` into Noita's `mods/noita_rl/`).
2. Close and reopen Noita. Enable **Noita Room Editor**, disable other world-generation
   mods, restart with mods active. **New Game** → **Room Editor**.
3. Design rooms and courses in-game (see **Editing**, **Courses**, **Play testing**).
4. **Sync to repo:** from the repo root run `uv run noita-rl sync-rooms --on-request` and
   click **Sync rooms to repo** in the editor, or use `sync-rooms` / `sync-rooms --watch`
   for a one-off or continuous copy. Named rooms go to `rooms/`, blueprint slots to
   `rooms/editor/`, courses to `courses/`. For headless runs you can instead
   `uv run noita-rl export-course --slot 1 --out course.json`, commit the file, and set
   `env_params.course` in your config (see the Rosie README).

No Python process is required while playing.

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

## Courses: several rooms in one map

**Delete saved room** removes the selected named room from the library and from
every course that uses it. If that leaves a saved course slot empty, the slot is
cleared. **Delete course slot** clears the selected saved course and keeps its
rooms in the library. Click **Confirm delete** to complete either action.

A course is an ordered list of saved rooms, up to 12. **Play course** places every
room in the world in a row, 512 pixels apart: room 1 sits where the editor canvas is,
room 2 starts at x = 512, and so on. You start in room 1. Each room is scored like a
play test:

- **Success** teleports you to the next room with a fresh loadout, full HP and its own timer.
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

Room and course data live in Noita's mod settings file (`mod_settings.bin` under your
save). `uv run noita-rl debug-status` lists everything the mod has saved on the authoring
machine. Every room uses a 4 HP player with a starter wand and the objective's default
rewards (`EditorModel.rewards` in `mod/files/editor/model.lua`).

## RL agent mode

In **RL agent** mode the course layout matches Human mode, but an *episode* is one attempt
at one room while an external policy chooses actions.

- **Episodes.** A room ends with success, death, leaving the room, or timeout, scored the
  same way as a play test. The result is held on screen for 30 frames with the player frozen.
  Then the next room starts after a success, or the same room after a failure.
- **Rewards** use the objective's defaults (`EditorModel.rewards`): a per-step cost, damage,
  gold, kills, and a bonus on success. For **Reach goal**, reach-goal rooms also add
  `0.01 * (previous_distance - current_distance)` each frame (straight-line distance to the
  goal rectangle). `EditorModel.goal_progress_scale` in `model.lua` controls the strength (0
  disables it). Reward defaults live in `mod/files/editor/model.lua`.
- **Overlay** (Mod settings **Agent overlay**, or numpad \* in live-game setups): ray hits,
  goal, enemies, gold, and a sensor readout.

On Rosie, headless instances use the same course protocol and observations via the file
channel (`src/noita_rl/telemetry/agent_packet.py` defines the sensor layout). The default
actions are idle, left, right, levitate, left + levitate, and right + levitate.

## Training agents

On Rosie, install training deps inside the team container (see the Rosie README) or with
`uv sync --extra training` in your clone when running locally on the cluster.

Training is built from three interchangeable parts:

- **Agent**: the algorithm (`src/noita_rl/agents/`). `noita-rl agents` lists them:
  `ppo`, `a2c`, `dqn` (Stable-Baselines3), `reinforce` (template for your own), and `random`.
- **Environment**: `noita-headless` (many Wine games on Rosie) or `toy` (fast sanity check).
  Both use the same observations, actions, rewards and episode endings.
- **Trainer** (`src/noita_rl/training/trainer.py`): logging, checkpoints, Ctrl+C, resume.

```bash
uv run noita-rl train --config configs/toy_smoke.toml              # seconds-long algorithm check
uv run noita-rl train --config configs/ppo_headless.toml --num-envs 4   # headless (paths via env or Rosie job)
uv run noita-rl compare runs/*                                     # which run did best?
uv run noita-rl evaluate runs/<run> --env toy --episodes 20        # replay on toy
```

Slurm jobs set paths and call train with `configs/ppo_headless.toml`; see
[`linux/rosie/train.sbatch`](linux/rosie/train.sbatch).

### The toy environment

`toy` is a crude, deterministic 2D platformer with Noita's room size, sensors, movement
actions and reach-goal rewards. It runs thousands of steps per second. It is not a Noita
simulator: it answers "does my algorithm learn at all, and does it save and load?"
before cluster time. Layouts include `flat`, `step`, `gap`, and `wall` (see
`--set "env_params.layouts=['flat','step']"`).

### Experiment configs

A config in `configs/` records agent, env, steps, seed, and parameters (`agent_params`,
`env_params`). Flags override the file; `--set key=value` overrides anything (values are
TOML). `configs/toy_smoke.toml` is a quick sanity check; `configs/ppo_headless.toml` is
the usual Rosie production run.

### What a run writes

Each run gets a new `runs/<time>-<agent>-<env>/` directory (on Rosie, often under the
team shared folder—see the Rosie README):

- `config.json`: the resolved config, including every default.
- `episodes.csv`: one row per room attempt (room, result, return, length, game time).
- `metrics.csv`: whatever the agent's `update()` reported (loss, entropy, ...).
- `checkpoints/step_N/` and `latest/`: saved agents. `evaluate`, `--resume` and `compare`
  accept a run directory and use its latest checkpoint.

Ctrl+C or an error still saves `latest/`. Continue with
`train --resume runs/<run> --steps 50000` (new output directory; step count continues).

### Evaluating a saved agent

```bash
uv run noita-rl evaluate runs/<run> --episodes 10
uv run noita-rl evaluate runs/<run> --env toy --room 2 --episodes 20
```

This never trains or saves weights. `--output eval.csv` saves per-attempt results.
Action timing comes from the run's config (default `action_repeat` 4).

### Adding your own algorithm

1. Copy `src/noita_rl/agents/reinforce.py` to `src/noita_rl/agents/my_algo.py`. Every file
   in that folder is loaded automatically.
2. Rename the class, and change the decorator to `@register_agent("my_algo")`.
3. List every hyperparameter with its default in `defaults`, and small fast values in
   `test_overrides`.
4. Implement `act`, `observe`, `ready_to_update`, `update`, `save_weights` / `load_weights`;
   optionally `end_episode_early()`.
5. Run `uv run pytest tests/test_agents.py` (or pytest inside the container on Rosie).
6. Run `uv run noita-rl train --config configs/toy_smoke.toml --agent my_algo`, then
   `noita-rl compare runs/*`, then a headless run on Rosie.

To wrap another Stable-Baselines3 algorithm, subclass `SB3Agent` in
`src/noita_rl/agents/sb3.py`, as `PPOAgent`, `A2CAgent` and `DQNAgent` do.

These policies control the player in the mod's courses; they aren't NPCs in a vanilla map.

## Scope and limitations

This version is a bounded room editor, not an infinite-world paint tool. It offers
eight materials, three entity types and one goal rectangle per room. Editing happens
on a blueprint canvas; liquids and combat simulate when testing. There is no
in-game import of JSON, and no reward or loadout editor yet. The blueprint is
durable, but undo history is per run. Other mods that replace world generation or
player behavior may interfere.

## Implementation and verification

- `mod/init.lua`: world-generation overrides; picks editor or RL-agent mode.
- `mod/settings.lua`: the **Mode** setting.
- `mod/files/editor/model.lua`: blueprint operations, validated save format (`NRE2`,
  still reads `NRE1`), task validation, courses and rewards.
- `mod/files/editor/loadout.lua`: the starting wand and HP for each room attempt.
- `mod/files/editor/editor.lua`: GUI, persistence, controls, scored play tests, courses,
  Human and RL agent modes.
- `mod/files/agent/agent.lua`: agent sensors, overlay, lockstep exchange (headless).
- `mod/files/editor/biome_map.lua`, `biomes.xml`, `empty.xml`: isolated empty world.
- `mod/files/editor/terrain/`: native Noita material-color tile scenes.
- `mod/files/editor/ui/`: canvas swatches.
- `src/noita_rl/env.py`: headless and legacy live-game environments.
- `src/noita_rl/envs/`: environment registry (`noita-headless`, `toy`).
- `src/noita_rl/agents/`: the `Agent` interface, registry, and the algorithms.
- `src/noita_rl/training/`: experiment configs, the Trainer loop, run logging.
- `src/noita_rl/train.py`, `evaluate.py`, `compare.py`: CLI commands.
- `src/noita_rl/platform/linux/instance.py`, `src/noita_rl/provision.py`,
  `src/noita_rl/channel.py`: headless Noita under Wine and the lockstep file channel.
- `linux/Dockerfile`, `linux/rosie/`: container image and Rosie scripts.

From your repo clone on Rosie:

```bash
singularity exec /data/ai_club/noita-rl/noita-headless.sif env PYTHONPATH=src python -m pytest
uv run ruff check src tests
```

Editor tests run the Lua 5.1 code with mocked Noita APIs. Agent tests train every
registered agent on the toy env. Use play-test in the editor on the authoring shim to
validate rendering and lessons before long headless jobs.