#!/usr/bin/env bash
# On your Windows PC (Git Bash, Docker Desktop running): build the image and pack what
# Rosie needs into dist/: the container image and the Noita install.
#   bash linux/rosie/package.sh
#   NOITA=/path/to/Noita bash linux/rosie/package.sh     # a non-default install
set -euo pipefail
cd "$(dirname "$0")/../.."
NOITA=${NOITA:-"/c/Program Files (x86)/Steam/steamapps/common/Noita"}
mkdir -p dist
docker build -t noita-headless:latest linux/
docker save noita-headless:latest | gzip -1 > dist/noita-headless.tar.gz   # ~1 GB
tar -C "$NOITA" --exclude=./mods/noita_rl --exclude=./logger.txt --exclude='./crashes/*' \
    -czf dist/noita-game.tar.gz .                                             # ~1.4 GB
ls -lh dist/
echo "Next: scp dist/* <you>@dh-mgmt1.hpc.msoe.edu:noita/   (see linux/rosie/README.md)"
