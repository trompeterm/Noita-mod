# Room files (authoring)

Training uses **NRE2** blueprints—the same strings the in-game editor saves.

## Grid

- **32 × 20** cells, **8 px** per cell (**256 × 160** world pixels).
- **Materials** (tile id): `1` air, `2` rock, `3` wood, `4` steel, `5` water, `6` lava, `7` snow, `8` gold.
- **Objects** per cell: `0` none, `1` slime shooter, `2` zombie, `3` gold pickup.
- **Spawn**: 1-based cell index (row-major). Default flat room spawn is cell `516`.
- **Goal**: inclusive cell rectangle `x0,y0,x1,y1` or `-` for none.
- **Objective**: `reach_goal`, `kill_all`, `collect_gold`, `survive`.
- **Time limit**: 10, 20, 30, 60, or 120 seconds (60 steps per second in RL).

## NRE2 line format

```
NRE2:<spawn>:<640 tile digits>:<640 object digits>:<goal>:<objective id>:<time index>:<name>
```

```bash
uv run noita-rl room encode flat --out courses/flat.json
uv run noita-rl room show flat
```

## Training

```bash
uv run noita-rl train --config configs/reinforce_headless.toml --course courses/my_lesson.json
```

Built-in names `flat` and `step` are listed in `game/rooms/builtins.json`.

## Verify observations

```bash
uv run noita-rl dump-obs --self-check
uv run noita-rl dump-obs --game-dir "$NOITA_GAME_DIR" --workdir /tmp/dump-flat --course flat
```

Read `output/dump-obs.json` for parsed packet fields and the policy sensor vector.