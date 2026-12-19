# Jenkins controller

Jenkins runs as one Docker container named `jenkins` on the VM. It builds and deploys the app by talking to the host's Docker daemon, so the real work (tests, image builds, `docker compose up`) happens in containers on the same machine.

## What runs where

- `jenkins` container: Jenkins LTS (JDK 21) plus the Docker CLI, compose plugin, git, curl and python3. 2 executors, no separate agents.
- Host Docker socket `/var/run/docker.sock` is mounted in. The `jenkins` user joins a group with the host's docker GID (`DOCKER_GID`).
- `/home/iiitb/adaptive-mfa` is mounted at the same path inside the container, and `AMFA_APP_DIR` points at it. The path must match because the host daemon resolves compose bind mounts, not the container.
- Volume `jenkins_home` holds all Jenkins state (jobs, build history, plugins, credentials).
- `casc.yaml` (Configuration as Code) sets up the admin user, permissions, the Jenkins URL and the `amfa` multibranch job. No clicking needed.

## One-time setup

1. On the VM, as `iiitb`, from the checkout: `cd ~/adaptive-mfa && bash deploy/jenkins/bootstrap.sh`.
2. Enter your sudo password when asked (Docker install, docker group).
3. Save the admin password printed at the end. It is also in `deploy/jenkins/.env` (mode 600, git-ignored).
4. Open http://172.16.203.75:8080 from the LAN and sign in as `admin`.
5. If the script says you were added to the docker group, log out and back in.

Re-running the script is safe: it keeps your `.env` and rebuilds.

## How the pipeline triggers

GitHub cannot reach a private IP, so there are no webhooks. The `amfa` job rescans the repository every 2 minutes (`periodicFolderTrigger`) and builds any branch whose commit changed. The `Jenkinsfile` in the repo root defines the build. Branches come from plain git (`git ls-remote`), which has no API rate limit. The job only discovers branches, not pull requests; switch to a `github { ... }` branch source if PR builds are wanted.

## Day-to-day

- Logs: `docker logs -f jenkins`
- Change `casc.yaml`, `plugins.txt` or the Dockerfile, then upgrade: `docker compose -f deploy/jenkins/docker-compose.jenkins.yml --env-file deploy/jenkins/.env up -d --build` (use `sudo` if you have not re-logged in). Plugins are unpinned, so a rebuild pulls the latest; pin `id:version` in `plugins.txt` for reproducibility.
- Rotate the admin password: edit `JENKINS_ADMIN_PASSWORD` in `deploy/jenkins/.env`, run the same `up -d` command (no `--build` needed). Casc resets the password at startup; if the old one still works, change it under Manage Jenkins > Users.
- Backup: `docker run --rm -v jenkins_home:/v -v "$PWD":/b alpine tar czf /b/jenkins_home.tgz -C /v .`

## Security notes

- Access to the Docker socket is root-equivalent on the VM. Anyone who can edit a Jenkinsfile that runs here, or who has Jenkins admin, can take over the host. Builds from untrusted branches or forks must not run here.
- Keep port 8080 on the LAN only (no port forwarding, no public firewall rule). It is plain HTTP, so use a long random admin password and do not reuse it.
- Anonymous users have no access. Sign-up is off.
- `.env` holds the only secret. Never commit it.

## Unsure about

The `branchSources { git { ... } }` job-dsl form follows the plugin docs but could not be tested without a running Jenkins. If the job is missing after startup, check `docker logs jenkins` for a Job DSL error and fall back to `branchSources { branchSource { source { git { ... } } } }`.
