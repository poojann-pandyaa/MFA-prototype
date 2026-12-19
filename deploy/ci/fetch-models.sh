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
  python scripts/fetch_models.py ${ARGS[@]+"${ARGS[@]}"} || true   # the layer-4 graph is reported missing here; built below

# The replay detector's graph: the pinned W2V2-AASIST graph with its layer-4 output added (scripts/voice_pad_layer4.py).
# Building it needs the onnx package, installed only inside this throwaway container; the result is checked against its pin.
L4=models/voice/w2v2_aasist/w2v2-aasist-l4.onnx
if [ -f models/voice/w2v2_aasist/w2v2-aasist.onnx ] && [[ " ${ARGS[*]-} " != *" --verify "* ]]; then
  docker run --rm "${USER_ARGS[@]}" "${mount[@]}" -e PYTHONDONTWRITEBYTECODE=1 -e PYTHONUSERBASE=/tmp/py "$PY" \
    sh -c 'pip install -q --user onnx==1.24.0 && python scripts/fetch_models.py --no-llm' \
    || { echo "could not build $L4" >&2; exit 1; }
fi
docker run --rm "${USER_ARGS[@]}" "${mount[@]}" -e PYTHONDONTWRITEBYTECODE=1 "$PY" \
  python scripts/fetch_models.py --verify --no-llm || { echo "some model files are still missing (see above)" >&2; exit 1; }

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
