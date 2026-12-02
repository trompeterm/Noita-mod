#!/bin/bash
# Benchmark every checkpoint of some runs, all at once (one game each): how fast each run
# got good, not just where it ended. Sampled actions only (the headline score).
#   GPU=1 sbatch --gres=gpu:t4:4 -c 64 --mem=96G linux/rosie/curve.sbatch runs/baseline/uniform-s0 ...
# Writes <run>/benchmarks/curve-step_<N>.json; `python linux/rosie/curve.py <runs>` tabulates them.
#SBATCH --job-name=noita-curve
#SBATCH --partition=batch
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=64
#SBATCH --mem=96G
#SBATCH --time=02:00:00
#SBATCH --output=noita-curve-%j.out
set -euo pipefail

source "${REPO:-${NOITA_HOME:-$HOME/noita}/Noita-mod}/linux/rosie/container.sh"
i=0
for run in "$@"; do
    for checkpoint in "$REPO/$run"/checkpoints/step_*; do
        step=$(basename "$checkpoint")
        i=$((i + 1))
        ENVS_DIR=curve-$i noita_rl benchmark "$run/checkpoints/$step" --actions sampled \
            --output "$run/benchmarks/curve-$step.json" > /dev/null 2>&1 &
    done
done
echo "$i benchmarks started"
wait
echo "done"
