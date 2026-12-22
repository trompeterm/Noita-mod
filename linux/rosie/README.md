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
   GPU=1 NUM_ENVS=8 STEPS=5000 NAME=test sbatch --gres=gpu:t4:1 --cpus-per-task=20 --mem=30G --time=00:20:00 linux/rosie/train.sbatch
   ```

   It prints a job number. Follow it with `squeue -u $USER` and `tail -f noita-rl-<job>.out`. It
   worked if the output ends with `Saved /data/ai_club/noita-rl/runs/...`.

5. **Train for real:**

   ```bash
   GPU=1 NUM_ENVS=16 NAME=my-run sbatch --gres=gpu:t4:1 --cpus-per-task=32 --mem=48G linux/rosie/train.sbatch
   ```

See your results in [MLflow](#comparing-runs-in-mlflow), and the other options under [Run](#run).
To get code changes, `git pull` in your clone; the container reads the code from it.

If a job stops right away, its `noita-rl-<job>.out` says why. `Submit this from the top folder
of your clone` means you weren't in `~/noita/Noita-mod`. `No Noita at ...` usually means your
clone is out of date: run `git pull`.

## How it works

Each environment is a private headless Noita: the Windows game under 32-bit Wine, a
virtual X display (Xvfb) and software OpenGL (Mesa llvmpipe), all inside one container
image. The game always renders, because Noita can't run without rendering; it just
renders to a virtual display.

```
Slurm job (one node; for more, see "One run on several nodes")
└─ singularity exec noita-headless.sif
   └─ python -m noita_rl.cli train --num-envs N        PPO / A2C / DQN (Stable-Baselines3)
      └─ SubprocVecEnv: one worker process per env
         └─ HeadlessNoitaEnv  ──files──  Noita.exe (Wine, Xvfb :k, own Wine prefix)
```

- **Unattended start.** `NoitaInstance` (`src/noita_rl/platform/linux/instance.py`)
  writes the game's `config.xml`, mod list and `mod_settings.bin` before launch (agent
  mode, the course's rooms, low-quality rendering, no popups), then starts
  `noita.exe -gamemode 4`, which goes straight into the mod's game mode with no menu.
- **Lockstep.** The mod and Python exchange observations and actions through two files
  (`src/noita_rl/channel.py`, `NoitaAgent.exchange` in `mod/files/agent/agent.lua`).
  The game waits for every action, so a slow policy update or a busy node never makes it
  run ahead of the agent. This needs Noita's unrestricted mod API, which is granted only
  to the private copy of the mod each instance gets; your Windows install is unchanged.
- **Isolation.** Every env gets its own working directory (`$SCRATCH/envs/env<i>`): a
  Wine prefix copied from a shared template, a game directory of symlinks to the install,
  its own saves and its own X display.
- **Crashes.** A game that dies or stops answering is restarted, and its episode is
  recorded as truncated (`reason = crash` in `episodes.csv`); the other envs keep going.
- **Stopping.** `train.sbatch` stops training 2-3 minutes before the time limit, or when you
  `scancel` the job. Training saves `latest/`, then the games close. After `scancel`, Slurm
  allows 30 seconds for this. A run stopped at its time limit shows as `FAILED` in
  `sacct`; it's fine if the output ends with `Saved ...`.

## The team folder

`/data/ai_club/noita-rl` holds what we share. Everyone on Rosie can read and change everything in it
except `game/`, so be careful with `rm`. A checkpoint can run code when it's loaded, so only
load ones from people you know.

```
/data/ai_club/noita-rl/
├─ noita-headless.sif   the container (Wine, Mesa, VirtualGL, Python, torch, SB3, MLflow)
├─ game/                Noita (read-only)
├─ nvidia32/            32-bit GPU libraries, one folder per driver version
├─ runs/<user>/<run>/   everyone's runs: config, CSV logs, checkpoints
├─ mlflow/mlflow.db     settings and curves of all runs (SQLite)
└─ backups/             a copy of the database for each day someone trained
```

You keep your own clone of this repo (the code you train with, so nobody's edits change your
runs). Training uses the shared Noita unless you have your own copy in `~/noita/game`.

## Using your own copy of Noita

Optional: `train.sbatch` uses `~/noita/game` instead of the shared copy if it exists.

1. **On your PC**, in Git Bash, from your clone of this repo, pack your Noita install and send it:

   ```bash
   GAME_ONLY=1 bash linux/rosie/package.sh     # -> dist/noita-game.tar.gz (~1.4 GB)
   scp dist/noita-game.tar.gz <username>@ad.msoe.edu@dh-mgmt1.hpc.msoe.edu:noita/
   ```

2. **On Rosie**, unpack it:

   ```bash
   CLEAN=1 bash ~/noita/Noita-mod/linux/rosie/setup.sh
   ```

**Updating the shared container** (only when `linux/Dockerfile` changes, and it changes for
everyone): run `package.sh` without `GAME_ONLY` (needs Docker Desktop), copy both files from
`dist/` to `~/noita/` on Rosie and run `setup.sh`. It checks the new image before swapping
it in, and running jobs keep the old one.

## Run

```bash
cd ~/noita/Noita-mod
NUM_ENVS=2 STEPS=2000 sbatch --cpus-per-task=8 --mem=16G --time=00:30:00 linux/rosie/train.sbatch   # smoke test, ~4 min
sbatch linux/rosie/train.sbatch                                                                      # defaults: 14 games, 32 CPUs, 48 GB, 12 h
NUM_ENVS=30 sbatch --cpus-per-task=64 --mem=80G --time=2-00:00:00 linux/rosie/train.sbatch           # a bigger run
```

`train.sbatch` takes these environment variables:

| Variable | Default | Meaning |
|---|---|---|
| `NUM_ENVS` | 14 | games (parallel environments) |
| `STEPS` | from the config | total agent steps to train |
| `CONFIG` | `configs/ppo_headless.toml` | experiment config, relative to the repo |
| `ASYNC` | 0 | 1: games don't wait for each other ([several nodes](#one-run-on-several-nodes)) |
| `EXTRA` | | more `noita-rl train` arguments, e.g. `--set agent_params.learning_rate=1e-4` |
| `NAME` | `rosie` | goes in the run's name: `<time>-<NAME>-<job>` |
| `REPO` | the folder you submit from | the clone whose code trains |
| `GAME` | `~/noita/game` if it exists, else the shared copy | the Noita install to run |
| `NOITA_SHARED` | `/data/ai_club/noita-rl` | the team folder |
| `MLFLOW_TRACKING_URI` | the team database | set it empty (`MLFLOW_TRACKING_URI=`) to skip MLflow |

Use `sbatch` options (`--cpus-per-task`, `--mem`, `--time`, `--partition`) to size the
job; the script's `#SBATCH` lines are only defaults. Follow a job with
`squeue -u $USER` and `tail -f noita-rl-<jobid>.out`; stop it with `scancel <jobid>`
(it still saves). Afterwards `sacct -j <jobid> -o JobID,State,Elapsed,MaxRSS,TotalCPU`
shows what it actually used.

