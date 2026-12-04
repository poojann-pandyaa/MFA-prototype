# CI images (Docker only)

Nothing is installed on the VM host or in Jenkins: the test run and the model download both happen in containers.

- `Dockerfile.test`: the test image. Same packages as the `tests` job in `.github/workflows/ci.yml` (base, face, ueba, lightgbm, qrcode, pytest; no voice/torch), plus Node 22 (copied from the official node image; Debian's is too old) for the JavaScript tests. Runs as a non-root user. Default command: `python -m pytest`.
- `Dockerfile.test.dockerignore`: its own ignore file (the root `.dockerignore` drops `tests/`). Keeps `tests/` and the tracked `models/face` files, drops `.git`, data and other models.
- `fetch-models.sh`: downloads the gitignored model files into `./models` through a `python:3.13-slim-bookworm` container, as your own uid. `--train-risk` also trains `models/risk` (not downloadable) in the test image.

Run the tests locally with Docker only, from the repo root:

    docker build -f deploy/ci/Dockerfile.test -t amfa-ci:dev .
    docker run --rm amfa-ci:dev

Fetch the models (face, voice, LLM about 2 GB; add `--no-llm` to skip the LLM, `--verify` to only check):

    bash deploy/ci/fetch-models.sh
    bash deploy/ci/fetch-models.sh --train-risk
