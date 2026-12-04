# Which stack a deploy script acts on. Sourced by vm-deploy.sh and scripts/vm_seed_demo.sh from the repo root; not run directly.
#   production (default):  project "amfa",      deploy/.env,      ports 80/443    no demo users, ever
#   testing (AMFA_STACK=test): project "amfa-test", deploy/.env.test, ports 8081/8443, its own databases, demo users allowed
# The two stacks share nothing but the built images: separate containers, databases, volumes, secrets and network.
STACK=${AMFA_STACK:-prod}
case "$STACK" in
  prod) ENVF=deploy/.env      BANKENV=deploy/demo-bank.env      ROOTCRT=deploy/caddy-root.crt      EDGE=172.30.0 STACK_FILES=""
        DOMAIN_PREFIX="" DOMAIN_SUFFIX="" ;;
  test) ENVF=deploy/.env.test BANKENV=deploy/demo-bank.test.env ROOTCRT=deploy/caddy-root.test.crt EDGE=172.31.0 STACK_FILES="-f deploy/docker-compose.test.yml"
        DOMAIN_PREFIX="test." DOMAIN_SUFFIX=":8443" ;;
  *) echo "AMFA_STACK must be prod or test" >&2; exit 1 ;;
esac
