#!/usr/bin/env bash
# Unpack the 32-bit OpenGL/EGL libraries of this node's NVIDIA driver, which Noita (a 32-bit
# game) needs to render on a GPU; the nodes only install the 64-bit ones. No root needed: the
# libraries come from NVIDIA's installer for the same version. Rosie's nodes don't all run
# the same driver (610.43.02, 595.71.05, 595.58.03 in Dec 2026), and libraries from another
# version crash the game, so there's one directory per version. train.sbatch (GPU=1) runs
# this itself on whatever node it gets; it's a no-op once that version is unpacked.
#   srun -p batch --gres=gpu:t4:1 -c 2 --time=0:20:00 bash ~/noita/Noita-mod/linux/rosie/gpu_setup.sh
# Result: $NOITA_SHARED/nvidia32/<version>/ (prints the path last), shared by the team.
set -euo pipefail
NOITA_SHARED=${NOITA_SHARED:-/data/ai_club/noita-rl}
umask 002  # teammates use and lock these files too
VERSION=${VERSION:-$(nvidia-smi --query-gpu=driver_version --format=csv,noheader | head -1)}
OUT=$NOITA_SHARED/nvidia32/$VERSION
if [ -f "$OUT/10_nvidia.json" ]; then echo "$OUT"; exit 0; fi
if [ ! -w "$NOITA_SHARED/nvidia32" ]; then  # can't add to the team's: keep our own
    NOITA_SHARED=$HOME/noita
    OUT=$NOITA_SHARED/nvidia32/$VERSION
fi
mkdir -p "$NOITA_SHARED/nvidia32"
exec 9>"$NOITA_SHARED/nvidia32/.$VERSION.lock"
flock 9  # two jobs starting on new nodes at once: one downloads, the other waits
if [ -f "$OUT/10_nvidia.json" ]; then echo "$OUT"; exit 0; fi
echo "Unpacking the 32-bit libraries of NVIDIA driver $VERSION into $OUT" >&2
WORK=$(mktemp -d "${TMPDIR:-/tmp}/nvidia32.XXXXXX"); trap 'rm -rf "$WORK"' EXIT
RUN=NVIDIA-Linux-x86_64-$VERSION.run
curl -fsSL -o "$WORK/$RUN" "https://us.download.nvidia.com/XFree86/Linux-x86_64/$VERSION/$RUN"
sh "$WORK/$RUN" --extract-only --target "$WORK/nv" >/dev/null
mkdir -p "$OUT"
for lib in libEGL_nvidia libGLX_nvidia libnvidia-eglcore libnvidia-glcore libnvidia-glsi libnvidia-tls \
           libnvidia-gpucomp libnvidia-glvkspirv; do
    [ -f "$WORK/nv/32/$lib.so.$VERSION" ] && cp "$WORK/nv/32/$lib.so.$VERSION" "$OUT/"
done
ln -sf "libEGL_nvidia.so.$VERSION" "$OUT/libEGL_nvidia.so.0"
ln -sf "libGLX_nvidia.so.$VERSION" "$OUT/libGLX_nvidia.so.0"
echo '{"file_format_version":"1.0.0","ICD":{"library_path":"libEGL_nvidia.so.0"}}' > "$OUT/10_nvidia.json"
echo "$OUT"
