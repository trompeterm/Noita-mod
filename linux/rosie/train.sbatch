#!/bin/bash
# Train on N headless Noita instances on one Rosie node (Slurm + Singularity).
#   sbatch linux/rosie/train.sbatch                              # defaults below
#   NUM_ENVS=2 STEPS=2000 sbatch linux/rosie/train.sbatch        # quick smoke test
#   GPU=1 NUM_ENVS=32 sbatch --gres=gpu:t4:4 -c 40 linux/rosie/train.sbatch   # render on GPUs
# Submit it from your clone of the repo: that code is what trains. The container, GPU
# libraries, runs and MLflow database are the team's, in $NOITA_SHARED (linux/rosie/README.md).
#SBATCH --job-name=noita-rl
#SBATCH --partition=batch              # Rosie CPU nodes (`sinfo -s` lists partitions)
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=32             # ~2 cores per game + a few for PPO
#SBATCH --mem=48G                      # ~1 GB per game + PPO
#SBATCH --time=12:00:00
#SBATCH --output=noita-rl-%j.out
#SBATCH --signal=B:TERM@120            # stop 2-3 min before the time limit, to save first
set -euo pipefail

export NOITA_SHARED=${NOITA_SHARED:-/data/ai_club/noita-rl}
umask 000  # everyone on Rosie can read and change what we write in the shared folder
SIF=${SIF:-$NOITA_SHARED/noita-headless.sif}
# The game: your own copy if you have one, else the team's.
if [ -z "${GAME:-}" ]; then
    GAME=$HOME/noita/game
    [ -d "$GAME" ] || [ ! -r "$NOITA_SHARED/game/noita.exe" ] || GAME=$NOITA_SHARED/game
fi
REPO=${REPO:-${SLURM_SUBMIT_DIR:-$PWD}}
[ -f "$REPO/src/noita_rl/cli.py" ] || { echo "Submit this from the top folder of your clone (or set REPO); $REPO isn't one"; exit 1; }
[ -d "$GAME" ] || { echo "No Noita at $GAME: see 'Setup' in linux/rosie/README.md"; exit 1; }
WHO=${USER%%@*}
RUNS=$NOITA_SHARED/runs/$WHO
RUN=$(date +%Y%m%d-%H%M%S)-${NAME:-rosie}-${SLURM_JOB_ID:-local}
mkdir -p "$RUNS"
# The team database, made once (one job at a time, and writable for teammates).
if [ -z "${MLFLOW_TRACKING_URI+set}" ]; then
    MLFLOW_TRACKING_URI="sqlite:///$NOITA_SHARED/mlflow/mlflow.db?timeout=60"
    if [ ! -s "$NOITA_SHARED/mlflow/mlflow.db" ]; then
        mkdir -p "$NOITA_SHARED/mlflow"
        (flock 9; touch "$NOITA_SHARED/mlflow/mlflow.db"; chmod a+rw "$NOITA_SHARED/mlflow/mlflow.db"
         singularity exec --cleanenv --bind "$NOITA_SHARED:$NOITA_SHARED" "$SIF" mlflow db upgrade "$MLFLOW_TRACKING_URI"
        ) 9>"$NOITA_SHARED/mlflow/.lock" || echo "Could not create the MLflow database; training anyway"
    fi
    # Anyone on Rosie can write to the database, so keep a copy per day.
    BACKUP=$NOITA_SHARED/backups/mlflow-$(date +%Y%m%d).db
    if [ -w "$NOITA_SHARED/backups" ] && [ ! -e "$BACKUP" ]; then
        python3 -c 'import sqlite3, sys; sqlite3.connect(sys.argv[1], timeout=60).backup(sqlite3.connect(sys.argv[2]))' \
            "$NOITA_SHARED/mlflow/mlflow.db" "$BACKUP" || echo "Could not back up the MLflow database; training anyway"
    fi
fi
COMMIT=$(git -C "$REPO" rev-parse --short HEAD 2>/dev/null || true)
[ -z "$(git -C "$REPO" status --porcelain --untracked-files=no 2>/dev/null)" ] || COMMIT=$COMMIT-modified
CONFIG=${CONFIG:-configs/ppo_headless.toml}
NUM_ENVS=${NUM_ENVS:-14}
STEPS=${STEPS:-}
EXTRA=${EXTRA:-}
# Wine prefixes and game copies go on node-local disk, not the shared home directory.
SCRATCH=${SCRATCH:-${TMPDIR:-/tmp}/noita-$USER-${SLURM_JOB_ID:-local}}
mkdir -p "$SCRATCH"
trap 'rm -rf "$SCRATCH"' EXIT

mkdir -p "$SCRATCH/home"  # Wine and Python caches stay off the shared home directory

# GPU=1: render on the job's GPUs (sbatch --gres=gpu:t4:N) instead of the CPU, with the
# 32-bit libraries of this node's driver (unpacked by gpu_setup.sh on first use).
BINDS="$GAME:/game:ro,$REPO:/repo,$SCRATCH:/scratch,$NOITA_SHARED:$NOITA_SHARED"
NV=()
NOITA_GPU=
if [ "${GPU:-0}" = 1 ]; then
    NV32=$(bash "$REPO/linux/rosie/gpu_setup.sh" | tail -1)  # this node's driver
    BINDS="$BINDS,$NV32:/nvidia32:ro"
    NV=(--nv)
    NOITA_GPU=auto
    export SINGULARITYENV_LD_LIBRARY_PATH=/nvidia32 SINGULARITYENV___EGL_VENDOR_LIBRARY_FILENAMES=/nvidia32/10_nvidia.json
    # --cleanenv drops this; gpu=auto spreads the games over these GPUs.
    export SINGULARITYENV_CUDA_VISIBLE_DEVICES=${CUDA_VISIBLE_DEVICES:-}
fi

echo "run $RUNS/$RUN  code ${COMMIT:-unknown}"
echo "node $(hostname)  cpus ${SLURM_CPUS_PER_TASK:-?}  envs $NUM_ENVS  gpus ${CUDA_VISIBLE_DEVICES:-none}  scratch $SCRATCH"
# In the background, so this script can pass a stop signal on to training and wait while it
# saves; if the script just died, Slurm would kill training with it.
singularity exec --cleanenv "${NV[@]}" \
    --bind "$BINDS" --pwd /repo "$SIF" \
    env PYTHONPATH=/repo/src NOITA_GAME_DIR=/game NOITA_WORKDIR=/scratch/envs HOME=/scratch/home NOITA_GPU="$NOITA_GPU" \
    MLFLOW_TRACKING_URI="$MLFLOW_TRACKING_URI" \
    NOITA_USER="$WHO" NOITA_GIT="$COMMIT" NOITA_JOB="${SLURM_JOB_ID:-}" \
    python -m noita_rl.cli train --config "$CONFIG" --num-envs "$NUM_ENVS" \
        ${STEPS:+--steps "$STEPS"} --output "$RUNS/$RUN" $EXTRA &
TRAINING=$!
trap 'kill -TERM $TRAINING 2>/dev/null || true' TERM INT
while true; do  # a signal also ends `wait`, so wait again until training is really over
    STATUS=0
    wait $TRAINING || STATUS=$?
    kill -0 $TRAINING 2>/dev/null || break
done
exit $STATUS
