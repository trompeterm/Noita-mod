# Training on Rosie (Slurm + Singularity)

Train one agent on many headless Noita games at once on a Rosie CPU node. Tested on
Rosie in November 2026 with up to 16 games on one node (see [Measured](#measured)).

## Setup

You need a Rosie account. Noita, the container and the GPU libraries are already on Rosie.

1. **Connect to MSOE's network.** Off campus, use the GlobalProtect VPN (`vpn.msoe.edu`).

2. **Log in to Rosie.** The two `@`s are right: your username includes `@ad.msoe.edu`.

   ```bash
   ssh <username>@ad.msoe.edu@dh-mgmt1.hpc.msoe.edu
   ```

3. **Clone the repo** (once):

   ```bash
   mkdir -p ~/noita && git clone https://github.com/trompeterm/Noita-mod.git ~/noita/Noita-mod
   ```

4. **Run a short test** (a few minutes) from the top folder of your clone:

   ```bash
   cd ~/noita/Noita-mod
   NUM_ENVS=8 STEPS=5000 NAME=test sbatch --cpus-per-task=20 --mem=30G --time=00:20:00 rosie
   ```

   It prints a job number. Follow it with `squeue -u $USER` and `tail -f output/noita-rl-<job>.out`. It
   worked if the output ends with `Saved /data/ai_club/noita-rl/runs/...`.

5. **Train for real:**

   ```bash
   NUM_ENVS=16 NAME=my-run sbatch --cpus-per-task=32 --mem=48G rosie
   ```

See your results in [MLflow](#mlflow-resume-results), and the other options under [Run](#run).
To get code changes, `git pull` in your clone; the container reads the code from it.

If a job stops right away, its `output/noita-rl-<job>.out` says why. `Submit from your repo clone`
means you weren't in `~/noita/Noita-mod`. `No Noita with noita.exe` usually means your clone is
out of date: run `git pull`.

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

- **Unattended start.** `NoitaInstance` (`src/noita_rl/game/headless_instance.py`)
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
- **Stopping.** `rosie` asks Slurm for SIGTERM 2 minutes before the time limit, and on
  `scancel`. Training saves `latest/`, then the games close. After `scancel`, Slurm allows
  30 seconds for this. A run stopped at its time limit shows as `FAILED` in `sacct`; it's
  fine if the output ends with `Saved ...`.

## The team folder

`/data/ai_club/noita-rl` holds what we share. Everyone on Rosie can read and change everything in it
except `game/`, so be careful with `rm`. A checkpoint can run code when it's loaded, so only
load ones from people you know.

```
/data/ai_club/noita-rl/
├─ noita-headless.sif   the container (Wine, Mesa, VirtualGL, Python, torch, MLflow)
├─ game/                Noita (read-only)
├─ nvidia32/            32-bit GPU libraries, one folder per driver version
├─ runs/<user>/<run>/   everyone's runs: config, CSV logs, checkpoints
├─ mlflow/mlflow.db     settings and curves of all runs (SQLite)
└─ backups/             a copy of the database for each day someone trained
```

You keep your own clone of this repo (the code you train with, so nobody's edits change your
runs). Training uses the shared Noita unless you have your own copy in `~/noita/game`.

## Using your own copy of Noita

Optional: `rosie` uses `~/noita/game` instead of the shared copy if it exists.

1. On a machine where **Noita is installed**, pack the game and send it (see [editor.md](editor.md)):

   ```bash
   bash rosie package                  # -> output/dist/noita-game.tar.gz (~1.4 GB)
   scp output/dist/noita-game.tar.gz <username>@ad.msoe.edu@dh-mgmt1.hpc.msoe.edu:~/noita/
   ```

2. **On Rosie**, unpack it:

   ```bash
   CLEAN=1 bash ~/noita/Noita-mod/rosie setup
   ```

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
| `GAME` | `~/noita/game` if it exists, else the shared copy | the Noita install to run |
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
