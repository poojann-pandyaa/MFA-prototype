#!/usr/bin/env bash
# One-time (and re-runnable) install of the Jenkins controller on the VM.  Run as iiitb:  bash deploy/jenkins/bootstrap.sh
set -euo pipefail
cd "$(dirname "$0")"
APP=/home/iiitb/adaptive-mfa
ENVF=.env
say() { printf '\n\033[1m==> %s\033[0m\n' "$*"; }
[ -d "$APP" ] || { echo "$APP not found: the app checkout must live there" >&2; exit 1; }

if ! command -v docker >/dev/null || ! docker compose version >/dev/null 2>&1; then
  say "installing Docker (sudo will ask for your password)"
  curl -fsSL https://get.docker.com | sudo sh
fi
if ! id -nG "$USER" | grep -qw docker; then sudo usermod -aG docker "$USER"; RELOGIN=1; fi
DOCKER="docker"; docker info >/dev/null 2>&1 || DOCKER="sudo docker"
[ "$DOCKER" = docker ] || echo "note: using sudo docker for this run; log out and back in so $USER can run docker directly"

GID=$(getent group docker | cut -d: -f3)
NEWPW=""
if [ ! -f "$ENVF" ]; then
  say "writing deploy/jenkins/.env"
  NEWPW=$(python3 -c 'import secrets;print(secrets.token_urlsafe(24))' 2>/dev/null || openssl rand -base64 24 | tr -d '/+=\n')
  ( umask 077; printf 'JENKINS_ADMIN_PASSWORD=%s\nDOCKER_GID=%s\n' "$NEWPW" "$GID" > "$ENVF" )
fi
chmod 600 "$ENVF"
# keep the docker gid current (it is not a secret) without touching the password
if grep -q '^DOCKER_GID=' "$ENVF"; then sed -i "s/^DOCKER_GID=.*/DOCKER_GID=$GID/" "$ENVF"; else echo "DOCKER_GID=$GID" >> "$ENVF"; fi

say "building and starting Jenkins (first build downloads plugins: a few minutes)"
$DOCKER compose -f docker-compose.jenkins.yml --env-file "$ENVF" up -d --build

say "waiting for http://localhost:8080/login"
ok=""
for _ in $(seq 100); do
  [ "$(curl -s -o /dev/null -w '%{http_code}' http://localhost:8080/login || true)" = 200 ] && { ok=1; break; }
  sleep 3
done
[ -n "$ok" ] || { echo "Jenkins did not come up in 5 minutes: $DOCKER logs jenkins" >&2; exit 1; }

say "Jenkins is up: http://172.16.203.75:8080  (user: admin)"
if [ -n "$NEWPW" ]; then
  echo "Admin password (shown once, also stored in $PWD/.env): $NEWPW"
else
  echo "Admin password: see $PWD/.env"
fi
[ -z "${RELOGIN:-}" ] || echo "You were added to the docker group: log out and back in to use docker without sudo."
