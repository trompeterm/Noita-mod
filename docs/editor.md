# In-game editor

Paint a 32×20 room inside Noita, play-test it, save a course. Training does not need this: default `course = skills` is PCG. Wire format and CLI: [rooms.md](rooms.md). Laws: [agents.md](../agents.md).

## Install

Copy `game/mod/` to Noita `mods/noita_rl` (`uv run noita-rl settings install`). Enable the mod. Mode: Room editor, Human, or RL agent.

## Paint

Left: material. Click/drag paint; right-click erases. **P** is spawn (air in that cell and the one above). Objects: slime, zombie, gold; one per cell. Undo is 50 deep. Slots 1–3 save/load in `mod_settings.bin`.

**Goal zone** (G), **Objective**, **Time limit**, **Room name** (`lesson_01`). Play test and **Save for courses** refuse an unscorable room.

**Play test** scores like an agent episode. **Play course** lays up to 12 named rooms on X. `uv run noita-rl mod-settings show` lists what the bin holds (`--path` to override).
