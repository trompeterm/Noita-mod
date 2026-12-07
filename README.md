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
  in Noita's mod settings across new games and mod reinstalls. They are local to
  your Noita settings, not files inside this repository. A completed paint stroke,
  loading, undoing, and entering play-test save the working draft.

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

**Clear** empties the course.

### Courses live in the repository

Courses are kept in the repository's `courses/` folder, one `courses/<name>.json` per course,
so everyone trains on the same ones. There are no private course slots.

- **Saving:** type a name in the **Course name** box (a-z, 0-9, `_`, starting with a letter) and
  click **Save course**. The mod is sandboxed and can't write files, so the course waits in your
  Noita settings until you close Noita and run `uv run noita-rl install-mod`. That writes it to
  `courses/<name>.json`. Then commit it like any other file. Once the installed mod has it, the
  waiting copy is removed automatically.
- **Loading:** the course button in the COURSE row steps through the repository's courses, then
  any saved ones still waiting (marked *Saved, not in repo yet*). **Load course** puts the course
  in the editor with its name, and copies a repository course's rooms into your room library so
  you can edit them. If you already have a room with the same name but a different layout, yours
  is kept and the message says so.
- **Getting teammates' courses:** pull, then run `uv run noita-rl install-mod` with Noita closed.
  It bundles every `courses/*.json` into the installed mod and checks each file first: a broken
  course file stops the install with a message.

`install-mod` never overwrites a course someone else may have changed. If `courses/<name>.json`
already exists with different rooms, yours is skipped with a message. Then keep theirs, save
yours under another name, or replace it on purpose:
`uv run noita-rl courses export --name <name> --overwrite` (which keeps the file's description).

```powershell
uv run noita-rl install-mod                 # saved courses -> courses/, all courses -> the mod
git add courses/                            # commit and push new courses as usual
uv run noita-rl courses list                # repository courses + ones waiting to be added
uv run noita-rl courses export              # just the saving part, without installing
uv run noita-rl courses remove-old-slots    # delete numbered slots from earlier versions
```

Each file embeds every room's full blueprint, so a course plays the same for everyone,
whatever rooms they have locally. Each room also gets a text preview (`P` player, `G` goal,
`=` steel, `#` rock, `L` lava, `S`/`Z` enemies, `g` gold), so a pull request shows what changed.
Named course slots from earlier versions are still copied to `courses/` once, so nothing is
lost. Unnamed ones are listed until you delete them with `courses remove-old-slots`, which
backs up Noita's settings file first and needs Noita closed.

### Playing a course (Human mode)

In **Mods > Noita Room Editor > Mod settings**:

- **Mode**: *Room editor*, *Human* (play a course without the editor) or *RL agent*.
- **Course to play**: click to step through the repository's courses, then saved ones not in
  the repository yet. Right-click goes back.

Both apply when you start a new game. In Human mode the course starts immediately;
finishing it starts it again from room 1, and **Restart course** and **Skip room** are always
available. Switch **Mode** back to **Room editor** to edit.

The course being edited is saved as the `noita_rl.course` mod setting, waiting courses as
`noita_rl.course_saved_<name>`, and each room's editable layout as `noita_rl.room_<id>`. All of
these live in Noita's mod settings file,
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
  room N (`N` then **+** does the same with a random goal position), **Enter** or **.** restarts the current room, and **\*** toggles the overlay. You can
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
  - levitation energy left and its maximum (the fly meter)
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

### Making sure it learns the skill, not the rooms

A policy network has no memory between attempts, but it can still memorize *rooms*: the
terrain rays tell it which room it's in, so "in this room, go to that corner" works whenever
the goal never moves. These env options (for both `noita` and `toy`) take that shortcut away:

- `room_order = "random"`: every reset picks a course room at random, instead of advancing on
  success and retrying on failure. This also gives later rooms as much practice as early ones.
- `random_goals = true`: every attempt moves the goal to a random spot of the same size. It
  only covers air, is reachable from the spawn through air, and is at least 4 tiles from the
  spawn. The saved room is unchanged. In game, the overlay's green dot shows the moved goal.
- `hide_position = true`: the agent's absolute x, y become 0, so it has to use relative
  sensors (goal offset, rays). The observation keeps its size, so checkpoints stay compatible.

```powershell
uv run noita-rl train --config configs/ppo_generalize.toml
uv run noita-rl evaluate runs/<run> --set random_goals=true    # test any run on moved goals
```

On the toy rooms, a PPO agent trained with the fixed goal reached it 100% of the time, but only
23% of the time once the goal moved. One trained with random goals and a hidden position
reached it 100% of the time either way (40,000 steps each).

### Experiment configs

A config in `configs/` records exactly what was run: agent, env, steps, seed, and their
parameters (`agent_params`, `env_params`). Flags override the file, and `--set key=value`
overrides anything (values are TOML: `1e-3`, `true`, `[64, 64]`, `'text'`). Parameter names
are checked, so a typo like `learnig_rate` stops training before it starts.
`configs/toy_smoke.toml` is a seconds-long sanity check for a new algorithm.

### What a run writes

Each run gets a new `runs/<time>-<agent>-<env>/` directory:

- `config.json`: the resolved config, including every default.
- `episodes.csv`: one row per room attempt (room, result, return, length, game time).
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
In RL agent mode, holding jump or up in mid-air with an empty fly meter costs an extra
0.002 per frame (`EditorModel.empty_fly_penalty`; 0 disables it). Those inputs do nothing,
so this only discourages wasted presses: flying with energy left costs nothing extra. The
agent sees the meter as the last value of its observation. When sensors are added like
this, older checkpoints still load: the new inputs start with weight 0, so the resumed agent
behaves exactly as before until training teaches it to use them.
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
```

This never trains or saves weights. By default it samples actions from the policy, as
training does, so it behaves like the agent you saw training. `--deterministic` always takes
the single most likely action instead. That shows whether the policy has really settled: a
policy that still relies on randomness can get stuck, for example walking into a wall forever,
because its top choice there never changes the situation. If the two modes differ a lot,
train longer, or lower `ent_coef` so the policy commits.
`--output eval.csv` saves per-attempt results. Action timing comes from the run's config
(fallback: 4 frames); `--action-repeat` overrides it. Ctrl+C stops and releases controls.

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
- `mod/files/agent/agent.lua`: agent sensors, telemetry strip, overlay and numpad commands.
- `mod/files/editor/biome_map.lua`, `biomes.xml`, `empty.xml`: isolated empty world.
- `mod/files/editor/terrain/`: native Noita material-color tile scenes.
- `mod/files/editor/ui/`: canvas swatches.
- `src/noita_rl/env.py`: the live-game environment (telemetry strip in, posted keys out).
- `src/noita_rl/envs/`: environment registry and the toy environment.
- `src/noita_rl/agents/`: the `Agent` interface, registry, and the algorithms.
- `src/noita_rl/training/`: experiment configs, the Trainer loop, run logging.
- `src/noita_rl/courses.py` and `courses/`: shared courses (`noita-rl courses`).
- `src/noita_rl/train.py`, `evaluate.py`, `compare.py`: the `train`, `evaluate`, `compare` commands.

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
