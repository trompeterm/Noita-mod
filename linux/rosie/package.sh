#!/usr/bin/env bash
# On a machine where Noita is installed (Git Bash is fine): pack what Rosie needs into
# dist/. With Docker available, also build the container image (see GAME_ONLY).
#   bash linux/rosie/package.sh
#   GAME_ONLY=1 bash ...    # just the game: the container is shared on Rosie
#   NOITA=/path/to/Noita bash linux/rosie/package.sh     # a non-default install
set -euo pipefail
cd "$(dirname "$0")/../.."
NOITA=${NOITA:-"/c/Program Files (x86)/Steam/steamapps/common/Noita"}
mkdir -p dist
if [ "${GAME_ONLY:-0}" != 1 ]; then
docker build -t noita-headless:latest linux/
docker save noita-headless:latest | gzip -1 > dist/noita-headless.tar.gz   # ~1 GB
fi
tar -C "$NOITA" --exclude=./mods/noita_rl --exclude=./logger.txt --exclude='./crashes/*' \
    -czf dist/noita-game.tar.gz .                                             # ~1.4 GB
ls -lh dist/
echo "Next: scp dist/* <you>@dh-mgmt1.hpc.msoe.edu:noita/   (see linux/rosie/README.md)"
