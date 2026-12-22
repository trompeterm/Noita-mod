# rooms

Training samples **skills** caves, not a two-room course. Skills: `gap`, `lava`, `water`, `enemies`, `gold`. Difficulty grows the grid (`32×20` … `128×64`). Compose mixes two skills. Held-out seeds are `9000–9009`.

The in-game editor still paints **32×20** / 8 px cells. Same eight materials and three objects as the catalog. Objectives and times: [agents.md](../agents.md). Amounts stay in Lua.

## Generate and inspect

```bash
uv run noita-rl room preview --seeds 4 --difficulties 4
uv run noita-rl room bank --seeds 32
uv run noita-rl room show gap
uv run noita-rl room encode flat --out output/flat.json
```

Blueprints are `NRE2:` (fixed 32×20) or `NRE3:` (width×height). `room show` prints size, objective, spawn, goal. Do not copy the wire format.

Dump names: `flat`, `step`, `lava`, `water`, `enemies`, plus skill names.

## Train and score

Default: `--course skills`. A JSON course is `{"rooms": ["NRE3:…", …]}`.

```bash
uv run noita-rl train --config configs/reinforce_headless.toml
COURSE=lava EXTRA='--probes' sbatch rosie dump
uv run noita-rl compare /data/ai_club/noita-rl/runs/<user>/<run>
```

`compare` splits `episodes.csv` by `reason` and `skill`. `--probes` walks idle/left/right and reports living cost, shaping, and per-course rules (lava hurts, gold pays). One seed is a debug run.

Hand rooms: [editor.md](editor.md). Cluster: [rosie.md](rosie.md).
