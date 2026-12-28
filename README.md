# Noita RL

A shared PPO policy plays vanilla mines and authored [Noita](https://noitagame.com/) rooms. The game **waits** for every action. Scoring stays in Lua; Python diffs `episode_return`.

Docs map: [docs/README.md](docs/README.md). Cluster: [docs/rosie.md](docs/rosie.md). Game laws: [agents.md](agents.md).

```bash
cd ~/noita/Noita-mod
mkdir -p output/jobs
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

Saved weights: `latest/` and `checkpoints/step_*` under each run (`config.json` `kind`). Slurm logs: `output/jobs/<jobid>.out`. Cluster evaluate and MP4 rollouts: [docs/rosie.md](docs/rosie.md) § Checkpoints, evaluate, video.

Config: [configs/ppo_mines.toml](configs/ppo_mines.toml) (`world = mines`). ~1.5–2 cores and 2 GB per game.

## Watch a run

`scripts/watch_swarm.py` shows all agents of a run on one map, live or as a replay. It reads `trace.csv` in the run folder, which needs one row per agent and move. It prints a local address to open in the browser. `--map map_<seed>_<left>_<top>.png` draws a world behind the paths ([docs/rosie.md](docs/rosie.md) shows how to make one). Every attempt has its own world, so the hills and the mine only match the one attempt in that world; a checkbox hides the others.

```bash
uv run --no-project python scripts/watch_swarm.py output/runs/<run>
uv run --no-project python scripts/watch_swarm.py /data/ai_club/noita-rl/runs/<user>/<run> --ssh dh-mgmt1.hpc.msoe.edu
```

On Windows, run the second command from PowerShell, because Git Bash rewrites paths that start with `/`.
