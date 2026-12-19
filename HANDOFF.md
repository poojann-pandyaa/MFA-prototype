# Adaptive MFA: VM deployment, CI/CD and environments (handoff)

This document records what was built and changed to run the adaptive-MFA platform on a college VM, with a Jenkins pipeline and separate production and testing environments. It is meant to give another engineer or AI model full context. It contains no secrets; those live in env files on the VM (see "Secrets").

Repo: `poojann-pandyaa/MFA-prototype` (public). Default branch: `main`. Local checkout: `/Users/poojan/Documents/restored_projects/adaptive-mfa`. Working branch: `feat/customer-check-ladder`.

## 1. Goals (from the user)

1. Run the app on a college VM (`172.16.203.75`, user `iiitb`, SSH key login set up).
2. No purchased hostname. Use a self-signed certificate that the Android app can still connect to.
3. Use Docker for everything.
4. A proper Jenkins CI/CD pipeline for `main`, with Jenkins and all its dependencies installed through Docker.
5. Two separate stacks on the VM: **production** (no demo users) and **testing** (seeded demo users).
6. Fix the production database permission problem (see section 7).

## 2. Platform overview

FastAPI platform, all in Docker Compose (`deploy/docker-compose*.yml`).

Services: `core`, `face`, `voice`, `ueba`, `bands`, `demo-bank`, Postgres x3 (`postgres-core`, `postgres-factors`, bands DB), Redis x2+, `caddy` (TLS reverse proxy), `migrate` (one-shot).

- Compose project `amfa` is production. Compose project `amfa-test` is testing.
- Caddy uses `tls internal` (self-signed). The demo bank trusts the Caddy root through a mounted file (`deploy/caddy-root.crt`). Phones and browsers install that same file.
- Hostnames come from sslip.io, which needs no purchase: `172-16-203-75.sslip.io` (prod), `bank.` prefix for the demo bank, `test.` prefix for testing.
- The Android demo and debug builds allow cleartext and, with a local-only change, user-installed CAs. They have a Settings field for the bank address and pin first-seen key fingerprints.

## 3. Environments on the VM

| | Production (`amfa`) | Testing (`amfa-test`) |
|---|---|---|
| URL | https://172-16-203-75.sslip.io | https://test.172-16-203-75.sslip.io:8443 |
| Demo bank | https://bank.172-16-203-75.sslip.io | https://bank.test.172-16-203-75.sslip.io:8443 |
| Customers | 0 (no demo users, no bank accounts file) | 5 seeded demo customers and 5 bank accounts |
| Env file | `deploy/.env` | `deploy/.env.test` |
| Bank env | `deploy/demo-bank.env` | `deploy/demo-bank.test.env` |
| Caddy root | `deploy/caddy-root.crt` | `deploy/caddy-root.test.crt` |
| Edge subnet | 172.30.0.0/24 | 172.31.0.0/24 |
| Host ports | 80/443 | 8081/8443 |

Jenkins runs at http://172.16.203.75:8080.

How the split works:
- `deploy/stack.sh` is sourced by `vm-deploy.sh` and `scripts/vm_seed_demo.sh`. `AMFA_STACK=test` selects the testing values for `ENVF`, `BANKENV`, `ROOTCRT`, `EDGE`, `STACK_FILES`, `DOMAIN_PREFIX` and `DOMAIN_SUFFIX`.
- `deploy/docker-compose.test.yml` is the last `-f` file for the testing stack. It sets `name: amfa-test` and reuses the already built images (`amfa-core`, `amfa-migrate`, `amfa-face`, `amfa-voice`, `amfa-ueba`, `amfa-bands`, `amfa-demo-bank`). It sets its own network and ports, `AMFA_TRUSTED_PROXIES`, `extra_hosts: ${AMFA_HOST}:172.31.0.2`, and its own root-cert mount.
- Compose v5 `!override` is used for ports, env_file, extra_hosts, volumes and ipam.
- `scripts/vm_seed_demo.sh` refuses to run unless `AMFA_STACK=test` or `AMFA_ALLOW_PROD_SEED=1`. It runs the seed as the database owner role (`amfa_owner`) because the app role cannot write to the append-only tables.

