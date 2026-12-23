# rooms

Train, dump, play, and reset are vanilla mines. Reset is a process kill and a live forest spawn (`y<0`, `depth` 0). There is no cave catalog, no NRE3 room, and no `course=skills`.

The in-game editor still paints **32×20** / 8 px cells for overlay work. Objectives and times: [agents.md](../agents.md). Amounts stay in Lua.

```bash
uv run noita-rl train --config configs/ppo_mines.toml
sbatch rosie dump
uv run noita-rl compare /data/ai_club/noita-rl/runs/<user>/<run>
```

`compare` splits `episodes.csv` by `reason`. One seed is a debug run.

Hand rooms: [editor.md](editor.md). Cluster: [rosie.md](rosie.md).
