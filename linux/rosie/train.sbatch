#!/bin/bash
# Train on N headless Noita instances on one Rosie node (Slurm + Singularity).
#   sbatch linux/rosie/train.sbatch                              # defaults below
#   NUM_ENVS=2 STEPS=2000 sbatch linux/rosie/train.sbatch        # quick smoke test
#   GPU=1 NUM_ENVS=32 sbatch --gres=gpu:t4:4 -c 40 linux/rosie/train.sbatch   # render on GPUs
# Paths default to ~/noita (see linux/rosie/README.md for the one-time setup).
#SBATCH --job-name=noita-rl
#SBATCH --partition=batch              # Rosie CPU nodes (`sinfo -s` lists partitions)
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=32             # ~2 cores per game + a few for PPO
#SBATCH --mem=48G                      # ~1 GB per game + PPO
#SBATCH --time=12:00:00
#SBATCH --output=noita-rl-%j.out
set -euo pipefail

NOITA_HOME=${NOITA_HOME:-$HOME/noita}
SIF=${SIF:-$NOITA_HOME/noita-headless.sif}
GAME=${GAME:-$NOITA_HOME/game}
REPO=${REPO:-$NOITA_HOME/Noita-mod}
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
BINDS="$GAME:/game:ro,$REPO:/repo,$SCRATCH:/scratch"
NV=()
NOITA_GPU=
if [ "${GPU:-0}" = 1 ]; then
    NV32=$(NOITA_HOME=$NOITA_HOME bash "$REPO/linux/rosie/gpu_setup.sh" | tail -1)  # this node's driver
    BINDS="$BINDS,$NV32:/nvidia32:ro"
    NV=(--nv)
    NOITA_GPU=auto
    export SINGULARITYENV_LD_LIBRARY_PATH=/nvidia32 SINGULARITYENV___EGL_VENDOR_LIBRARY_FILENAMES=/nvidia32/10_nvidia.json
    # --cleanenv drops this; gpu=auto spreads the games over these GPUs.
    export SINGULARITYENV_CUDA_VISIBLE_DEVICES=${CUDA_VISIBLE_DEVICES:-}
fi

echo "node $(hostname)  cpus ${SLURM_CPUS_PER_TASK:-?}  envs $NUM_ENVS  gpus ${CUDA_VISIBLE_DEVICES:-none}  scratch $SCRATCH"
singularity exec --cleanenv "${NV[@]}" \
    --bind "$BINDS" --pwd /repo "$SIF" \
    env PYTHONPATH=/repo/src NOITA_GAME_DIR=/game NOITA_WORKDIR=/scratch/envs HOME=/scratch/home NOITA_GPU="$NOITA_GPU" \
    python -m noita_rl.cli train --config "$CONFIG" --num-envs "$NUM_ENVS" \
        ${STEPS:+--steps "$STEPS"} --output "runs/$(date +%Y%m%d-%H%M%S)-rosie-${SLURM_JOB_ID:-local}" $EXTRA