### Fast mode (experimental, no GPU)

The agent never uses the picture, so `env_params.fast=true` skips drawing and stops the games
from waiting for real time. Each game gets its own patched copy of `noita.exe`
(`src/noita_rl/exe_patch.py`); the install isn't changed, and an unknown Noita version is
refused. Every frame still simulates 1/60 s with Noita's own physics.

The patches also turn off sound, Noita's built-in profiler and the colouring of the visible
cells, and do the falling-sand and light work on the main thread, which otherwise spins until
about 30 other threads finish it. One game on one core runs at about 1,000 frames/s (it was 150).

```bash
CONFIG=configs/ppo_movement.toml NUM_ENVS=32 EXTRA='--set env_params.fast=true' \
    sbatch --cpus-per-task=64 --mem=96G linux/rosie/train.sbatch
```

A scripted player finished all ten movement rooms with the same frame counts and returns as in
the normal game (`linux/frame_cost.py` repeats that check); in the six rooms without liquid
every sensor value was identical too. Not tested yet: fights and the real game (`noita-world`).
Burning cells use Noita's random numbers in another order than in the normal game, so with fire
on the screen the same seed plays out differently. Don't use it to record video.

### One run on several nodes

Normally all games step together, so each step takes as long as the slowest game. With `ASYNC=1`
each game plays on by itself with its own copy of the policy, and only stops while PPO updates
(`src/noita_rl/training/games.py`; `ppo` and `a2c`). A frozen game no longer holds up the
others. That also lets one run use several nodes, which turns it on by itself:

```bash
CONFIG=configs/ppo_movement.toml NUM_ENVS=140 \
    EXTRA='--set env_params.fast=true --set agent_params.n_steps=26' \
    sbatch --nodes=4 --cpus-per-task=72 --mem=130G linux/rosie/train.sbatch
```

- `NUM_ENVS` is the total, shared equally by the nodes. In fast mode use one physical core (2
  CPUs) per game, plus one for the trainer: 35 games on a whole node.
- PPO updates after `n_steps` x `NUM_ENVS` steps. Lower `n_steps` when you add games, to keep
  that product (and so the learning) about the same.
- Whole nodes are shared with everyone on Rosie: check `sinfo -p batch` first, and use one node
  when it's busy. You can run 4 jobs at a time.

Steps/s on the movement course (Dec 2026, about 3,600 steps per update):

| | Games | Steps/s |
|---|---|---|
| GPU rendering, 4 T4s | 32 | 278 |
| Fast mode, `ASYNC=1` | 35 | 3,400 |
| Fast mode, 4 nodes | 140 | 6,300 |

