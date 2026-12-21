#!/bin/bash
# Several training runs side by side in one job (Rosie allows 4 jobs per user at a time; one
# node fits about 32 games). Each argument is "name|extra train flags"; each run trains,
# then (BENCHMARK=1, the default) is scored on the benchmark rooms.
#   CONFIG=configs/ppo_curriculum.toml NUM_ENVS=16 STEPS=500000 GPU=1 \
#     sbatch --gres=gpu:t4:2 -c 64 --mem=96G linux/rosie/arms.sbatch \
#     "fixed-0.2-s1|--set curriculum.difficulty=0.2 --seed 1" "uniform-s1|--set curriculum.spread=0.5 --seed 1"
# Output: $RUNS/<name>/ and its log $RUNS/<name>.out.
#SBATCH --job-name=noita-arms
#SBATCH --partition=batch
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=64
#SBATCH --mem=96G
#SBATCH --time=06:00:00
#SBATCH --output=noita-arms-%j.out
set -euo pipefail

CONFIG=${CONFIG:-configs/ppo_curriculum.toml}
NUM_ENVS=${NUM_ENVS:-16}
STEPS=${STEPS:-}
RUNS=${RUNS:-runs/baseline}
BENCHMARK=${BENCHMARK:-1}

source "${REPO:-${NOITA_HOME:-$HOME/noita}/Noita-mod}/linux/rosie/container.sh"
mkdir -p "$REPO/$RUNS"

arm() {
    local name=$1 extra=$2
    # shellcheck disable=SC2086  # extra holds several arguments
    ENVS_DIR=envs-$name noita_rl train --config "$CONFIG" --num-envs "$NUM_ENVS" ${STEPS:+--steps "$STEPS"} \
        --output "$RUNS/$name" $extra
    if [ "$BENCHMARK" = 1 ]; then
        ENVS_DIR=envs-$name noita_rl benchmark "$RUNS/$name"
    fi
}

for spec in "$@"; do
    name=${spec%%|*}
    echo "arm $name: ${spec#*|}"
    arm "$name" "${spec#*|}" > "$REPO/$RUNS/$name.out" 2>&1 &
done
wait
echo "all arms done"
