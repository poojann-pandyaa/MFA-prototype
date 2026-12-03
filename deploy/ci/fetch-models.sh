#!/usr/bin/env bash
# Download the gitignored model files into ./models using Docker only (no Python, pip or venv on the host).
#   bash deploy/ci/fetch-models.sh [--no-llm] [--verify]     # pinned, checksum-verified downloads; existing good files are skipped
#   bash deploy/ci/fetch-models.sh --train-risk              # also train models/risk (simulated data, a few minutes) if it is absent
# scripts/fetch_models.py uses only the Python standard library, so the plain python image is enough: nothing is installed.
set -euo pipefail
cd "$(dirname "$0")/../.."
PY=python:3.13-slim-bookworm   # same base as deploy/Dockerfile
TRAIN=0; ARGS=()
for a in "$@"; do if [ "$a" = --train-risk ]; then TRAIN=1; else ARGS+=("$a"); fi; done
mkdir -p models
USER_ARGS=(--user "$(id -u):$(id -g)" -e HOME=/tmp)
mount=(-v "$PWD:/app" -w /app)

docker run --rm "${USER_ARGS[@]}" "${mount[@]}" -e PYTHONDONTWRITEBYTECODE=1 "$PY" \
  python scripts/fetch_models.py ${ARGS[@]+"${ARGS[@]}"}

if [ "$TRAIN" = 1 ]; then
  if [ -f models/risk/ACTIVE ]; then
    echo "ok       risk/ (already trained: $(cat models/risk/ACTIVE))"
  else
    # lightgbm needs libgomp and scikit-learn, which the test image already has; --force as in deploy/Dockerfile's note
    docker build -q -f deploy/ci/Dockerfile.test -t amfa-ci:train . >/dev/null
    docker run --rm "${USER_ARGS[@]}" -v "$PWD/models:/app/models" -e AMFA_MODELS_DIR=/app/models amfa-ci:train \
      python -m amfa.engine.risk.train --force
  fi
fi
