FROM jenkins/jenkins:lts-jdk21
USER root

# Docker CLI + compose and buildx plugins from Docker's official apt repo (without buildx, `docker build` falls back to the
# legacy builder, which ignores deploy/ci/Dockerfile.test.dockerignore) (the daemon is the host's, via the mounted socket)
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl gnupg git bash python3 \
 && . /etc/os-release \
 && install -m 0755 -d /etc/apt/keyrings \
 && curl -fsSL "https://download.docker.com/linux/${ID}/gpg" -o /etc/apt/keyrings/docker.asc \
 && echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/${ID} ${VERSION_CODENAME} stable" \
      > /etc/apt/sources.list.d/docker.list \
 && apt-get update \
 && apt-get install -y --no-install-recommends docker-ce-cli docker-compose-plugin docker-buildx-plugin \
 && rm -rf /var/lib/apt/lists/*

# jenkins gets the host's docker group id so it can use /var/run/docker.sock
ARG DOCKER_GID=988
RUN g=$(getent group "${DOCKER_GID}" | cut -d: -f1 || true) \
 && if [ -z "$g" ]; then groupadd -g "${DOCKER_GID}" dockerhost && g=dockerhost; fi \
 && usermod -aG "$g" jenkins

# The app checkout is bind-mounted here at the same path as on the host; uid 1000 matches, other owners would trip git
RUN git config --system --add safe.directory /home/iiitb/adaptive-mfa

COPY plugins.txt /usr/share/jenkins/ref/plugins.txt
RUN jenkins-plugin-cli --plugin-file /usr/share/jenkins/ref/plugins.txt

COPY casc.yaml /usr/share/jenkins/casc/casc.yaml
ENV CASC_JENKINS_CONFIG=/usr/share/jenkins/casc/casc.yaml \
    JAVA_OPTS="-Djenkins.install.runSetupWizard=false" \
    AMFA_APP_DIR=/home/iiitb/adaptive-mfa

# the same check as docker-compose.jenkins.yml, for a container started without compose
HEALTHCHECK --interval=30s --timeout=5s --retries=5 --start-period=120s CMD curl -fsS -o /dev/null http://localhost:8080/login || exit 1

USER jenkins
