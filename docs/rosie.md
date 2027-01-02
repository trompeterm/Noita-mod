# rosie

Train many headless Noita games on one Slurm node. First job: this page. Flags: `rosie` with no args, or `noita-rl --help`.

## Setup

Need a Rosie account. Game, container, and GPU libs are already on the cluster.

1. On campus or GlobalProtect (`vpn.msoe.edu`).
2. `ssh <username>@ad.msoe.edu@dh-mgmt1.hpc.msoe.edu` (both `@`s are real).
3. Once: `mkdir -p ~/noita && git clone https://github.com/trompeterm/Noita-mod.git ~/noita/Noita-mod`
4. Smoke, from the clone:

```bash
cd ~/noita/Noita-mod
mkdir -p output/jobs
NUM_ENVS=8 STEPS=5000 NAME=test sbatch --cpus-per-task=20 --mem=30G --time=00:20:00 rosie
```

`squeue -u $USER` and `tail -f output/jobs/<job>.out`. Success ends with `Saved /data/ai_club/noita-rl/runs/...`.

5. Real run: `NUM_ENVS=16 NAME=my-run sbatch --cpus-per-task=32 --mem=48G rosie`

`git pull` in the clone; the container reads that code. Immediate fail: the `.out` says why. `Submit from your repo clone` means you were not in `~/noita/Noita-mod`.

## Run

`rosie` asks for one GPU (`GPU=1`). Software: `GPU=0 sbatch --gres=none …`.

```bash
sbatch rosie
sbatch rosie dump
COURSE=lava EXTRA='--probes' sbatch rosie dump
sbatch rosie dump-all
sbatch rosie verify
COURSE=flat EXTRA='--video' sbatch rosie dump
NUM_ENVS=30 sbatch --cpus-per-task=64 --mem=80G --gres=gpu:t4:4 --time=2-00:00:00 rosie
CONFIG=configs/ppo_mines.toml NAME=mines-ppo SEED=0 sbatch rosie
```

| Variable | Default | Meaning |
| --- | --- | --- |
| `NUM_ENVS` | 14 | parallel games |
| `STEPS` | from config | total agent steps |
| `SEED` | from config | `train --seed` |
| `CONFIG` | `configs/ppo_mines.toml` | `world = mines` |
| `EXTRA` | | extra CLI flags (`--probes`, `--video`, `--held-out`, `--course …`) |
| `NAME` | `rosie` | run name prefix |
| `COURSE` | `flat` (dump only) | dump-obs room |
| `GPU` | `1` on GPU jobs | `0` = llvmpipe |
| `NOITA_SHARED` | `/data/ai_club/noita-rl` | team folder |

`--cpus-per-task` ≈ 2×`NUM_ENVS`+4, `--mem` ≈ 2 GB×`NUM_ENVS`+8 GB. ~32 games/node with `GPU=1`. `scancel` saves `latest/` (30 s). Time-limit `FAILED` in `sacct` is fine if the log ends `Saved …`.

```bash
bash rosie mlflow
EXTRA='--resume /data/ai_club/noita-rl/runs/<user>/<run>/latest' sbatch rosie
uv run noita-rl compare /data/ai_club/noita-rl/runs/<user>/<run>
```

## Many runs in one job

You can have 4 jobs running at a time, but a job can use several nodes. `rosie pool FILE` trains every line of a file, a few runs per node, and starts the next line when one ends. Each line holds the variables from the table above, as you would type them before `sbatch rosie`:

```bash
cat > runs.txt <<'END'
GPU=0 NAME=base SEED=0 NUM_ENVS=16 EXTRA='--fast' CONFIG=configs/ppo_mines.toml
GPU=0 NAME=base SEED=1 NUM_ENVS=16 EXTRA='--fast' CONFIG=configs/ppo_mines.toml
GPU=0 NAME=base SEED=2 NUM_ENVS=16 EXTRA='--fast' CONFIG=configs/ppo_mines.toml
END
sbatch -N2 --ntasks-per-node=1 --cpus-per-task=72 --mem=100G --time=1-00:00:00 --wrap 'srun bash rosie pool runs.txt'
```

