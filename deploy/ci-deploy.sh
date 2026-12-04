#!/usr/bin/env bash
# Continuous deploy, run by the Jenkinsfile (inside the Jenkins container on the VM) after the tests pass on main:
#   AMFA_STACK=test bash deploy/ci-deploy.sh <commit-sha>     the testing stack first, which must also pass one Rs100 payment
#   AMFA_STACK=prod bash deploy/ci-deploy.sh <commit-sha>     then production, on the very same images
# Uses the host Docker socket; $AMFA_APP_DIR is bind-mounted at the same path in the container so compose's relative mounts resolve on the host.
#
# Images are tagged with the commit (amfa-<service>:<sha12>, AMFA_TAG in the compose files) and built once: the production deploy
# reuses what the testing stack ran. A stack that comes up and passes its checks is recorded in deploy/.last-good-<stack>; one that
# fails to build or start, never answers /readyz, or (testing) fails the payment goes back to that commit's images (rebuilt only if they were pruned). Images of commits no stack runs any more are removed.
# Needs a finished first install of that stack (deploy/vm-deploy.sh, with AMFA_STACK=test for testing): its env files stay in place.
set -euo pipefail
SHA=${1:?usage: [AMFA_STACK=prod|test] ci-deploy.sh <commit-sha>}
APP=${AMFA_APP_DIR:-$HOME/adaptive-mfa}
REPO=${AMFA_REPO:-https://github.com/poojann-pandyaa/MFA-prototype.git}
cd "$APP"
# The bind-mounted checkout is owned by the host user, not the Jenkins user: tell git that is fine (env form, no global config).
export GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=safe.directory GIT_CONFIG_VALUE_0="$APP"

# The first install may have been copied in without git: adopt it in place (tracked files only; models/.env are untouched).
[ -d .git ] || { git init -q && git remote add origin "$REPO"; }
WAS=$(git rev-parse -q --verify HEAD || true)
git fetch -q --depth 50 origin main
git merge-base --is-ancestor "$SHA" FETCH_HEAD || { echo "$SHA is not on main" >&2; exit 1; }
git fetch -q --depth 1 origin "$SHA" 2>/dev/null || true
git reset -q --hard "$SHA"                       # stack.sh and the compose files of the commit being deployed

. deploy/stack.sh                                # STACK, ENVF, BANKENV, STACK_FILES for AMFA_STACK=prod|test
[ -f "$ENVF" ] && [ -f "$BANKENV" ] || { echo "run AMFA_STACK=$STACK bash deploy/vm-deploy.sh once first" >&2; exit 1; }
GOOD=deploy/.last-good-$STACK                    # gitignored
PREV=$(cat "$GOOD" 2>/dev/null || echo "$WAS")   # before the first recorded deploy: whatever the checkout held

C="docker compose -f deploy/docker-compose.yml -f deploy/docker-compose.demo.yml -f deploy/docker-compose.vm.yml --env-file $ENVF"
grep -q '^AMFA_TLS=internal' "$ENVF" && C="$C -f deploy/docker-compose.selfsigned.yml"
C="$C $STACK_FILES"
SERVICES="postgres-core postgres-factors redis redis-factors migrate face voice ueba core retention caddy demo-bank"   # core brings bands

release() {  # check out $1, start it on its own images (building them only if missing), and wait for the core to answer
  # Called from `if`, where bash ignores set -e: every step must fail the release itself, or a failed build would leave the
  # old containers answering /readyz and the new commit would be recorded as good.
  git reset -q --hard "$1" || { echo "==> checkout of $1 failed" >&2; return 1; }
  set -a; . "$ENVF"; set +a
  export AMFA_TAG=${1:0:12}
  docker image inspect "amfa-core:$AMFA_TAG" >/dev/null 2>&1 || $C build || { echo "==> image build failed" >&2; return 1; }
  $C up -d $SERVICES || { echo "==> containers did not start" >&2; return 1; }
  for _ in $(seq 60); do
    $C exec -T core python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/readyz',timeout=3)" 2>/dev/null && return 0
    sleep 5
  done
  return 1
}

pay_check() {  # testing stack only: one Rs100 payment through the bank's public https address (scripts/smoke_demo.py --one),
  # run from the core image just deployed, so the check is the one this commit ships. Production gets no test customers.
  [ "$STACK" = test ] || return 0
  local ca=()
  [ -f "$ROOTCRT" ] && ca=(-e SMOKE_CA=/ca.crt -v "$APP/$ROOTCRT:/ca.crt:ro")   # same path on the host, where the daemon resolves it
  docker run --rm --entrypoint python -e BANK="https://${BANK_DOMAIN:-bank.$AMFA_DOMAIN}" ${ca[@]+"${ca[@]}"} \
    "amfa-core:$AMFA_TAG" scripts/smoke_demo.py --one || { echo "==> the Rs100 payment check failed on $STACK" >&2; return 1; }
}

prune() {  # keep the images of the commit each stack runs, plus :latest (manual vm-deploy.sh runs); remove the rest
  local keep img
  keep=" latest $(cut -c1-12 deploy/.last-good-* 2>/dev/null | tr '\n' ' ') "
  docker images --format '{{.Repository}}:{{.Tag}}' | grep -E '^amfa-(core|migrate|face|voice|ueba|bands|demo-bank):' | while read -r img; do
    case "$keep" in *" ${img#*:} "*) ;; *) docker rmi "$img" >/dev/null 2>&1 || true ;; esac
  done
  docker image prune -f >/dev/null
}

echo "==> deploying $SHA to $STACK (was ${PREV:-nothing})"
if release "$SHA" && pay_check; then          # recorded as good only once every check has passed
  echo "$SHA" > "$GOOD"
  $C ps --format 'table {{.Service}}\t{{.Status}}'
  prune
  echo "==> $STACK runs $SHA"
elif [ -n "$PREV" ] && [ "$PREV" != "$SHA" ]; then
  echo "==> $SHA failed on $STACK: rolling back to $PREV" >&2
  release "$PREV" && echo "==> $STACK rolled back to $PREV" >&2
  exit 1
else
  exit 1
fi
