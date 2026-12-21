#!/usr/bin/env bash
# Browse everyone's runs. On Rosie's login node, from your clone:
#   bash linux/rosie/mlflow.sh        # then run the ssh command it prints on your laptop; Ctrl+C stops it
set -euo pipefail
NOITA_SHARED=${NOITA_SHARED:-/data/ai_club/noita-rl}
umask 002
PORT=${PORT:-$((20000 + $(id -u) % 20000))}  # your own port, so teammates can browse at the same time
echo "On your laptop:  ssh -N -L 5000:127.0.0.1:$PORT $(hostname -f)     then open http://localhost:5000"
exec singularity exec --cleanenv --bind "$NOITA_SHARED:$NOITA_SHARED" "$NOITA_SHARED/noita-headless.sif" \
    mlflow server --host 127.0.0.1 --port "$PORT" --workers 1 \
    --backend-store-uri "sqlite:///$NOITA_SHARED/mlflow.db?timeout=60" --default-artifact-root "$NOITA_SHARED/mlflow-artifacts"
