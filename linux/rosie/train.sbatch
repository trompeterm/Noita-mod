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

CONFIG=${CONFIG:-configs/ppo_headless.toml}
NUM_ENVS=${NUM_ENVS:-14}
STEPS=${STEPS:-}
EXTRA=${EXTRA:-}
OUTPUT=${OUTPUT:-runs/$(date +%Y%m%d-%H%M%S)-rosie-${SLURM_JOB_ID:-local}}

source "${REPO:-${NOITA_HOME:-$HOME/noita}/Noita-mod}/linux/rosie/container.sh"
echo "envs $NUM_ENVS  config $CONFIG  output $OUTPUT"
# shellcheck disable=SC2086  # EXTRA holds several arguments
noita_rl train --config "$CONFIG" --num-envs "$NUM_ENVS" ${STEPS:+--steps "$STEPS"} --output "$OUTPUT" $EXTRA
