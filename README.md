# Noita RL

A shared REINFORCE policy plays generated and authored [Noita](https://noitagame.com/) rooms. The game **waits** for every action. Scoring stays in Lua; Python diffs `episode_return`.

Docs map: [docs/README.md](docs/README.md). Cluster: [docs/rosie.md](docs/rosie.md). Game laws: [agents.md](agents.md).

```bash
cd ~/noita/Noita-mod
NUM_ENVS=2 STEPS=2000 sbatch --cpus-per-task=8 --mem=16G rosie
sbatch rosie
sbatch rosie dump
sbatch rosie verify
```

```bash
uv sync --dev --extra training
uv run ruff check src && uv run ruff format src
uv run noita-rl verify
uv run noita-rl compare /data/ai_club/noita-rl/runs/<user>/<run>
uv run noita-rl evaluate output/runs/<run>/latest
uv run noita-rl record output/runs/<run>/latest --video --workdir …
```

Saved weights: `latest/` and `checkpoints/step_*` under each run. Cluster evaluate and MP4 rollouts: [docs/rosie.md](docs/rosie.md) § Checkpoints, evaluate, video.

Config: [configs/reinforce_headless.toml](configs/reinforce_headless.toml) (`course = skills`). ~1.5–2 cores and 2 GB per game.

## Watch a run

`scripts/watch_swarm.py` shows all agents of a run on one map, live or as a replay. It needs a `trace.csv` in the run folder with at least the columns `step`, `env`, `x` and `y`. It prints a local address to open in the browser.

```bash
uv run --no-project python scripts/watch_swarm.py output/runs/<run>
uv run --no-project python scripts/watch_swarm.py /data/ai_club/noita-rl/runs/<user>/<run> --ssh dh-mgmt1.hpc.msoe.edu
```

On Windows, run the second command from PowerShell, because Git Bash rewrites paths that start with `/`.