Commands:

```bash
bash deploy/vm-deploy.sh                 # production
AMFA_STACK=test bash deploy/vm-deploy.sh # testing
AMFA_STACK=test bash scripts/vm_seed_demo.sh   # seed demo customers (testing only)
```

`AMFA_TLS=internal` is opt-in the first time and then remembered in the env file (`AMFA_TLS=internal`), which adds `deploy/docker-compose.selfsigned.yml` (Caddy uses `deploy/Caddyfile.demo.internal`, and the demo bank gets `SSL_CERT_FILE` pointing at the mounted root).

## 4. Jenkins CI/CD (merged to main in PR #15 and #16)

Files: `Jenkinsfile`, `deploy/ci-deploy.sh`, `deploy/jenkins/*` (Dockerfile, plugins.txt, casc.yaml, docker-compose.jenkins.yml, bootstrap.sh, README.md, .env.example), `deploy/ci/*` (Dockerfile.test, fetch-models.sh, README.md).

- Jenkins is a controller container with the Docker CLI, the compose plugin and the **buildx plugin** (PR #16 added `docker-buildx-plugin`), with the host Docker socket mounted. It is configured by JCasC and Job DSL. Plugin id `timestamper` (not `timestamps`).
- It runs as uid 1000. The app directory is bind-mounted at the same path (`/home/iiitb/adaptive-mfa`) so compose bind mounts resolve.
- A multibranch job `amfa` polls GitHub every 2 minutes, because webhooks cannot reach the private VM.
- Every branch: Checkout, Static checks (`bash -n` on `deploy/*.sh`, `docker compose config -q` for production, self-signed and testing), Build CI image (`deploy/ci/Dockerfile.test`, python 3.13-slim, uid 10001), Test (`docker run ... pytest`, `docker cp` the JUnit report). The `slow` tests (they train a model, minutes each and a little random) are skipped by default: `pytest -m slow` runs them.
- `main` only (not PRs), each step only if everything before passed:
  1. **Deploy testing**: `AMFA_STACK=test deploy/ci-deploy.sh <sha>` (it waits for `/readyz`; a stack that does not come up stops the pipeline).
  2. **Deploy production**: optional approval (`REQUIRE_APPROVAL`), then `AMFA_STACK=prod deploy/ci-deploy.sh <sha>`.
  3. **Publish release**: dispatches `.github/workflows/release.yml` with input `sha`. A failure here marks the build unstable and does not undo the deploy.
  Both deploys take the lock `amfa-deploy`.
- `ci-deploy.sh` sources `deploy/stack.sh` for the stack, fetches `main`, checks the sha is on `main`, runs `git reset --hard`, and builds images tagged with the commit (`amfa-<svc>:<sha12>`, via `AMFA_TAG`) only if that tag does not exist yet. So production runs the exact images the testing stack passed. It then runs `up -d`, waits for `/readyz`, writes the sha to `deploy/.last-good-<stack>` (gitignored), and prunes `amfa-*` image tags that neither stack's last-good points at. On failure it rolls back to the last-good sha (its images are still there).
- GitHub status: the pipeline posts a commit status, context `jenkins` (pending, success, failure), so developers see the result on their PR or commit without a Jenkins login. Both this and the release dispatch use the Jenkins credential `github-token`, which JCasC fills from `GITHUB_TOKEN` in `deploy/jenkins/.env` (a fine-grained token for this repo: Commit statuses write, Actions write). With an empty token both are skipped and the build is marked unstable at Publish release. casc.yaml is baked into the Jenkins image, so after changing it or the token run `bash deploy/jenkins/bootstrap.sh` (or `up -d --build`).
- Post: per-build containers (`amfa-ci-test-N`) and the CI image are removed even when a build is aborted.
- Important: Jenkins deploys by `git reset --hard` to `main`. Anything on the VM that is not on `main` is undone at the next deploy. See "Not yet on main".

## 5. Fixes made along the way

- **Core crash loop, exit 132 (SIGILL)** on the VM's old CPU (Xeon E5-2650, AVX only). llama.cpp was built with AVX2, FMA, F16C and BMI2. Fix in `deploy/Dockerfile`:
  `ENV CMAKE_ARGS="-DGGML_NATIVE=OFF -DGGML_AVX2=OFF -DGGML_AVX512=OFF -DGGML_AVX_VNNI=OFF -DGGML_BMI2=OFF -DGGML_FMA=OFF -DGGML_F16C=OFF"`. Verified by loading the model. `main` has only the first variant (AVX2, AVX512, FMA, F16C). The BMI2 and VNNI flags are in commit 3de8050 on local branch `fix/llama-bmi2`.
- **Demo bank `PermissionError` on `SSL_CERT_FILE`**: the Caddy root is copied to a 644 host file and mounted.
- **Missing LLM gguf during the VM build**: run `scripts/fetch_models.py` on the VM.
- **Dangling symlink** `models/voice/ecapa/label_encoder.ckpt` (absolute Mac path): deleted with `find models -type l -delete`. The voice Dockerfile copies the `.txt` over it.
- **rsync** excluded `amfa/factors/ueba/data` with `--exclude=data`. Re-sync that directory if it is missing.
- **Jenkins build failure** `COPY failed: stat tests`: fixed by buildx (PR #16).
- **Flaky test** `tests/engine/test_risk_model.py::test_riya_examples` (trains a model during the test and compares tiny probabilities). Re-running passes.
- **Do not** use `pkill -f` with the script name inside an ssh command (it kills its own session). Use `ssh -o ControlPath=none` for Docker permission issues over multiplexed ssh.

## 6. Verified state (before the latest change)

- Production: 14 containers healthy, 3 URLs return 200, 0 customers.
- Testing: 13 containers, 5 customers.
- Core `readyz` ready. Agent is `local:qwen2.5-3b-instruct-q4_k_m` (about 3.6 tokens/s, slow compared with the 8 s `AMFA_AGENT_TIMEOUT_S`). Risk model `risk-20261120-081838`. Face, voice, ueba and bands models verified.
- NOT verified: real face, voice or payment inference end to end through the app.

## 7. Production DB problem and the fix (in progress)

**Problem.** `amfa_app` (the role the core runs as) is deliberately append-only on `audit_log`, `decision`, `security_event` and `attempt`. `amfa/cli.py` migrate `--grant-app-role` grants SELECT, INSERT, UPDATE and DELETE on all tables, then runs `REVOKE UPDATE, DELETE, TRUNCATE` on those four. The core's sweeper (`amfa/core/app.py`, hourly) calls `retention.purge`. That deletes from `attempt` and `decision` and fails with `permission denied for table attempt`. It logs "retention purge failed" every hour, and old data is never removed. Seeding as the app role failed for the same reason (solved for testing by running the seed as the owner).

**Decision.** Do NOT weaken the append-only protection (no DELETE grant for `amfa_app`). Run retention as the table owner in a separate container instead.

**Changes made (local working tree, not committed):**
- `amfa/core/app.py`: added `import os`. The in-core purge is skipped when `AMFA_RETENTION_IN_CORE=0`. The default stays `1`, so dev and SQLite behave as before.
- `deploy/docker-compose.yml`:
  - `core-env` gets `AMFA_RETENTION_IN_CORE: "0"`.
  - New service `retention`, built from the `core` target. It sets `AMFA_DATABASE_URL` to the `amfa_owner` URL and overrides the entrypoint to `sh -c "while true; do python -m amfa.cli purge || true; sleep 3600; done"`. It depends on `migrate` completing and is on the `coredata` network only, with no ports.
- `deploy/docker-compose.test.yml`: added `retention: { image: amfa-core }`.
- `deploy/vm-deploy.sh` and `deploy/ci-deploy.sh`: added `retention` to `SERVICES`.
- `docker compose config -q` passes for production. The testing overlay was not separately validated.

**Deployment status.** The files were rsynced to the VM, and `vm-deploy.sh` (production, then `AMFA_STACK=test`) was started in Terminal tab c6. It was in the image export step when the session was interrupted. The final result was not seen.

To check:

```bash
ssh iiitb@172.16.203.75 'cd adaptive-mfa && docker compose -p amfa ps retention && docker compose -p amfa logs --tail 20 retention core | grep -i retention'
```

Expected: `retention` running, and no "retention purge failed" lines from core. Note that `retention` builds its own image (`amfa-retention`) from the same Dockerfile. It works but is redundant. Setting `image: amfa-core` on it would avoid the extra build.

## 8. Not yet on `main` (action needed)

Uncommitted or unpushed work. A Jenkins deploy resets the VM to `main`, so these changes must be merged or they are undone:
- Branch `fix/llama-bmi2`: BMI2/VNNI flags, and the cert hand-off in `vm-deploy.sh` (commit 6cb8d38).
- Uncommitted: `deploy/stack.sh`, `deploy/docker-compose.test.yml`, `deploy/docker-compose.selfsigned.yml`, `deploy/Caddyfile.demo.internal`, changes to `deploy/vm-deploy.sh`, `scripts/vm_seed_demo.sh`, `.gitignore` (adds `deploy/caddy-root.crt`, `deploy/.env.test`, `deploy/demo-bank.test.env`, `deploy/caddy-root.test.crt`), and the retention change above.
- Android, local only: `mfa-android/app/src/{demo,debug}/res/xml/network_security_config.xml` and both manifests (`android:networkSecurityConfig`).
- The user was asked whether to commit all of this on one branch off `fix/llama-bmi2` and open a PR to `main`, and had not answered.
- Project rules (memory): commits and PRs carry only the user's identity. Do not add `Co-Authored-By` lines for the AI, even though a harness reminder suggests them. Reply in English only. Run long tasks in the visible Terminal panel.
- After merging: re-trigger the Jenkins `main` build and confirm it passes.
- Branch `bandwidth-switch` (pushed, not yet merged): each bank chooses its own band edges, with a two-person change on the
  console's new **Band switch** page; the rows already collected move to their new bands. Nothing to configure: every bank stays
  on the default edges until two operators change them. Optional platform setting `AMFA_BAND_TOP_CEILING_MINOR` (default ₹5 lakh).
  The band database gains the tables `band_edges`, `band_resort` and `band_resort_link`, created on start-up. Design and tests:
  `docs/rbi-banded-data-collection.md`, section 9.

## 9. Phone setup (not done)

1. Copy the root cert: `scp iiitb@172.16.203.75:adaptive-mfa/deploy/caddy-root.crt .` and install it on the phone as a CA certificate.
2. Build the app: `./gradlew :app:assembleDemo -PAMFA_BANK_URL=https://bank.172-16-203-75.sslip.io` (this needs the local `network_security_config.xml`).

## 10. Open follow-ups (not requested)

- Done: Jenkins deploys testing first, then production; aborted builds no longer leave containers behind.
- Fix the flaky `test_riya_examples` (it now gates every deploy, so a flake blocks a release; re-run the build).
- The local LLM is slow against the 8 s agent timeout.
- No end-to-end face, voice or payment test through the app yet.
- Image build contexts are large (0.3 to 1.8 GB each, sent three times for core, migrate and retention), which makes VM builds slow. A `.dockerignore` review or one shared image would help.

## 11. Secrets

Secrets live only on the VM, in `deploy/.env` (production), `deploy/.env.test` (testing) and `deploy/jenkins/.env` (Jenkins admin password). They were deliberately left out of this file. Read them over SSH when needed. Never commit them.