The games stand still during an update (0.3 s), which is a quarter of the time on one node and
almost half on 4 nodes, so more nodes help less and less.

A run of 6 million steps on one node took about 35 minutes, without a crash. Now and then a game
does crash, mostly in its first seconds: it restarts by itself after 10 s and the other games play on.
The 4-node speed was measured before the last crash fix, which costs 2-4%.

### Rendering on GPUs (the normal game)

Every `batch` node has 4 Tesla T4s. With `GPU=1` the games render on them instead of the
CPU, and each one runs at Noita's full 60 frames/s instead of 16-25:

```bash
GPU=1 NUM_ENVS=32 sbatch --gres=gpu:t4:4 --cpus-per-task=64 --mem=96G linux/rosie/train.sbatch
GPU=1 NUM_ENVS=16 sbatch --gres=gpu:t4:1 --cpus-per-task=32 --mem=48G linux/rosie/train.sbatch
```

Nothing to set up: the first GPU job on a node with a new
driver version downloads NVIDIA's installer for that version (~450 MB, about a minute)
and unpacks its 32-bit libraries into the team folder.

How it works: Noita is a 32-bit Windows program, so it needs 32-bit OpenGL drivers, but
the nodes only install NVIDIA's 64-bit ones. `gpu_setup.sh` takes the 32-bit libraries
from NVIDIA's installer for the node's exact driver version (no root needed). VirtualGL
then redirects the game's OpenGL from the virtual X display to the GPU (EGL) and copies
each finished frame back. `gpu=auto` spreads the games round-robin over the job's GPUs.

Rosie's nodes don't all run the same driver (610.43.02 on most, 595.71.05 and 595.58.03
on some, Dec 2026). Libraries from a different version crash the game at start-up, which
is why they're picked per node, at job start.

### Your own course

By default the env trains on two generated rooms (`flat` and `step`). To train on a
course you built in the editor, export it on Windows and put it in the repo on Rosie:

```powershell
uv run noita-rl export-course --slot 1 --out course.json
scp course.json dh-mgmt1.hpc.msoe.edu:noita/Noita-mod/
```

```bash
EXTRA='--set env_params.course="course.json"' sbatch linux/rosie/train.sbatch
```

### Movement course

`courses/movement.json` holds ten reach-goal rooms (a wall, a goal above, a goal below, lava
and water pits), drawn as text in `courses/build_movement.py`:

```bash
CONFIG=configs/ppo_movement.toml NUM_ENVS=2 STEPS=2000 sbatch linux/rosie/train.sbatch  # smoke test
CONFIG=configs/ppo_movement.toml sbatch linux/rosie/train.sbatch
```

By default a game moves to the next room only after a success. Add
`EXTRA='--set env_params.order="random"'` to pick a random room for every attempt instead.

### Fighting curriculum

The fighting configuration uses `courses/slot-1.json` (11 rooms with progressively
more zombies), 54 actions, and combat rewards. Sync the updated repo, including the
course JSON and `configs/ppo_fighting.toml`, to Rosie before submitting.

Run a short two-environment smoke test first and inspect the episode log for successful
game startup and combat feedback:

```bash
CONFIG=configs/ppo_fighting.toml NUM_ENVS=2 STEPS=2000 sbatch linux/rosie/train.sbatch
```

Then start the full PPO experiment (14 environments, 1 million agent steps,
checkpoints every 25,000 steps):

```bash
CONFIG=configs/ppo_fighting.toml sbatch linux/rosie/train.sbatch
```

Inspect `runs/<run>/episodes.csv` by room for success rate, completion time, damage
dealt, kills, health remaining and gold. Resume a combat checkpoint with the same
configuration:

```bash
CONFIG=configs/ppo_fighting.toml EXTRA='--resume /data/ai_club/noita-rl/runs/<user>/<run>' sbatch linux/rosie/train.sbatch
```

### Comparing runs in MLflow

Every run logs its settings, success rate, mean return and training metrics to the team
database, with who ran it, the commit and the run folder. To look at them, on the login node:

```bash
bash linux/rosie/mlflow.sh     # prints an ssh command for your PC, then open http://localhost:5000
```

The CSV files in the run folder are the full record. If the database can't be reached, a run
prints a warning and keeps training; add it afterwards (or an older run) with
`noita-rl mlflow-import <run folder>`.

### Resuming and results

```bash
EXTRA='--resume /data/ai_club/noita-rl/runs/<user>/<run>' sbatch linux/rosie/train.sbatch    # continue a run (any NUM_ENVS)
```

Runs are ordinary run directories (`config.json`, `episodes.csv`, checkpoints,
`latest/`). Copy one back with `scp -r dh-mgmt1.hpc.msoe.edu:/data/ai_club/noita-rl/runs/<user>/<run> runs/`
and use `noita-rl compare` or `noita-rl evaluate runs/<run> --env noita` on Windows to
watch the agent in the real game.

