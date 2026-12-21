#!/bin/bash
# Run any noita-rl command on a Rosie node, in the same container as train.sbatch.
#   sbatch linux/rosie/run.sbatch benchmark runs/<run>
#   GPU=1 sbatch --gres=gpu:t4:4 -c 64 --mem=96G linux/rosie/run.sbatch \
#       room movement 0 --check --difficulties 0,0.5,1 --count 12 --jobs 32
#SBATCH --job-name=noita-run
#SBATCH --partition=batch
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=16G
#SBATCH --time=04:00:00
#SBATCH --output=noita-run-%j.out
set -euo pipefail

source "${REPO:-${NOITA_HOME:-$HOME/noita}/Noita-mod}/linux/rosie/container.sh"
echo "noita-rl $*"
noita_rl "$@"
