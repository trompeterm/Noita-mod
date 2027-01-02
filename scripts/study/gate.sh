#!/bin/bash
# gate.sh REPO SCRIPT ARGS: run a script inside the container, in its own scratch
W=$HOME/noita/night; NS=/data/ai_club/noita-rl; REPO=$1; shift; S=/dev/shm/gate-$$; mkdir -p $S/home; trap "rm -rf $S" EXIT
SING() { singularity exec --cleanenv --bind $HOME/noita/game:/game:ro,$REPO:/repo,$S:/scratch,$W:/w --pwd /repo $NS/noita-headless.sif env HOME=/scratch/home PYTHONPATH=/scratch/home/.local/lib/python3.12/site-packages:/repo/src NOITA_GAME_DIR=/game "$@"; }
SING /opt/venv/bin/pip install --user -q "cyclopts>=5.8.1" "pydantic>=2.14" "pydantic-settings>=2.16" "gymnasium>=1.0" 2>/dev/null
SING /opt/venv/bin/python "$@"
