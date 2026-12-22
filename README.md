# Noita RL

A shared REINFORCE policy plays generated and authored [Noita](https://noitagame.com/) rooms. The game **waits** for every action. Scoring stays in Lua; Python diffs `episode_return`.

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

Config: [configs/reinforce_headless.toml](configs/reinforce_headless.toml) (`course = skills`). ~1.5–2 cores and 2 GB per game.
