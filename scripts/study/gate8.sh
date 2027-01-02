#!/bin/bash
# gate8.sh REPO SCRIPT ARGS: gate.sh, with the n24 runs mounted read-only as /runs so another clone can test them
W=$HOME/noita/night; NS=/data/ai_club/noita-rl; REPO=$1; shift; S=/dev/shm/gate-$$; mkdir -p $S/home; trap "rm -rf $S" EXIT
SING() { singularity exec --cleanenv --bind $HOME/noita/game:/game:ro,$REPO:/repo,$S:/scratch,$W:/w,$HOME/noita/n24/output/runs/night:/runs:ro --pwd /repo $NS/noita-headless.sif env HOME=/scratch/home PYTHONPATH=/w/pydeps:/repo/src NOITA_GAME_DIR=/game "$@"; }
SING /opt/venv/bin/python "$@"
