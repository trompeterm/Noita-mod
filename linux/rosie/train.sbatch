#!/bin/bash
# Train on N headless Noita instances on one Rosie node (Slurm + Singularity).
#   sbatch linux/rosie/train.sbatch                              # defaults below
#   NUM_ENVS=2 STEPS=2000 sbatch linux/rosie/train.sbatch        # quick smoke test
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

echo "node $(hostname)  cpus ${SLURM_CPUS_PER_TASK:-?}  envs $NUM_ENVS  scratch $SCRATCH"
singularity exec --cleanenv \
    --bind "$GAME:/game:ro,$REPO:/repo,$SCRATCH:/scratch" --pwd /repo "$SIF" \
    env PYTHONPATH=/repo/src NOITA_GAME_DIR=/game NOITA_WORKDIR=/scratch/envs HOME=/scratch/home \
    python -m noita_rl.cli train --config "$CONFIG" --num-envs "$NUM_ENVS" \
        ${STEPS:+--steps "$STEPS"} --output "runs/$(date +%Y%m%d-%H%M%S)-rosie-${SLURM_JOB_ID:-local}" $EXTRA
