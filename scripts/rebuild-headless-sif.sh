#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
NOITA_SHARED=${NOITA_SHARED:-/data/ai_club/noita-rl}
SRC=${SRC:-$NOITA_SHARED/noita-headless.sif}
WORK=${TMPDIR:-/tmp}/noita-headless-build-$$
mkdir -p "$WORK"
trap 'rm -rf "$WORK"' EXIT

deploy_sif() {
  local candidate=$1
  singularity exec "$candidate" ffmpeg -version | head -1
  singularity exec "$candidate" sh -c 'wine --version && python -c "import torch, mlflow"'
  cp "$candidate" "$NOITA_SHARED/.new-$$.sif"
  mv -f "$NOITA_SHARED/.new-$$.sif" "$NOITA_SHARED/noita-headless.sif"
  sha256sum "$candidate" | awk '{print $1}' > "$NOITA_SHARED/noita-headless.sif.id"
  echo "Deployed $NOITA_SHARED/noita-headless.sif"
}

if docker info >/dev/null 2>&1; then
  echo "Building Docker image from $ROOT/Dockerfile"
  docker build -t noita-headless:latest -f "$ROOT/Dockerfile" "$ROOT"
  TAR=$WORK/noita-headless.tar
  docker save noita-headless:latest -o "$TAR"
  SING_WORK=$WORK/sing
  mkdir -p "$SING_WORK"
  export SINGULARITY_TMPDIR=$SING_WORK/tmp
  export SINGULARITY_CACHEDIR=$SING_WORK/cache
  mkdir -p "$SINGULARITY_TMPDIR" "$SINGULARITY_CACHEDIR"
  NEW=$WORK/noita-headless.sif
  singularity build --force "$NEW" "docker-archive://$TAR"
  deploy_sif "$NEW"
  exit 0
fi

echo "Docker unavailable; rebuilding from $SRC with static ffmpeg"
[ -f "$SRC" ] || { echo "missing $SRC" >&2; exit 1; }
SBOX=$WORK/sbox
singularity build --sandbox "$SBOX" "$SRC"
DL=$WORK/ffmpeg-static
mkdir -p "$DL"
curl -fsSL -o "$DL/ffmpeg.tar.xz" https://johnvansickle.com/ffmpeg/releases/ffmpeg-release-amd64-static.tar.xz
tar -xJf "$DL/ffmpeg.tar.xz" -C "$DL"
FFDIR=$(find "$DL" -maxdepth 1 -type d -name 'ffmpeg-*-amd64-static' | head -1)
install -m 0755 "$FFDIR/ffmpeg" "$FFDIR/ffprobe" "$SBOX/usr/local/bin/"
if ! grep -q '/usr/local/bin' "$SBOX/.singularity.d/env/90-environment.sh"; then
  echo 'export PATH="/usr/local/bin:${PATH}"' >> "$SBOX/.singularity.d/env/90-environment.sh"
fi
NEW=$WORK/noita-headless.sif
singularity build --force "$NEW" "$SBOX"
deploy_sif "$NEW"