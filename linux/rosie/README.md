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
- **Stopping.** Slurm stops a job with SIGTERM (time limit or `scancel`); training saves
  `latest/` first, and the games die with the job.

## One-time setup

You need Docker Desktop on your Windows PC, and Noita installed (the Steam copy works;
the Steam client is not needed on Rosie).

1. **On your PC**, from the repo:

   ```bash
   bash linux/rosie/package.sh     # -> dist/noita-headless.tar.gz (~1 GB), dist/noita-game.tar.gz (~1.4 GB)
   ```

2. **Copy to Rosie** (login node `dh-mgmt1.hpc.msoe.edu`):

   ```bash
   ssh dh-mgmt1.hpc.msoe.edu 'mkdir -p ~/noita'
   scp dist/* dh-mgmt1.hpc.msoe.edu:noita/
   ssh dh-mgmt1.hpc.msoe.edu 'git clone -b linux-headless https://github.com/trompeterm/Noita-mod.git ~/noita/Noita-mod'
   ```

   Without GitHub access from Rosie, copy your working copy instead:
   `git archive HEAD | ssh dh-mgmt1.hpc.msoe.edu 'mkdir -p ~/noita/Noita-mod && tar -x -C ~/noita/Noita-mod'`.

3. **On Rosie**:

   ```bash
   CLEAN=1 bash ~/noita/Noita-mod/linux/rosie/setup.sh   # unpacks the game, builds noita-headless.sif
   ```

   This builds the `.sif` from the Docker archive in about 2 minutes, without root, and
   prints the Wine version when the image works. `CLEAN=1` then deletes the uploaded
   archives; the home filesystem is shared and nearly full.

The result:

```
~/noita/
├─ noita-headless.sif   the container (Wine, Xvfb, Mesa, Python, torch, SB3); no game or project code
├─ game/                the Noita install, mounted read-only at /game
└─ Noita-mod/           this repo, mounted at /repo; runs land in Noita-mod/runs/
```

Repeat steps 1-3 only when `linux/Dockerfile` or the game changes. For code changes,
`git pull` in `~/noita/Noita-mod` (or re-run the `git archive` copy) is enough, since the
container reads the code from the repo.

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
| `EXTRA` | | more `noita-rl train` arguments, e.g. `--set agent_params.learning_rate=1e-4` |
| `NOITA_HOME` | `~/noita` | where the `.sif`, `game/` and `Noita-mod/` live |

Use `sbatch` options (`--cpus-per-task`, `--mem`, `--time`, `--partition`) to size the
job; the script's `#SBATCH` lines are only defaults. Follow a job with
`squeue -u $USER` and `tail -f noita-rl-<jobid>.out`; stop it with `scancel <jobid>`
(it still saves). Afterwards `sacct -j <jobid> -o JobID,State,Elapsed,MaxRSS,TotalCPU`
shows what it actually used.

### Rendering on GPUs (recommended)

Every `batch` node has 4 Tesla T4s. With `GPU=1` the games render on them instead of the
CPU, and each one runs at Noita's full 60 frames/s instead of 16-25:

```bash
GPU=1 NUM_ENVS=32 sbatch --gres=gpu:t4:4 --cpus-per-task=64 --mem=96G linux/rosie/train.sbatch
GPU=1 NUM_ENVS=16 sbatch --gres=gpu:t4:1 --cpus-per-task=32 --mem=48G linux/rosie/train.sbatch
```

The image needs VirtualGL (built in since Dec 2026: re-run `package.sh` and `setup.sh` if
your `.sif` is older). Nothing else to set up: the first GPU job on a node with a new
driver version downloads NVIDIA's installer for that version (~450 MB, about a minute)
and unpacks its 32-bit libraries into `~/noita/nvidia32/<version>/`.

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

### Generated rooms, benchmarks and other commands

Training on generated rooms (a curriculum, see the main README) is just another config:

```bash
GPU=1 CONFIG=configs/ppo_curriculum.toml NUM_ENVS=16 BENCHMARK=1 OUTPUT=runs/fixed-0.5 \
  EXTRA='--set curriculum.difficulty=0.5' sbatch --gres=gpu:t4:1 -c 32 --mem=48G linux/rosie/train.sbatch
```

