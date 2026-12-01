#!/usr/bin/env bash
# On Rosie, once (and again whenever the image or the game changes), after copying
# dist/* to ~/noita: unpack the game and build the .sif. Takes ~3 minutes; no root needed.
#   bash ~/noita/Noita-mod/linux/rosie/setup.sh
#   CLEAN=1 bash ...    # also delete the uploaded archives afterwards (~2.4 GB)
set -euo pipefail
NOITA_HOME=${NOITA_HOME:-$HOME/noita}
cd "$NOITA_HOME"
if [ -f noita-game.tar.gz ]; then
    rm -rf game && mkdir game && tar -xzf noita-game.tar.gz -C game
fi
[ -f noita-headless.tar.gz ] && gunzip -f noita-headless.tar.gz
# Build on node-local /tmp: the shared home directory is slow and nearly full.
export SINGULARITY_TMPDIR=${SINGULARITY_TMPDIR:-/tmp/$USER-sbuild}
export SINGULARITY_CACHEDIR=${SINGULARITY_CACHEDIR:-/tmp/$USER-scache}
mkdir -p "$SINGULARITY_TMPDIR" "$SINGULARITY_CACHEDIR"
singularity build --force noita-headless.sif docker-archive://noita-headless.tar
rm -rf "$SINGULARITY_TMPDIR"
singularity exec noita-headless.sif sh -c 'wine --version && python -c "import stable_baselines3"'
[ "${CLEAN:-0}" = 1 ] && rm -f noita-headless.tar noita-game.tar.gz
echo "Ready: $NOITA_HOME/game and $NOITA_HOME/noita-headless.sif"
