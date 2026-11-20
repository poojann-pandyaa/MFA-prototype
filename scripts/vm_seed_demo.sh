#!/usr/bin/env bash
# Put five demo customers on the Docker demo VM (deploy/vm-deploy.sh), for a live presentation. Run it on the VM, in the repo, after the
# VM runs this version of the code (git pull && bash deploy/vm-deploy.sh rebuilds the core with the demo data code):
#
#   HOME_IP="<public address of the computer you present from>" bash scripts/vm_seed_demo.sh
#
# What it does: seeds asha, kiran, nisha, pooja and vikram (90 days of payments, devices, networks, payees, and a day of decisions, held
# payments and reviews in the admin console) into the core's database, merges them into the bank's own state without touching other accounts,
# restarts the bank, creates a second console reviewer, and prints every login. The customers have no typing template, face or voice:
# you enrol your own from the app (the first sign-in goes to the setup screen).
#
# Optional environment:
#   DEMO_PASSWORD  the customers' password (default: a new random one, printed at the end)
#   HOME_IP        public address(es), space separated, of the network you will present from; without it the first payment from there
#                  looks like an unfamiliar location. Find it with:  curl -s https://ifconfig.me
#   DEMO_DEVICE    Android device id(s) shown in the app's Settings, to make that phone every customer's own phone
set -euo pipefail
cd "$(dirname "$0")/.."
say() { printf '\n\033[1m==> %s\033[0m\n' "$*"; }
[ -f deploy/.env ] && [ -s deploy/demo-bank.env ] || { echo "no deployment here: run bash deploy/vm-deploy.sh first" >&2; exit 1; }
set -a; . deploy/.env; . deploy/demo-bank.env; set +a
DOCKER=docker; docker info >/dev/null 2>&1 || DOCKER="sudo docker"
C="$DOCKER compose -f deploy/docker-compose.yml -f deploy/docker-compose.demo.yml -f deploy/docker-compose.vm.yml --env-file deploy/.env"

PASSWORD=${DEMO_PASSWORD:-$(python3 -c 'import secrets; print("Demo-" + secrets.token_urlsafe(9))')}
REVIEWER_PASSWORD=$(python3 -c 'import secrets; print("Rev-" + secrets.token_urlsafe(12))')
ARGS=""
for ip in ${HOME_IP:-}; do ARGS="$ARGS --home-ip $ip"; done
for d in ${DEMO_DEVICE:-}; do ARGS="$ARGS --device $d"; done
[ -n "${HOME_IP:-}" ] || echo "note: HOME_IP is not set, so your own network will look unfamiliar to the customers (curl -s https://ifconfig.me)"

W=$(mktemp -d); trap 'rm -rf "$W"' EXIT
STATE=/var/lib/bank/bank.json

say "reading the bank's accounts (kept as they are; a copy goes to ~/bank-state-before-demo.json)"
$C exec -T demo-bank cat "$STATE" > "$W/in.json" 2>/dev/null || echo '{}' > "$W/in.json"
python3 -c "import json,sys; json.load(open('$W/in.json'))" || { echo "the bank's state file is not valid JSON; stopping" >&2; exit 1; }
install -m 600 "$W/in.json" ~/bank-state-before-demo.json

say "seeding five customers in the core"
$C exec -T core sh -c 'cat > /tmp/bank.json' < "$W/in.json"
$C exec -T -e DEMO_PASSWORD="$PASSWORD" core python scripts/seed_demo.py --tenant demo-bank --bank-state /tmp/bank.json --presentation $ARGS
$C exec -T core cat /tmp/bank.json > "$W/out.json"
python3 - "$W/in.json" "$W/out.json" <<'EOF'
import json, sys
before, after = (json.load(open(p)) for p in sys.argv[1:3])
want = {"asha", "kiran", "nisha", "pooja", "vikram"}
assert want <= set(after), f"missing {want - set(after)}"
lost = set(before) - set(after)
assert not lost, f"would lose accounts {lost}"
print(f"bank state: {len(before)} accounts before, {len(after)} after (the five replaced, the rest untouched)")
EOF

say "giving the bank its accounts and restarting it"
$C exec -T demo-bank sh -c 'cat > /var/lib/bank/bank.json.new && mv /var/lib/bank/bank.json.new /var/lib/bank/bank.json' < "$W/out.json"
$C restart demo-bank >/dev/null

say "a second console reviewer (four-eyes needs two people)"
if $C exec -T -e AMFA_BOOTSTRAP_PASSWORD="$REVIEWER_PASSWORD" core python -m amfa.cli operator create \
     --tenant "$AMFA_TENANT_ID" --email reviewer@demo.local --role analyst >/dev/null 2>&1; then
  REVIEWER="reviewer@demo.local / $REVIEWER_PASSWORD"
else
  REVIEWER="reviewer@demo.local already exists (keep its old password)"
fi

say "checking the bank from outside"
for _ in $(seq 30); do curl -fs -o /dev/null "https://$BANK_DOMAIN/" && break; sleep 2; done
for u in asha kiran nisha pooja vikram; do
  code=$(curl -s -o /dev/null -w '%{http_code}' -X POST -H 'content-type: application/json' \
         -d "{\"username\":\"$u\",\"password\":\"$PASSWORD\"}" "https://$BANK_DOMAIN/api/login" || true)
  printf '  %-7s sign-in %s\n' "$u" "$code"
done

cat <<EOF

  Demo bank     https://$BANK_DOMAIN
  Customers     asha  kiran  nisha  pooja  vikram        password: $PASSWORD
  Console       https://$AMFA_DOMAIN/admin
                admin@demo.local / $ADMIN_PASSWORD
                $REVIEWER
                (each operator enrols an authenticator app at first sign-in)

  First sign-in of each customer: the setup screen. Add your face; then Profile > Security: voice, typing, authenticator.
  Walkthrough: docs/demo-script.md
EOF
