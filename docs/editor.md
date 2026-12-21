# In-game room editor

Visual room authoring inside Noita: paint terrain, place spawns and goals, play-test, and build courses. Game laws (objectives, episode events) are in [agents.md](../agents.md).

## Install the mod

Copy `game/mod/` into Noita's `mods/noita_rl` directory (or run `noita-rl settings install`). Start Noita, enable the mod, and pick **Room editor** mode under mod settings.

## Room authoring (files for training)

Headless training reads **JSON course files** (NRE2 blueprint strings). See [ROOMS.md](ROOMS.md).

```bash
uv run noita-rl room encode flat --out courses/flat.json
uv run noita-rl train --config configs/reinforce_headless.toml --course courses/flat.json
```

## Editing

The canvas is a 32 × 20 grid of 8-pixel tiles (256 × 160 world pixels).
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
- **Delete blueprint slot** clears the selected blueprint slot after confirmation.

### The task: what the agent must learn

- **Goal zone**: drag a rectangle on the canvas (cells marked **G**).
- **Objective** (click to cycle): reach goal, kill all, collect gold, or survive.
- **Time limit** (click to cycle): 10–120 seconds → episode `max_steps` at 60/s.
- **Room name**: lowercase identifier for courses (`lesson_01`, etc.).

Play test and **Save for courses** refuse rooms that can't be scored.

## Play testing

**Play test** reconstructs the blueprint, spawns objects, and scores like an agent episode.
**Return to editor** does not mutate the blueprint from combat or liquids.

## Courses

Up to 12 rooms in order; **Play course** lays them along the world X axis.
**Save for courses** publishes a room by **Room name**; course slots 1–9 store ordered lists.

### Human mode and RL agent mode

In mod settings, **Mode**: Room editor, Human (play a saved course), or RL agent (external policy).

Room data lives in `mod_settings.bin`. `uv run noita-rl mod-settings show` lists saved rooms when run where that file exists (`--path` to override the file location).

## Scope

Eight materials, three entity types, one goal rectangle per room. No in-game JSON import yet.
See `game/mod/files/editor/` and `game/mod/files/env/` for Lua layout.