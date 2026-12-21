# Training on Rosie (Slurm + Singularity)

Train one agent on many headless Noita games at once on a Rosie CPU node. Tested on
Rosie in November 2026 with up to 16 games on one node (see [Measured](#measured)).

## How it works

Each environment is a private headless Noita: the Windows game under 32-bit Wine, a
virtual X display (Xvfb) and software OpenGL (Mesa llvmpipe), all inside one container
image. The game always renders, because Noita can't run without rendering; it just
renders to a virtual display.

```
Slurm job (one node)
└─ singularity exec noita-headless.sif
   └─ python -m noita_rl.cli train --num-envs N
      └─ AsyncVectorEnv: one worker process per env
         └─ CourseEnv  ──files──  Noita.exe (Wine, Xvfb :k, own Wine prefix)
```

- **Unattended start.** `NoitaInstance` (`src/noita_rl/runtime/headless_instance.py`)
  writes the game's `config.xml`, mod list and `mod_settings.bin` before launch (agent
  mode, the course's rooms, low-quality rendering, no popups), then starts
  `noita.exe -gamemode 4`, which goes straight into the mod's game mode with no menu.
- **Lockstep.** The mod and Python exchange observations and actions through two files
  (`src/noita_rl/game/channel.py`, `NoitaAgent.exchange` in `game/mod/files/agent/agent.lua`).
  The game waits for every action, so a slow policy update or a busy node never makes it
  run ahead of the agent. This needs Noita's unrestricted mod API, which is granted only
  to the private copy of the mod each instance gets; the repo mod stays sandboxed.
- **Isolation.** Every env gets its own working directory (`$SCRATCH/envs/env<i>`): a
  Wine prefix copied from a shared template, a game directory of symlinks to the install,
  its own saves and its own X display.
- **Crashes.** A game that dies or stops answering is restarted, and its episode is
  recorded as truncated (`reason = crash` in `episodes.csv`); the other envs keep going.
- **Stopping.** Slurm stops a job with SIGTERM (time limit or `scancel`); training saves
  `latest/` first, and the games die with the job.

## The team folder

`/data/ai_club/noita-rl` holds what we share. Only the `bukowy-maic` group can open it.

```
/data/ai_club/noita-rl/
├─ noita-headless.sif   the container (Wine, Mesa, VirtualGL, Python, torch, MLflow)
├─ nvidia32/            32-bit GPU libraries, one folder per driver version
├─ runs/<user>/<run>/   everyone's runs: config, CSV logs, checkpoints
└─ mlflow.db            settings and curves of all runs (SQLite)
```

You keep a clone of this repo (your code). Noita can live in `~/noita/game` or the team
install at `$NOITA_SHARED/game` after `bash rosie setup-game` (from `noita-game.tar.gz`
in `~/noita/` or on the team folder).

## One-time setup

1. **On Rosie**, clone the repo:

   ```bash
   mkdir -p ~/noita && git clone https://github.com/trompeterm/Noita-mod.git ~/noita/Noita-mod
   ```

2. On a machine where **Noita is installed**, pack the game and send it (see [editor.md](editor.md)):

   ```bash
   bash rosie package                  # -> output/dist/noita-game.tar.gz (~1.4 GB)
   scp output/dist/noita-game.tar.gz dh-mgmt1.hpc.msoe.edu:~/noita/
   ```

3. **On Rosie**, unpack it:

   ```bash
   CLEAN=1 bash ~/noita/Noita-mod/rosie setup
   ```

For code changes, `git pull` in your clone is enough: the container reads the code from it.

**Updating the shared container** (only when [`Dockerfile`](../Dockerfile) changes, and it changes for
everyone): `bash rosie package --image` on a host with Docker, copy both files from
`output/dist/*` to `~/noita/` on Rosie and run `bash rosie setup`. Rebuilds are skipped when the
archive checksum matches the installed `.sif`; running jobs keep the old image during swap.

## Run

`rosie` requests **one GPU** (`#SBATCH --gres=gpu:1`) and enables VirtualGL when the node
has NVIDIA (`GPU=1` by default on train / dump / verify / evaluate). Use `GPU=0` and
`sbatch --gres=none` for software-only debugging.

```bash
cd ~/noita/Noita-mod
NUM_ENVS=2 STEPS=2000 sbatch --cpus-per-task=8 --mem=16G --time=00:30:00 rosie
sbatch rosie
sbatch rosie dump
sbatch rosie verify
NUM_ENVS=30 sbatch --cpus-per-task=64 --mem=80G --gres=gpu:t4:4 --time=2-00:00:00 rosie
```

`sbatch rosie` environment variables (same as `bash rosie train`):

| Variable | Default | Meaning |
|---|---|---|
| `NUM_ENVS` | 14 | parallel games |
| `STEPS` | from config | total agent steps |
| `CONFIG` | `configs/reinforce_headless.toml` | experiment TOML |
| `EXTRA` | | extra `noita-rl train` flags, e.g. `--learning-rate 1e-4` |
| `NAME` | `rosie` | run name prefix |
| `REPO` | submit directory | code to train |
| `GAME` | `~/noita/game` or `$NOITA_SHARED/game` | Noita install (`noita.exe`) |
| `NOITA_SHARED` | `/data/ai_club/noita-rl` | team folder |
| `MLFLOW_TRACKING_URI` | team database | empty to skip MLflow |
| `GPU` | `1` on GPU jobs | `0` for llvmpipe software rendering |

Use `sbatch` options (`--cpus-per-task`, `--mem`, `--time`, `--partition`) to size the
job. Follow with `squeue -u $USER`, `tail -f output/noita-rl-<jobid>.out`, `scancel <jobid>`.

### Rendering on GPUs (recommended)

```bash
GPU=1 NUM_ENVS=32 sbatch --gres=gpu:t4:4 --cpus-per-task=64 --mem=96G rosie
GPU=1 NUM_ENVS=16 sbatch --gres=gpu:t4:1 --cpus-per-task=32 --mem=48G rosie
```

See the original team notes in this file's git history for VirtualGL / driver-version details.

### Your own course

Default training uses built-in rooms `flat` and `step`. Commit course JSON under `courses/`, then:

```bash
EXTRA='--course courses/slot-1.json' sbatch rosie
```

### MLflow, resume, results

```bash
bash rosie mlflow
EXTRA='--resume /data/ai_club/noita-rl/runs/<user>/<run>' sbatch rosie
```

Runs hold `config.json`, `episodes.csv`, checkpoints. Copy from Rosie with `scp` into `output/runs/` for `noita-rl compare`.

## Measured

Plan for about **1.5–2 cores and 2 GB per game**, plus a few cores for the learner:
`--cpus-per-task` ≈ 2 × `NUM_ENVS` + 4, `--mem` ≈ 2 GB × `NUM_ENVS` + 8 GB.

GPU rendering on T4 nodes yields roughly 3× game-frame throughput vs CPU llvmpipe; **~32 games per node** is a practical sweet spot when `GPU=1`.

## If something goes wrong

- Job log: `output/noita-rl-<jobid>.out`
- Per-game logs: `$SCRATCH/envs/env<i>/` until the job ends
- Interactive one-game shell:

  ```bash
  srun -p batch -c 4 --mem=8G --time=1:00:00 --pty bash
  cd ~/noita/Noita-mod
  singularity exec --cleanenv --bind ~/noita/game:/game:ro,$PWD:/repo,/tmp:/scratch --pwd /repo \
      /data/ai_club/noita-rl/noita-headless.sif env PYTHONPATH=/repo/src HOME=/scratch \
      python -m noita_rl.cli headless --game-dir /game --workdir /scratch/debug
  ```

- **Rebuild failures** in `rosie setup`: Singularity temp/cache defaults to `~/noita/.singularity`; override with `SINGULARITY_TMPDIR` if needed.