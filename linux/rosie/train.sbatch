#!/bin/bash
# Train on N headless Noita instances on one Rosie node (Slurm + Singularity).
#   sbatch linux/rosie/train.sbatch                              # defaults below
#   NUM_ENVS=2 STEPS=2000 sbatch linux/rosie/train.sbatch        # quick smoke test
#   GPU=1 NUM_ENVS=32 sbatch --gres=gpu:t4:4 -c 40 linux/rosie/train.sbatch   # render on GPUs
#   BENCHMARK=1 ...: score the agent on the benchmark rooms when training ends
#   BENCHMARK_ARGS='--suite world_v1 --jobs 16' ...: other benchmark options (e.g. the real world)
#   OUTPUT=runs/name ...: the run directory (default runs/<time>-rosie-<job>)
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
# BENCHMARK=1: then score the trained agent on the held-out benchmark rooms (sampled and greedy).
if [ "${BENCHMARK:-0}" = 1 ]; then
    # shellcheck disable=SC2086  # BENCHMARK_ARGS holds several arguments
    noita_rl benchmark "$OUTPUT" ${BENCHMARK_ARGS:-}
fi
