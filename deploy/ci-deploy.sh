#!/usr/bin/env bash
# Continuous deploy, run by the Jenkinsfile (inside the Jenkins container on the VM) after the tests pass on main:  bash deploy/ci-deploy.sh <commit-sha>
# Uses the host Docker socket; $AMFA_APP_DIR is bind-mounted at the same path in the container so compose's relative mounts resolve on the host.
# Updates the checkout to that commit, rebuilds, restarts, waits for /readyz, and rolls back to the previous commit if it never comes up.
# Needs a finished first install (bash deploy/vm-deploy.sh): deploy/.env, deploy/demo-bank.env and models/ stay in place (gitignored).
set -euo pipefail
SHA=${1:?usage: ci-deploy.sh <commit-sha>}
APP=${AMFA_APP_DIR:-$HOME/adaptive-mfa}
REPO=${AMFA_REPO:-https://github.com/poojann-pandyaa/MFA-prototype.git}
cd "$APP"
# The bind-mounted checkout is owned by the host user, not the Jenkins user: tell git that is fine (env form, no global config).
export GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=safe.directory GIT_CONFIG_VALUE_0="$APP"
[ -f deploy/.env ] && [ -f deploy/demo-bank.env ] || { echo "run deploy/vm-deploy.sh once first" >&2; exit 1; }

# The first install may have been copied in without git: adopt it in place (tracked files only; models/.env are untouched).
[ -d .git ] || { git init -q && git remote add origin "$REPO"; }
PREV=$(git rev-parse -q --verify HEAD || true)
git fetch -q --depth 50 origin main
git merge-base --is-ancestor "$SHA" FETCH_HEAD || { echo "$SHA is not on main" >&2; exit 1; }
git fetch -q --depth 1 origin "$SHA" 2>/dev/null || true

C="docker compose -f deploy/docker-compose.yml -f deploy/docker-compose.demo.yml -f deploy/docker-compose.vm.yml --env-file deploy/.env"
grep -q '^AMFA_TLS=internal' deploy/.env && C="$C -f deploy/docker-compose.selfsigned.yml"
SERVICES="postgres-core postgres-factors redis redis-factors migrate face voice ueba core retention caddy demo-bank"

release() {  # check out $1, build, start, and wait for the core to answer
  git reset -q --hard "$1"
  set -a; . deploy/.env; set +a
  $C build
  $C up -d $SERVICES
  for _ in $(seq 60); do
    $C exec -T core python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/readyz',timeout=3)" 2>/dev/null && return 0
    sleep 5
  done
  return 1
}

echo "==> deploying $SHA (was ${PREV:-nothing})"
if release "$SHA"; then
  $C ps --format 'table {{.Service}}\t{{.Status}}'
  docker image prune -f >/dev/null
  echo "==> deployed $SHA"
elif [ -n "$PREV" ]; then
  echo "==> $SHA did not come up: rolling back to $PREV" >&2
  release "$PREV" && echo "==> rolled back to $PREV" >&2
  exit 1
else
  exit 1
fi
