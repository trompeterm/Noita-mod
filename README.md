# Noita Room Editor + headless RL

In-game room editor and courses for Noita, plus **REINFORCE** training on many parallel
headless game instances on [Rosie](https://hpc.msoe.edu/) (Slurm + Singularity).

The mod and Python exchange observations and actions through files; the game **waits for every action** (`game/mod/files/agent/agent.lua`, `src/noita_rl/game/channel.py`).

Authoring: `noita-rl mod-settings show|sync|export`, `noita-rl settings install`. Toolkit env vars use the `NOITA_RL_` prefix (`noita-rl settings show`).

## Quick start (Rosie)

1. One-time setup: [docs/rosie.md](docs/rosie.md)
2. Default config: [configs/reinforce_headless.toml](configs/reinforce_headless.toml)

```bash
cd ~/noita/Noita-mod
NUM_ENVS=2 STEPS=2000 sbatch --cpus-per-task=8 --mem=16G rosie   # smoke (GPU requested in rosie)
sbatch rosie                                                    # production defaults
sbatch rosie dump                                               # live dump-obs (GPU)
sbatch rosie verify                                             # Python verify + live dump
```

```bash
uv run noita-rl train --config configs/reinforce_headless.toml --num-envs 4
uv run noita-rl compare output/runs/*
uv run noita-rl evaluate output/runs/<run> --episodes 20
```

Plan ~1.5–2 CPU cores and 2 GB RAM per parallel game. Artifacts go under `output/` (gitignored).

## Documentation

| Doc | Purpose |
|-----|---------|
| [docs/rosie.md](docs/rosie.md) | Cluster setup, sbatch, GPU rendering, debugging |
| [docs/editor.md](docs/editor.md) | In-game editor and courses |
| [docs/ROOMS.md](docs/ROOMS.md) | NRE2 blueprints and CLI `room` commands |
| [docs/index/README.md](docs/index/README.md) | Papers behind state, action, critic, curriculum |
| [agents.md](agents.md) | Episode events and entities (required for reward changes) |
## Local dev

```bash
uv sync --dev --extra training
uv run ruff check src && uv run ruff format src
uv run noita-rl dump-obs --self-check
uv run noita-rl verify
```

## Layout

- `game/mod/` — Noita Lua mod (editor, env run/rules, agent channel)
- `game/rooms/`, `game/courses/` — NRE2 blueprints and course JSON (sync from the editor)
- `src/noita_rl/` — `env.py`, `spaces.py`, `agents/`, `training/`, `game/` (headless I/O), `cli/`
- `configs/` — experiment TOML (`agent`, `[headless]`, `[<agent>]`)
- `Dockerfile`, `rosie` — cluster image and Slurm entry (`train` / `dump` / `verify` / `evaluate`)