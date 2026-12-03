#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
C="docker compose -f deploy/docker-compose.yml -f deploy/docker-compose.demo.yml -f deploy/docker-compose.vm.yml --env-file deploy/.env"
# AMFA_TLS=internal: no public hostname, so Caddy signs its own certificate (remembered in deploy/.env for later deploys)
K=""; if [ "${AMFA_TLS:-}" = internal ] || grep -qs '^AMFA_TLS=internal' deploy/.env; then
  C="$C -f deploy/docker-compose.selfsigned.yml"; K="k"; AMFA_TLS=internal; fi
say() { printf '\n\033[1m==> %s\033[0m\n' "$*"; }

if ! command -v docker >/dev/null || ! docker compose version >/dev/null 2>&1; then
  say "installing Docker"
  curl -fsSL https://get.docker.com | sudo sh
fi
DOCKER="docker"; docker info >/dev/null 2>&1 || DOCKER="sudo docker"
C="${C/docker/$DOCKER}"

IP=$(curl -fs -H 'Metadata-Flavor: Google' \
  http://metadata.google.internal/computeMetadata/v1/instance/network-interfaces/0/access-configs/0/external-ip \
  || curl -fs https://api.ipify.org)
DOMAIN=${1:-${IP//./-}.sslip.io}

if [ ! -f deploy/.env ]; then
  say "generating deploy/.env for $DOMAIN"
  umask 077
  python3 - "$DOMAIN" > deploy/.env <<'EOF'
import base64, os, secrets, sys
d = sys.argv[1]
k = lambda: "v1:" + base64.b64encode(secrets.token_bytes(32)).decode()
t = lambda n=32: secrets.token_urlsafe(n)
print(f"""AMFA_DOMAIN={d}
BANK_DOMAIN=bank.{d}
AMFA_PUBLIC_URL=https://{d}
ACME_EMAIL=unused@invalid
AMFA_MASTER_KEYS={k()}
AMFA_FACTOR_MASTER_KEYS={k()}
AMFA_BANDS_MASTER_KEYS={k()}
AMFA_INTERNAL_TOKEN={t()}
AMFA_IP_SALT={t()}
DB_OWNER_PASSWORD={t(24)}
DB_APP_PASSWORD={t(24)}
DB_FACTOR_PASSWORD={t(24)}
DB_BANDS_PASSWORD={t(24)}
REDIS_PASSWORD={t(24)}
AMFA_AGENT_BACKEND={os.environ.get('AMFA_AGENT_BACKEND', 'local')}
AMFA_KEY_PROVIDER=env
AMFA_VOICE_PROMPT_CHECK=advisory
ADMIN_PASSWORD=Amfa-{t(15)}
BANK_SESSION_SECRET={secrets.token_hex(32)}""")
EOF
  umask 022
fi
# a .env from before the band service: give it the band service's own key and database password
for v in AMFA_BANDS_MASTER_KEYS DB_BANDS_PASSWORD; do
  if ! grep -q "^$v=" deploy/.env; then
    if [ "$v" = AMFA_BANDS_MASTER_KEYS ]; then val="v1:$(python3 -c 'import base64,secrets;print(base64.b64encode(secrets.token_bytes(32)).decode())')"
    else val="$(python3 -c 'import secrets;print(secrets.token_urlsafe(24))')"; fi
    printf '%s=%s
' "$v" "$val" >> deploy/.env
  fi
done
# one-time codes: there is no email or SMS here, so the core hands each code to the demo bank over a signed webhook
# (the bank's address is fixed in docker-compose.demo.yml) and the bank shows it as "Show demo code". Without these two the
# core fails any step that needs a code with "internal error". Added to a .env from before this too.
grep -q '^AMFA_OTP_WEBHOOK_URL=' deploy/.env || echo 'AMFA_OTP_WEBHOOK_URL=http://172.30.0.20:8050/webhooks/otp' >> deploy/.env
grep -q '^AMFA_OTP_WEBHOOK_SECRET=' deploy/.env || echo "AMFA_OTP_WEBHOOK_SECRET=$(python3 -c 'import secrets;print(secrets.token_urlsafe(36))')" >> deploy/.env
[ "${AMFA_TLS:-}" != internal ] || grep -q '^AMFA_TLS=' deploy/.env || echo 'AMFA_TLS=internal' >> deploy/.env
set -a; . deploy/.env; set +a
[ -f deploy/demo-bank.env ] || install -m 600 /dev/null deploy/demo-bank.env

say "building images (first run: 10-20 minutes)"
$C build

say "starting the platform"
SERVICES="postgres-core postgres-factors redis redis-factors migrate face voice ueba core caddy"
$C up -d $SERVICES
for _ in $(seq 120); do
  $C exec -T core python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/readyz',timeout=3)" 2>/dev/null && break
  sleep 5
done

if [ ! -s deploy/demo-bank.env ]; then
  say "creating the platform admin, the Demo Bank tenant and its API key"
  $C exec -T -e AMFA_BOOTSTRAP_PASSWORD="$ADMIN_PASSWORD" core python -m amfa.cli init --admin-email admin@demo.local
  TID=$($C exec -T core python -m amfa.cli tenant create --name "Demo Bank" --slug demo-bank 2>/dev/null \
        | python3 -c "import json,sys;print(json.load(sys.stdin)['id'])")
  KEY=$($C exec -T core python -m amfa.cli apikey create --tenant "$TID" --name demo-bank \
        --scopes users:write,users:read,transactions:write,transactions:read,proofs:verify,events:read,policy:read,policy:write,webhooks:write 2>/dev/null)
  umask 077
  python3 - "$TID" "$KEY" > deploy/demo-bank.env <<EOF
import json, sys
k = json.loads(sys.argv[2])
print(f"AMFA_BASE_URL=https://$AMFA_DOMAIN\nAMFA_TENANT_ID={sys.argv[1]}\nAMFA_TENANT_SLUG=demo-bank")
print(f"AMFA_KEY_ID={k['keyId']}\nAMFA_KEY_SECRET={k['secret']}\nBANK_SESSION_SECRET=$BANK_SESSION_SECRET")
EOF
  umask 022
fi

say "waiting for the TLS certificate"
for _ in $(seq 60); do curl -fs$K -o /dev/null "https://$AMFA_DOMAIN/healthz" && break; sleep 5; done

if [ -n "$K" ]; then   # self-signed: hand Caddy's root certificate to the bank (and to you, for phones and browsers)
  $C cp caddy:/data/caddy/pki/authorities/local/root.crt deploy/caddy-root.crt
  chmod 644 deploy/caddy-root.crt
fi

say "starting the demo bank and allowing it to embed the approval pages"
$C up -d demo-bank
sleep 5
$C exec -T demo-bank python - "https://bank.$AMFA_DOMAIN" <<'EOF'
import os, sys
sys.path.insert(0, "sdk/python")
from amfa_client import AmfaClient
c = AmfaClient(os.environ["AMFA_BASE_URL"], os.environ["AMFA_KEY_ID"], os.environ["AMFA_KEY_SECRET"])
cur = c.request("GET", "/v1/policy"); pol = cur["policy"]
changed = pol.get("allowedEmbedOrigins") != [sys.argv[1]]
pol["allowedEmbedOrigins"] = [sys.argv[1]]
# The Android app makes a key in the phone at sign-up. The phone proves that key with a fingerprint or screen lock, the DEVICE
# check; if the bank does not permit it, nothing can prove the key and every payment from that phone goes to review.
if "DEVICE" not in pol.get("permittedFactors", []):
    pol["permittedFactors"] = [*pol.get("permittedFactors", []), "DEVICE"]
    changed = True
if changed:
    c.request("PUT", "/v1/policy", {"expectedVersion": cur["version"], "policy": pol})
print("embed origin:", sys.argv[1], "| permitted checks:", pol["permittedFactors"])
EOF

say "checks"
for u in "https://$AMFA_DOMAIN/readyz" "https://$AMFA_DOMAIN/admin" "https://bank.$AMFA_DOMAIN/"; do
  printf '  %s  %s\n' "$(curl -s$K -o /dev/null -m 20 -w '%{http_code}' "$u")" "$u"
done
$C ps --format 'table {{.Service}}\t{{.Status}}'
cat <<EOF

  Demo bank:      https://bank.$AMFA_DOMAIN
  Admin console:  https://$AMFA_DOMAIN/admin   (admin@demo.local / ADMIN_PASSWORD in deploy/.env)
EOF