`PER_NODE` sets how many runs share a node (default 2). Ask for the memory and cores of all of them together, with the sizes above. If a node runs out of memory, Slurm kills games in every run on it. Take only the nodes you need, because the others can't use them until the whole job ends.

With fast Mines runs of 16 games that continue from a trained memory agent, `PER_NODE=5` on a whole node gives the most moves in total: about 840 steps/s, compared to 440 with two runs under the older code. Each run is then about a quarter slower than it is with two per node, and the five used 170 GB after five minutes, so ask for `--mem=340G`. Runs from a new agent with `ppo_mines.toml` were fastest with `PER_NODE=4` and `--mem=240G`: about 1,850 steps/s per node, compared to 1,080 with two runs, and a fifth run added almost nothing. See [systems.md](systems.md#runs-per-node).

The job's log says when each line starts and ends. A run's own log is `output/jobs/<job>-<line>.out`. `scancel` saves `latest/` in every run and starts no more lines.

## Fast mode

`--fast` (or `fast = true` under `[headless]`) runs Noita's own physics without drawing or waiting for real time. It needs no GPU:

```bash
GPU=0 NUM_ENVS=35 EXTRA='--fast' sbatch --gres=none --cpus-per-task=72 --mem=120G rosie
```

It patches each game's private copy of `noita.exe` (`src/noita_rl/game/exe_patch.py`); the install is never written, and another version of Noita is refused. A game that stops answering is restarted after 10 s instead of 60. Video turns fast mode off.

Games don't wait for each other (`training/games.py`): the trainer picks actions for whichever games are ready, in one batch. Measured with REINFORCE on one node:

| | Games | `skills` | `flat` |
| --- | --- | --- | --- |
| Fast mode | 35 | 2,280 steps/s | 2,130 steps/s |
| Four T4 GPUs | 30 | 420 steps/s | |

Without a trainer, 35 fast games reach 3,800 steps/s on `skills`. The trainer's single process is the limit now: about a third of its time goes to choosing actions and a third to receiving steps.

| Patch | Address | What changes |
| --- | --- | --- |
| `nowait` | `0xddb9cd` | No wait for the rest of 1/60 s. The physics step stays 1/60 s |
| `noswap`, `nodraw` | `0xdd9450`, `0xddbe2a` | No drawing. The lists of things to draw are still emptied (`0xf06e20`): left alone they grow 11 KB per frame |
| `inline` | `0x84c255`, `0x84c1e0` | The thread pool's tasks run at once on the main thread. Do not drop the second one: nobody waits for those tasks, and at this speed the game then crashes, probably because they overwrite the next frame's work |
| `notiles` | `0x723650` | Visible cells are not coloured |
| `lookups` | `0x7138db`, `0x45cd67` | Two kinds of particles that used that picture look in the world instead. `replay` keeps this on when it draws, or the game would change. The code sits in the function that `noprofiler` turns off |
| `tilerandom` | `0x723564`, `0x72363d`, `0x45cd91` | Colouring the cells can't change the random numbers or the clock. Only matters when `replay` draws |
| `light` | `0x6f1f0c` | Light and fog are updated on the main thread. They must be: the player code reads them |
| `fastgrid`, `sqrt` | `0x864060`, `0x44a410` | Same results with faster instructions |
| `nosound`, `noprofiler`, `noevents` | `0x47a852`, `0x45cd50`, `0xddbfb5` | No sound, no internal profiler, no window events |
| `repeat` | `0xdfd6a1`, `0xddb4c2`, `0xddbe1c`, `0x71213b`, `0x71d058`, `0xbe8435` | The same moves from a fresh launch give the same game. The clock always starts at the same time, the process ID is left out of the random seed, drawing can't change the random numbers, a particle flag that Noita leaves unset is cleared, and damaged physics bodies are handled in list order instead of memory address order. Every launch therefore starts with the same random numbers. Corpse pieces leave out the stains that only exist when the game draws |

After changing a patch, run `EXTRA='--fast' sbatch rosie dump-all` and a training run of an hour or more: crashes can be absent in short runs.

## Checkpoints, evaluate, video

Each run under `output/runs/<timestamp>-<kind>-<labels>/` (or the team copy in `/data/ai_club/noita-rl/runs/<user>/<timestamp>-<NAME>-<jobid>/`) keeps `config.json` with `kind` (`train`, `play`, `dump-obs`, `dump-all`, `verify`, `evaluate`, `record`). Training adds `episodes.csv`, `latest/` (weights on every exit), and `checkpoints/step_<N>/` every `checkpoint_every` steps from config. Cluster jobs also write `job.out` (symlink to `output/jobs/<jobid>.out`). Resume loads weights into a **new** run directory; pass `.../latest` or a `checkpoints/step_*` folder.

| Goal | Command |
| --- | --- |
| Metrics on a saved agent | `CHECKPOINT=.../latest EPISODES=50 EXTRA='--held-out' sbatch rosie evaluate` → `{run}/episodes.csv` |
| Random held-out | `AGENT=random EPISODES=50 EXTRA='--held-out' sbatch rosie evaluate` |
| Watch a trained agent (MP4) | `CHECKPOINT=.../latest COURSE=flat EXTRA='--video --steps 2000' sbatch rosie record` → `{run}/record.mp4` |
| Picture of a whole world (PNG) | `SEED=<world seed> sbatch rosie map` → `{run}/map_<seed>_<left>_<top>.png`, 1 pixel per world pixel, without darkness or light. It covers the start, the mine and the first holy mountain (`EXTRA='--left -900 --top -500 --columns 7 --rows 8'`, in tiles of 400 x 220) and takes about 4 minutes. Enemies are awake while the camera passes, so small things can differ from the start of an attempt |
| Film a moment of a past fast Mines run (MP4) | `RUN_DIR=<run folder> STEP=<step in its trace.csv> sbatch rosie replay` → `{run}/replay.mp4`. It plays that attempt's logged moves in its own world, stops if a position differs from the log (drawing can still change some games: 4 of 7 films stopped early in the last test), switches drawing on shortly before the part it films, and films 30 s before to 10 s after (`EXTRA='--before 900 --after 300'`, in moves). Runs before #17 can't be played again |
| Room layout oracle (not the policy) | `COURSE=flat EXTRA='--video' sbatch rosie dump` → `{run}/dump.mp4` next to `dump.json` |

Use the same `COURSE` / `ROOM` for `dump` and `record` when checking that headless rooms match what the agent was trained on. `record` needs `ffmpeg` (same as `dump --video`).

## Containers

```
Slurm node
└─ singularity exec noita-headless.sif
   └─ noita-rl train --num-envs N
      └─ N × (CourseEnv ──files── noita.exe + unrestricted mod copy)
```

The game waits on the file channel. Each env has its own Wine prefix, X display, and `$SCRATCH/envs/env<i>`. A dead game restarts; that episode is `reason=crash`.

Team folder `/data/ai_club/noita-rl/`: `noita-headless.sif`, read-only `game/`, `nvidia32/`, `runs/<user>/<run>/`, MLflow. Do not `rm` other people's runs. Only load checkpoints you trust.

Optional private game: `bash rosie package` where Noita is installed, `scp` the tar to `~/noita/`, `CLEAN=1 bash ~/noita/Noita-mod/rosie setup`.

**Rebuild team `noita-headless.sif`** (needs Docker on a compute node):

```bash
sbatch --cpus-per-task=8 --mem=24G --time=03:00:00 --wrap 'bash rosie build-image'
```

Or from a machine in the `docker` group: `bash rosie build-image`. Deploy writes `/data/ai_club/noita-rl/noita-headless.sif` and verifies `ffmpeg` inside the image.

## If it breaks

- Job log: `output/jobs/<jobid>.out` (also `{run}/job.out` on the cluster)
- Per-game: `$SCRATCH/envs/env<i>/` until the job ends
- One game: `srun -p batch -c 4 --mem=8G --time=1:00:00 --pty bash`, then from the clone:

```bash
singularity exec --cleanenv --bind ~/noita/game:/game:ro,$PWD:/repo,/tmp:/scratch --pwd /repo \
    /data/ai_club/noita-rl/noita-headless.sif env PYTHONPATH=/repo/src HOME=/scratch \
    python -m noita_rl.cli headless --game-dir /game --workdir /scratch/debug
```