`train.sbatch` also takes `OUTPUT` (the run directory) and `BENCHMARK=1` (score the agent
on the benchmark rooms when training ends). Any other `noita-rl` command runs in the same
container with `run.sbatch`:

```bash
sbatch linux/rosie/run.sbatch benchmark runs/<run>
GPU=1 sbatch --gres=gpu:t4:4 -c 64 --mem=96G linux/rosie/run.sbatch \
  room movement 0 --check --difficulties 0,0.5,1 --count 12 --jobs 32 --output runs/checks/sweep.json
```

**At most 4 jobs per user run at once** (the `normal` QOS); the rest wait. To compare
several settings, put two runs in one job with `arms.sbatch` (each `"name|train flags"`;
16 games each on 2 GPUs fills about 60 of a node's 72 threads):

```bash
CONFIG=configs/ppo_curriculum.toml NUM_ENVS=16 STEPS=500000 GPU=1 \
  sbatch --gres=gpu:t4:2 -c 64 --mem=96G linux/rosie/arms.sbatch \
  "fixed-0.2-s1|--set curriculum.difficulty=0.2 --seed 1" "uniform-s1|--set curriculum.spread=0.5 --seed 1"
```

Each run lands in `runs/baseline/<name>/` (set `RUNS`), with its log next to it as
`<name>.out`.

The world benchmark (the real game, see the main README) launches a new game per episode
and the real world is heavy, so give it GPUs and play many games at once:

```bash
GPU=1 sbatch --gres=gpu:t4:4 -c 64 --mem=96G linux/rosie/run.sbatch   benchmark runs/<run> --suite world_v1 --jobs 16
GPU=1 sbatch --gres=gpu:t4:4 -c 64 --mem=96G linux/rosie/run.sbatch   benchmark --scripted --suite world_v1 --jobs 16 --output runs/world/baselines.json
```

Training in the world (`configs/ppo_world.toml`) runs two games per env (the next one is
prelaunched), each with its own copy of a Wine prefix, and every env builds its own prefix
template: 16 envs fill a node's `/tmp` (50 GB, shared with other jobs) within minutes
(`No space left on device`). Put the games on the node's RAM disk instead and ask for the
memory it uses:

```bash
SCRATCH=/dev/shm/noita-$USER-world GPU=1 CONFIG=configs/ppo_world.toml NUM_ENVS=16 \
  OUTPUT=runs/world/scratch-s0 BENCHMARK=1 BENCHMARK_ARGS='--suite world_v1 --jobs 16' \
  sbatch --gres=gpu:t4:4 -c 64 --mem=320G --time=24:00:00 linux/rosie/train.sbatch
```

### Resuming and results

```bash
EXTRA='--resume runs/<run>' sbatch linux/rosie/train.sbatch    # continue a run (any NUM_ENVS)
```

Runs are ordinary run directories (`config.json`, `episodes.csv`, checkpoints,
`latest/`). Copy one back with `scp -r dh-mgmt1.hpc.msoe.edu:noita/Noita-mod/runs/<run> runs/`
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
`--cpus-per-task` ≈ 2 × `NUM_ENVS` + 4, `--mem` ≈ 2 GB × `NUM_ENVS` + 8 GB. Noita never
runs faster than 60 frames/s, so more games, not faster ones, is the way to scale.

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
      ~/noita/noita-headless.sif env PYTHONPATH=/repo/src HOME=/scratch \
      python -m noita_rl.cli headless --game-dir /game --workdir /scratch/debug
  ```

  It prints the game's telemetry every 10 s. In a second shell in the same container,
  `python linux/shot.py :<display> shot.png` screenshots it.
- **Tests inside the image**: `singularity exec ~/noita/noita-headless.sif env
  PYTHONPATH=src python -m pytest` from the repo.
- **Rebuild failures** in `setup.sh` usually mean `/tmp` on the login node is full;
  set `SINGULARITY_TMPDIR` to another node-local directory.