## Rosie

- **Partitions.** `batch` (dh-node1-20, at most 2 days per job) is the default in
  `train.sbatch`. `teaching` (dh-node1-18) allows 7 days and `highmem` (dh-node19-20)
  7 days too; pass `--partition=...`. Every node in them has 4 Tesla T4s for rendering
  (`GPU=1`). The `dgx`/`dgxh100` partitions don't help: the policy is small, and the
  games need CPU cores more than big GPUs.
- **Nodes.** 72 hardware threads and about 366 GB of memory each, shared with other
  jobs, so ask Slurm for what you use. `/tmp` is node-local (about 49 GB); the job
  keeps Wine prefixes and game working directories there and deletes them at the end.
- **Singularity** is `singularity-ce 3.10`. The job runs with `--cleanenv` and sets
  `HOME` to scratch, so nothing from your shell or home directory leaks in.

## Measured

| | Rosie, 2 games | Rosie, 16 games | PC (Docker), 8 games |
|---|---|---|---|
| Job | 8 CPUs, 2,000 steps | 36 CPUs, 16,384 steps | 16 threads, 8,192 steps |
| Wall time | 4 min 16 s | 5 min 22 s | 4 min 45 s |
| Start-up (prefix + launch) | ~1.5 min | ~1.5 min | ~1 min |
| Steady throughput | | ~58 agent steps/s | ~33 agent steps/s |
| CPU used | ~3 cores | ~24 cores | |
| Peak memory | 5.5 GB | 28.7 GB | |
| Result | 75% success at the end | 100% success; time to goal ~22 s → ~5 s | both rooms learned |

So plan for about **1.5-2 cores and 2 GB per game**, plus a few cores for PPO:
`--cpus-per-task` ≈ 2 × `NUM_ENVS` + 4, `--mem` ≈ 2 GB × `NUM_ENVS` + 8 GB. Without
[fast mode](#fast-mode-experimental-no-gpu) Noita never runs faster than 60 frames/s, so more
games, not faster ones, is the way to scale.

**GPU vs CPU rendering** (`linux/fps.py`: game frames/s with random actions on one whole
`batch` node, 72 threads, 4 T4s; 60 = real time):

| Games | CPU rendering | GPU rendering |
|---|---|---|
| 1 | 18 | 57 |
| 4 | 23 each, 93 total | 59.5 each, 238 total |
| 8 (1 GPU) | | 55.7 each, 446 total, 15 cores busy |
| 16 (1 GPU) | | 59.8 each, 956 total, 27 cores busy |
| 32 (4 GPUs) | 16.2 each, 519 total, 64 cores busy | 55.2 each, **1,765 total**, 55 cores busy |
| 48 (4 GPUs) | | 39.2 each, 1,879 total, 62 cores busy (CPU-bound) |

With GPU rendering a node produces about 3.4× the game frames. One T4 easily handles 16
games; the limit is then CPU, about 1.7 cores per game (game physics, Wine, copying
frames back), so **about 32 games per node** is the sweet spot. Training 16 games for
16,384 steps took 2 min 11 s on GPUs against 5 min 22 s on CPU, start-up included.

## If something goes wrong

- **The job log** (`noita-rl-<jobid>.out`) shows each game starting (`Started Noita on
  display :k`) and every episode. Nothing after the "Started" lines for several minutes
  means the games aren't answering.
- **Per-game logs** are in `$SCRATCH/envs/env<i>/` on the node (`noita.log`, `xvfb.log`,
  `game/logger.txt`); the job deletes scratch when it ends. To keep them, run with
  `SCRATCH=$HOME/noita/scratch-debug` (slower, on the shared filesystem).
- **Interactive debugging**: get a shell on a node and start one game that keeps running:

  ```bash
  srun -p batch -c 4 --mem=8G --time=1:00:00 --pty bash
  cd ~/noita/Noita-mod
  singularity exec --cleanenv --bind ~/noita/game:/game:ro,$PWD:/repo,/tmp:/scratch --pwd /repo \
      /data/ai_club/noita-rl/noita-headless.sif env PYTHONPATH=/repo/src HOME=/scratch \
      python -m noita_rl.cli headless --game-dir /game --workdir /scratch/debug
  ```

  It prints the game's telemetry every 10 s. In a second shell in the same container,
  `python linux/shot.py :<display> shot.png` screenshots it.
- **Tests inside the image**: `singularity exec /data/ai_club/noita-rl/noita-headless.sif env
  PYTHONPATH=src python -m pytest` from the repo.
- **Rebuild failures** in `setup.sh` usually mean `/tmp` on the login node is full;
  set `SINGULARITY_TMPDIR` to another node-local directory.
