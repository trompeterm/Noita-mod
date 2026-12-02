#!/bin/bash
# Shared by train.sbatch and run.sbatch: run `noita-rl <args>` inside the Singularity image,
# with node-local scratch and, with GPU=1, rendering on the job's GPUs.
#   source linux/rosie/container.sh; noita_rl train --config ...
NOITA_HOME=${NOITA_HOME:-$HOME/noita}
SIF=${SIF:-$NOITA_HOME/noita-headless.sif}
GAME=${GAME:-$NOITA_HOME/game}
REPO=${REPO:-$NOITA_HOME/Noita-mod}
# Wine prefixes and game copies go on node-local disk, not the shared home directory.
SCRATCH=${SCRATCH:-${TMPDIR:-/tmp}/noita-$USER-${SLURM_JOB_ID:-local}}
mkdir -p "$SCRATCH/home"  # Wine and Python caches stay off the shared home directory
trap 'rm -rf "$SCRATCH"' EXIT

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

echo "node $(hostname)  cpus ${SLURM_CPUS_PER_TASK:-?}  gpus ${CUDA_VISIBLE_DEVICES:-none}  scratch $SCRATCH"

# ENVS_DIR: the games' folder under scratch; give runs that share a job different ones.
noita_rl() {
    singularity exec --cleanenv "${NV[@]}" \
        --bind "$BINDS" --pwd /repo "$SIF" \
        env PYTHONPATH=/repo/src NOITA_GAME_DIR=/game NOITA_WORKDIR="/scratch/${ENVS_DIR:-envs}" HOME=/scratch/home \
        NOITA_GPU="$NOITA_GPU" python -m noita_rl.cli "$@"
}
